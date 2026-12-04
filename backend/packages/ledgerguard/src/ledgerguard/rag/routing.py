"""Soft routing by document kind (M8.1, ADR-044 step 3). Pure: vectors come from the caller.

Most remaining misses are the right topic in the wrong kind of document: case notes
for a policy question, handbook sections for "have we seen this before". The router
compares the query embedding with a centroid per kind, built from short descriptions of
what that kind of document answers. It never filters: when it is confident, chunks of
the predicted kind get a fixed bonus on top of the reranker score.

The descriptions are written from the corpus design (what a handbook, glossary or case
note is for), not from golden-set questions, so the router is not fitted to the test.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ledgerguard.rag.search import ChunkHit

KIND_DESCRIPTIONS: dict[str, tuple[str, ...]] = {
    "handbook": (
        "What is the procedure an analyst must follow?",
        "What does our policy say I should do in this situation?",
        "Am I allowed to do this, and who has to approve it?",
        "What are the rules and deadlines for handling a case?",
        "How should this kind of alert be handled step by step?",
    ),
    "glossary": (
        "What does this term mean?",
        "Define this reason code.",
        "What is the meaning of this abbreviation or rule name?",
        "Explain this fraud concept in one sentence.",
    ),
    "case_note": (
        "Have we seen similar cases before?",
        "Show me earlier cases that looked like this one.",
        "What happened in previous investigations of this pattern?",
        "Find the past case about this merchant, city and date.",
        "What was the outcome of that old case note?",
    ),
}


def _normalise(vector: Sequence[float]) -> tuple[float, ...]:
    norm = math.sqrt(sum(x * x for x in vector))
    return tuple(x / norm for x in vector) if norm else tuple(vector)


@dataclass(frozen=True)
class Route:
    kind: str
    confidence: float  # softmax probability of the predicted kind


class KindRouter:
    def __init__(
        self,
        centroids: dict[str, Sequence[float]],
        *,
        temperature: float = 0.05,
        threshold: float = 0.6,
        boost: float = 2.0,
    ) -> None:
        if not centroids:
            raise ValueError("the router needs at least one kind")
        self._centroids = {kind: _normalise(v) for kind, v in centroids.items()}
        self.temperature = temperature
        self.threshold = threshold
        self.boost = boost

    @classmethod
    def from_descriptions(
        cls,
        embed: Sequence[Sequence[float]],
        kinds: Sequence[str],
        **params: float,
    ) -> KindRouter:
        """``embed[i]`` is the embedding of a description of kind ``kinds[i]``."""
        sums: dict[str, list[float]] = {}
        for vector, kind in zip(embed, kinds, strict=True):
            v = _normalise(vector)
            acc = sums.setdefault(kind, [0.0] * len(v))
            for i, x in enumerate(v):
                acc[i] += x
        return cls(dict(sums), **params)

    def route(self, query_vector: Sequence[float]) -> Route:
        q = _normalise(query_vector)
        sims = {
            k: sum(a * b for a, b in zip(q, c, strict=True)) for k, c in self._centroids.items()
        }
        top = max(sims.values())
        weights = {k: math.exp((s - top) / self.temperature) for k, s in sims.items()}
        total = sum(weights.values())
        kind = max(weights, key=lambda k: (weights[k], k))
        return Route(kind, weights[kind] / total)

    def apply(self, route: Route, hits: Sequence[ChunkHit]) -> list[ChunkHit]:
        """Add ``boost`` to hits of the routed kind when confident; stable re-sort."""
        if route.confidence < self.threshold or not self.boost:
            return list(hits)
        boosted = [
            replace(h, score=h.score + self.boost) if h.kind == route.kind else h for h in hits
        ]
        return sorted(boosted, key=lambda h: (-h.score, h.chunk_id))


def description_items() -> tuple[list[str], list[str]]:
    """(texts, kinds) for every description, in a stable order."""
    texts: list[str] = []
    kinds: list[str] = []
    for kind, descriptions in KIND_DESCRIPTIONS.items():
        texts.extend(descriptions)
        kinds.extend([kind] * len(descriptions))
    return texts, kinds
