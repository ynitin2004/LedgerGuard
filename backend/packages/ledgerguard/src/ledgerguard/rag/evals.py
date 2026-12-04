"""Retrieval evaluation (M7 baseline, M8 gate): golden set loading and ranking metrics. Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import fmean
from typing import Any

from ledgerguard.rag.corpus import SourceDocument, corpus_sha256

VOCABULARY_MISMATCH = 0.5  # term overlap below this = the question shares few words with its answer


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    question: str
    relevant: frozenset[str]
    group: str  # policy | definition | case_pattern | case_specific


def _group(relevant: Sequence[str], scenario: str | None) -> str:
    if scenario is not None:
        return "case_pattern"
    if all(key.startswith("case-note/") for key in relevant):
        return "case_specific"
    return "definition" if relevant[0].startswith("glossary/") else "policy"


def load_golden(data: Mapping[str, Any], corpus: Sequence[SourceDocument]) -> list[GoldenQuestion]:
    """Validate a parsed golden-set file against the corpus it was written for."""
    if data.get("corpus_sha256") != corpus_sha256(list(corpus)):
        raise ValueError("golden set was written for a different corpus (corpus_sha256 mismatch)")
    keys = {doc.source_key for doc in corpus}
    by_scenario: dict[str, set[str]] = {}
    for doc in corpus:
        for label in doc.labels:
            by_scenario.setdefault(label, set()).add(doc.source_key)
    questions: list[GoldenQuestion] = []
    for item in data["questions"]:
        scenario = item.get("relevant_scenario")
        listed = list(item.get("relevant", []))
        if (scenario is None) == (not listed):
            raise ValueError(f"{item['id']}: give exactly one of relevant / relevant_scenario")
        relevant = set(listed) if scenario is None else by_scenario.get(scenario, set())
        if not relevant or not relevant <= keys:
            raise ValueError(f"{item['id']}: unknown relevant documents {sorted(relevant - keys)}")
        questions.append(
            GoldenQuestion(
                item["id"], item["question"], frozenset(relevant), _group(listed, scenario)
            )
        )
    ids = [q.id for q in questions]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate question ids")
    return questions


def recall_at_k(ranked: Sequence[str], relevant: frozenset[str], k: int) -> float:
    """|relevant ∩ top k| / min(|relevant|, k): 1.0 means the top k is as good as it can be."""
    return len(relevant.intersection(ranked[:k])) / min(len(relevant), k)


def hit_at_k(ranked: Sequence[str], relevant: frozenset[str], k: int) -> float:
    return 1.0 if relevant.intersection(ranked[:k]) else 0.0


def reciprocal_rank(ranked: Sequence[str], relevant: frozenset[str]) -> float:
    return next((1.0 / i for i, key in enumerate(ranked, 1) if key in relevant), 0.0)


@dataclass(frozen=True)
class QuestionResult:
    id: str
    group: str
    recall: float
    hit: float
    rr: float
    overlap: float  # share of the question's stemmed terms found in its best relevant document
    ranked: tuple[str, ...]
    # A document of a kind none of the relevant ones has (e.g. a handbook section for a
    # question about past cases) holds a top-k place: a ranking/intent problem.
    other_kind: bool = False


def score(
    question: GoldenQuestion, ranked: Sequence[str], overlap: float, k: int
) -> QuestionResult:
    kinds = {_kind(key) for key in question.relevant}
    return QuestionResult(
        question.id,
        question.group,
        recall_at_k(ranked, question.relevant, k),
        hit_at_k(ranked, question.relevant, k),
        reciprocal_rank(ranked, question.relevant),
        overlap,
        tuple(ranked),
        any(_kind(key) not in kinds for key in ranked[:k]),
    )


def _kind(source_key: str) -> str:
    return source_key.split("/", 1)[0]


def summarize(results: Sequence[QuestionResult]) -> dict[str, Any]:
    """Means overall and per group; a miss is a question whose recall@k is below 1."""

    def means(rows: Sequence[QuestionResult]) -> dict[str, float]:
        return {
            "questions": len(rows),
            "recall": round(fmean(r.recall for r in rows), 4),
            "hit": round(fmean(r.hit for r in rows), 4),
            "mrr": round(fmean(r.rr for r in rows), 4),
        }

    misses = [r for r in results if r.recall < 1.0]
    groups = sorted({r.group for r in results})
    return {
        **means(results),
        "by_group": {g: means([r for r in results if r.group == g]) for g in groups},
        "misses": len(misses),
        "vocabulary_mismatch_misses": sum(r.overlap < VOCABULARY_MISMATCH for r in misses),
        "other_kind_misses": sum(r.other_kind for r in misses),
        "low_overlap_questions": sum(r.overlap < VOCABULARY_MISMATCH for r in results),
    }


def percentile(values: Sequence[float], p: float) -> float:
    """Linear interpolation between closest ranks (numpy's default method)."""
    xs = sorted(values)
    if not xs:
        raise ValueError("no values")
    pos = (len(xs) - 1) * p / 100
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)
