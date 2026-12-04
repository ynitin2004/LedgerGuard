"""Search types and pure ranking helpers shared by the retriever, the investigator and the
evals: dense search in memory, reciprocal rank fusion, chunk → document roll-up."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

# M7 baseline variants over the documents' tsvector, both ranked by ts_rank_cd:
#   and = websearch_to_tsquery (every term must match)
#   or  = the same lexemes joined with | (any term may match)
SearchMode = Literal["and", "or"]
SEARCH_MODES: tuple[SearchMode, ...] = ("and", "or")


@dataclass(frozen=True)
class SearchHit:
    source_key: str
    kind: str
    title: str
    score: float


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: str
    source_key: str
    kind: str
    text: str
    score: float


@dataclass(frozen=True)
class IndexedChunk:
    chunk_id: str
    source_key: str
    kind: str
    text: str
    vector: tuple[float, ...]


class DenseIndex:
    """Exact cosine search in memory (ADR-040: no pgvector). Vectors are normalised once,
    so a query costs one dot product per chunk."""

    def __init__(self, chunks: list[IndexedChunk]) -> None:
        self._chunks = [
            IndexedChunk(c.chunk_id, c.source_key, c.kind, c.text, _normalise(c.vector))
            for c in chunks
        ]

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, query_vector: Sequence[float], k: int) -> list[ChunkHit]:
        q = _normalise(query_vector)
        scored = [(sum(a * b for a, b in zip(q, c.vector, strict=True)), c) for c in self._chunks]
        scored.sort(key=lambda pair: (-pair[0], pair[1].chunk_id))
        return [ChunkHit(c.chunk_id, c.source_key, c.kind, c.text, s) for s, c in scored[:k]]


def _normalise(vector: Sequence[float]) -> tuple[float, ...]:
    norm = sum(x * x for x in vector) ** 0.5
    return tuple(x / norm for x in vector) if norm else tuple(vector)


def reciprocal_rank_fusion(rankings: Sequence[Sequence[ChunkHit]], k: int = 60) -> list[ChunkHit]:
    """Sum of 1 / (k + rank) over the rankings a chunk appears in (Cormack et al., 2009)."""
    scores: dict[str, float] = {}
    hits: dict[str, ChunkHit] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (k + rank)
            hits.setdefault(hit.chunk_id, hit)
    order = sorted(scores, key=lambda cid: (-scores[cid], cid))
    return [replace(hits[cid], score=scores[cid]) for cid in order]


def documents_in_order(hits: Sequence[ChunkHit]) -> list[str]:
    """Roll chunk results up to documents: each document ranks at its best chunk."""
    seen: dict[str, None] = {}
    for hit in hits:
        seen.setdefault(hit.source_key, None)
    return list(seen)
