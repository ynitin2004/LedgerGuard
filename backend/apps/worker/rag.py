"""RAG wiring for workers and scripts (M8): ingest the corpus, build the configured retriever.

``rag-ingest`` writes the corpus, which only the schema owner may do (ADR-017), so it uses
``LG_MIGRATION_DATABASE_URL`` like ``migrate``. Retrieval runs as the app role.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.corpus import sync_corpus
from ledgerguard.application.ports import Embedder, Reranker, UnitOfWorkFactory
from ledgerguard.application.retrieval import (
    CHUNKERS,
    Retriever,
    RetrieverName,
    make_chunker,
    sync_chunks,
)
from ledgerguard.config import Settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_corpus
from ledgerguard.rag.corpus import CORPUS_VERSION, corpus_sha256

BACKEND = Path(__file__).resolve().parents[2]


def make_embedder(settings: Settings) -> Embedder:
    from ledgerguard.infrastructure.embeddings import FastEmbedEmbedder

    return FastEmbedEmbedder(
        settings.rag_embedding_model, settings.rag_model_cache_dir, settings.rag_model_threads
    )


def make_reranker(settings: Settings) -> Reranker:
    from ledgerguard.infrastructure.embeddings import FastEmbedReranker

    return FastEmbedReranker(
        settings.rag_reranker_model, settings.rag_model_cache_dir, settings.rag_model_threads
    )


async def rag_ingest(
    settings: Settings, chunkers: Sequence[str] = CHUNKERS, *, embed: bool = True
) -> list[str]:
    """Sync documents, then every chunker's chunks (embedding new or changed ones)."""
    docs = load_corpus(BACKEND)
    embedder = make_embedder(settings) if embed else None
    engine = create_async_engine(settings.owner_database_url)
    lines = []
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        result = await sync_corpus(factory, docs, corpus_version=CORPUS_VERSION)
        lines.append(
            f"corpus {CORPUS_VERSION} ({len(docs)} documents, sha256 {corpus_sha256(docs)[:12]}): "
            f"{result.inserted} inserted, {result.updated} updated, {result.deleted} deleted, "
            f"{result.unchanged} unchanged"
        )
        for name in chunkers:
            chunked = await sync_chunks(factory, docs, make_chunker(name, embedder), embedder)
            lines.append(
                f"chunks[{name}]: {chunked.upserted} upserted, {chunked.deleted} deleted, "
                f"{chunked.unchanged} unchanged"
            )
    finally:
        await engine.dispose()
    return lines


async def load_retriever(
    settings: Settings,
    uow_factory: UnitOfWorkFactory,
    *,
    chunker: str | None = None,
    retriever: RetrieverName | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
) -> Retriever:
    """The configured pipeline (``LG_RAG_CHUNKER`` / ``LG_RAG_RETRIEVER``) unless overridden;
    models are loaded only when the pipeline needs them."""
    kind = retriever or settings.rag_retriever
    if kind != "lexical" and embedder is None:
        embedder = make_embedder(settings)
    if kind == "hybrid_rerank" and reranker is None:
        reranker = make_reranker(settings)
    return await Retriever.load(
        uow_factory,
        chunker=chunker or settings.rag_chunker,
        retriever=kind,
        embedder=embedder,
        reranker=reranker,
        candidates=settings.rag_rerank_candidates,
        routing={
            "temperature": settings.rag_routing_temperature,
            "threshold": settings.rag_routing_threshold,
            "boost": settings.rag_routing_boost,
        }
        if settings.rag_routing
        else None,
    )
