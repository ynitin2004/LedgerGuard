"""Retrieval over the policy corpus (M8, ADR-041).

``sync_chunks`` (owner) chunks the corpus with one chunker and embeds only new or changed
chunks. ``Retriever`` (app role) runs one of four pipelines over a chunker's chunks:

- lexical:        Postgres tsvector (the M7 ``or`` variant) over chunk text
- dense:          cosine similarity in memory over stored embeddings (no pgvector, ADR-040)
- hybrid:         reciprocal rank fusion of the two
- hybrid_rerank:  hybrid, then a cross-encoder reorders the top candidates

Embedding and reranking are CPU-bound and run in a worker thread. Not used on the hot path.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Literal

from ledgerguard.application.ports import Embedder, Reranker, UnitOfWorkFactory
from ledgerguard.rag.chunking import (
    Chunker,
    FixedChunker,
    RecursiveChunker,
    SemanticChunker,
    WholeChunker,
    chunk_corpus,
)
from ledgerguard.rag.corpus import SourceDocument
from ledgerguard.rag.routing import KindRouter, description_items
from ledgerguard.rag.search import ChunkHit, DenseIndex, reciprocal_rank_fusion

ChunkerName = Literal["none", "fixed", "recursive", "semantic"]
RetrieverName = Literal["lexical", "dense", "hybrid", "hybrid_rerank"]
CHUNKERS: tuple[ChunkerName, ...] = ("none", "fixed", "recursive", "semantic")
RETRIEVERS: tuple[RetrieverName, ...] = ("lexical", "dense", "hybrid", "hybrid_rerank")


def make_chunker(name: str, embedder: Embedder | None) -> Chunker:
    if name == "none":
        return WholeChunker()
    if name == "fixed":
        return FixedChunker()
    if name == "recursive":
        return RecursiveChunker()
    if name == "semantic":
        if embedder is None:
            raise ValueError("the semantic chunker needs an embedder")
        return SemanticChunker(embedder.embed_passages)
    raise ValueError(f"unknown chunker {name!r}")


@dataclass(frozen=True)
class ChunkSyncResult:
    chunker: str
    upserted: int
    deleted: int
    unchanged: int


async def sync_chunks(
    uow_factory: UnitOfWorkFactory,
    docs: list[SourceDocument],
    chunker: Chunker,
    embedder: Embedder | None,
) -> ChunkSyncResult:
    """Run after the documents are synced (chunks reference them). Without an embedder,
    chunks are stored for lexical search only."""
    chunks = await asyncio.to_thread(chunk_corpus, docs, chunker)
    async with uow_factory() as uow:
        stored = await uow.chunks.content_hashes(chunker.name)
        wanted = {c.chunk_id for c in chunks}
        changed = [c for c in chunks if stored.get(c.chunk_id) != c.content_sha256]
        removed = sorted(stored.keys() - wanted)
        vectors = None
        if embedder is not None and changed:
            vectors = await asyncio.to_thread(embedder.embed_passages, [c.text for c in changed])
        await uow.chunks.delete(chunker.name, removed)
        await uow.chunks.upsert(
            chunker.name, changed, vectors, embedder.model if embedder is not None else None
        )
        await uow.commit()
    return ChunkSyncResult(chunker.name, len(changed), len(removed), len(chunks) - len(changed))


class Retriever:
    """One configured pipeline. Build with ``Retriever.load`` (reads the dense index once)."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        chunker: str,
        retriever: RetrieverName,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
        index: DenseIndex | None = None,
        candidates: int = 20,
        router: KindRouter | None = None,
    ) -> None:
        if retriever != "lexical" and (embedder is None or index is None):
            raise ValueError(f"{retriever} needs an embedder and a dense index")
        if retriever == "hybrid_rerank" and reranker is None:
            raise ValueError("hybrid_rerank needs a reranker")
        self._uow_factory = uow_factory
        self.chunker = chunker
        self.retriever = retriever
        self._embedder = embedder
        self._reranker = reranker
        self._index = index
        self._candidates = candidates
        self.router = router if retriever == "hybrid_rerank" else None  # scores are logits

    @classmethod
    async def load(
        cls,
        uow_factory: UnitOfWorkFactory,
        *,
        chunker: str,
        retriever: RetrieverName,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
        candidates: int = 20,
        routing: dict[str, float] | None = None,
    ) -> Retriever:
        """``routing``: KindRouter parameters (temperature, threshold, boost) to enable soft
        routing by document kind (hybrid_rerank only); None = off."""
        index = None
        if retriever != "lexical":
            if embedder is None:
                raise ValueError(f"{retriever} needs an embedder")
            async with uow_factory() as uow:
                index = DenseIndex(await uow.chunks.load_index(chunker, embedder.model))
            if not len(index):
                raise ValueError(f"no {embedder.model} embeddings for chunker {chunker!r}: ingest")
        router = None
        if routing is not None and retriever == "hybrid_rerank" and embedder is not None:
            texts, kinds = description_items()
            vectors = await asyncio.to_thread(lambda: [embedder.embed_query(t) for t in texts])
            router = KindRouter.from_descriptions(vectors, kinds, **routing)
        return cls(
            uow_factory,
            chunker=chunker,
            retriever=retriever,
            embedder=embedder,
            reranker=reranker,
            index=index,
            candidates=candidates,
            router=router,
        )

    @property
    def name(self) -> str:
        return f"{self.chunker}/{self.retriever}"

    async def search(
        self, query: str, limit: int, timings: dict[str, float] | None = None
    ) -> list[ChunkHit]:
        """Up to ``limit`` chunks, best first. ``timings`` (optional) receives the wall time
        of each stage in ms: lexical, embed, dense, fuse, rerank (ADR-044 profiling)."""
        t = timings if timings is not None else {}
        depth = max(limit, self._candidates)
        if self.retriever == "lexical":
            return (await _timed(t, "lexical", self._lexical(query, depth)))[:limit]
        vector, dense = await self._dense(query, depth, t)
        if self.retriever == "dense":
            return dense[:limit]
        lexical = await _timed(t, "lexical", self._lexical(query, depth))
        start = time.perf_counter()
        fused = reciprocal_rank_fusion([lexical, dense])
        t["fuse"] = (time.perf_counter() - start) * 1000
        if self.retriever == "hybrid":
            return fused[:limit]
        ranked = await _timed(t, "rerank", self._rerank(query, fused[: self._candidates]))
        if self.router is not None:
            start = time.perf_counter()
            ranked = self.router.apply(self.router.route(vector), ranked)
            t["route"] = (time.perf_counter() - start) * 1000
        return ranked[:limit]

    async def _lexical(self, query: str, k: int) -> list[ChunkHit]:
        async with self._uow_factory() as uow:
            return await uow.chunks.search(query, chunker=self.chunker, k=k)

    async def _dense(
        self, query: str, k: int, timings: dict[str, float]
    ) -> tuple[list[float], list[ChunkHit]]:
        if self._embedder is None or self._index is None:
            raise RuntimeError("dense search needs an embedder and an index")
        vector = await _timed(
            timings, "embed", asyncio.to_thread(self._embedder.embed_query, query)
        )
        start = time.perf_counter()
        hits = self._index.search(vector, k)
        timings["dense"] = (time.perf_counter() - start) * 1000
        return vector, hits

    async def _rerank(self, query: str, hits: list[ChunkHit]) -> list[ChunkHit]:
        if self._reranker is None:
            raise RuntimeError("rerank needs a reranker")
        if not hits:
            return []
        scores = await asyncio.to_thread(self._reranker.score, query, [h.text for h in hits])
        order = sorted(zip(scores, hits, strict=True), key=lambda p: (-p[0], p[1].chunk_id))
        return [ChunkHit(h.chunk_id, h.source_key, h.kind, h.text, float(s)) for s, h in order]


async def _timed[T](timings: dict[str, float], stage: str, work: Awaitable[T]) -> T:
    start = time.perf_counter()
    try:
        return await work
    finally:
        timings[stage] = (time.perf_counter() - start) * 1000
