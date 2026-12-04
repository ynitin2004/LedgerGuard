"""M7 corpus, golden set and retrieval metrics (pure; no database)."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml

from ledgerguard.infrastructure.rag_assets import load_corpus, load_golden_file
from ledgerguard.rag.corpus import (
    SCENARIOS,
    SourceDocument,
    corpus_sha256,
    generate_case_notes,
    parse_sections,
)
from ledgerguard.rag.evals import (
    GoldenQuestion,
    QuestionResult,
    hit_at_k,
    load_golden,
    percentile,
    recall_at_k,
    reciprocal_rank,
    score,
    summarize,
)

BACKEND = Path(__file__).resolve().parents[2]
GOLDEN = BACKEND / "evals" / "golden_v1.yaml"


@pytest.fixture(scope="module")
def corpus() -> list[SourceDocument]:
    return load_corpus(BACKEND)


def golden_data() -> dict[str, Any]:
    with GOLDEN.open(encoding="utf-8") as fh:
        data: dict[str, Any] = yaml.safe_load(fh)
    return data


def test_corpus_shape(corpus: list[SourceDocument]) -> None:
    kinds = Counter(d.kind for d in corpus)
    assert kinds == {"handbook": 30, "glossary": 20, "case_note": 300}
    assert len({d.source_key for d in corpus}) == len(corpus)
    scenarios = Counter(d.labels[0] for d in corpus if d.kind == "case_note")
    assert set(scenarios) == set(SCENARIOS)
    assert set(scenarios.values()) == {30}


def test_case_notes_are_reproducible() -> None:
    first, second = generate_case_notes(), generate_case_notes()
    assert first == second
    assert [d.body for d in first] == [d.body for d in second]
    assert generate_case_notes(seed=8) != first


def test_golden_set_is_pinned_to_this_corpus(corpus: list[SourceDocument]) -> None:
    # Changing the handbook, the glossary or the generator changes this digest; the golden
    # set must then be re-validated (and its version bumped), not silently reused.
    assert corpus_sha256(corpus) == golden_data()["corpus_sha256"]


def test_glossary_defines_every_released_reason_code(corpus: list[SourceDocument]) -> None:
    with (BACKEND / "rules" / "v1.0.yaml").open(encoding="utf-8") as fh:
        codes = {rule["code"] for rule in yaml.safe_load(fh)["rules"]}
    titles = {d.title for d in corpus if d.kind == "glossary"}
    assert codes <= titles


def test_case_notes_follow_the_privacy_rules(corpus: list[SourceDocument]) -> None:
    # Handbook H-18: tokens only, never card numbers or contact details.
    pan_like = re.compile(r"\b\d{13,19}\b")
    email = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}")  # not "rules@1.0+model@v1"
    for doc in corpus:
        assert not pan_like.search(doc.body), doc.source_key
        assert not email.search(doc.body), doc.source_key


def test_parse_sections_rejects_malformed_input() -> None:
    with pytest.raises(ValueError, match="H-xx"):
        parse_sections("## Card testing\ntext", "handbook")
    with pytest.raises(ValueError, match="empty"):
        parse_sections("## H-01 Title\n\n", "handbook")
    with pytest.raises(ValueError, match="duplicate"):
        parse_sections("## Chargeback\na\n## chargeback\nb", "glossary")


def test_golden_set_loads_and_resolves_scenarios(corpus: list[SourceDocument]) -> None:
    version, questions = load_golden_file(GOLDEN, corpus)
    assert version == "1.0"
    assert len(questions) == 60
    groups = Counter(q.group for q in questions)
    assert groups == {"policy": 25, "definition": 11, "case_pattern": 16, "case_specific": 8}
    pattern = next(q for q in questions if q.group == "case_pattern")
    assert len(pattern.relevant) == 30


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(corpus_sha256="0" * 64), "different corpus"),
        (lambda d: d["questions"][0].update(relevant=["handbook/H-99"]), "unknown"),
        (lambda d: d["questions"][0].update(relevant_scenario="card_testing"), "exactly one"),
        (lambda d: d["questions"][1].update(id="Q01"), "duplicate"),
    ],
)
def test_golden_set_validation(corpus: list[SourceDocument], change: Any, message: str) -> None:
    data = golden_data()
    change(data)
    with pytest.raises(ValueError, match=message):
        load_golden(data, corpus)


def test_ranking_metrics() -> None:
    relevant = frozenset({"a", "b"})
    assert recall_at_k(["x", "a", "y", "b"], relevant, 6) == 1.0
    assert recall_at_k(["x", "a"], relevant, 6) == 0.5
    many = frozenset(str(i) for i in range(30))
    assert recall_at_k([str(i) for i in range(6)], many, 6) == 1.0  # capped at k
    assert hit_at_k(["x", "y"], relevant, 6) == 0.0
    assert hit_at_k(["x", "b"], relevant, 1) == 0.0
    assert reciprocal_rank(["x", "y", "b"], relevant) == pytest.approx(1 / 3)
    assert reciprocal_rank([], relevant) == 0.0


def test_summary_counts_misses_by_cause() -> None:
    rows = [
        QuestionResult("Q1", "policy", 1.0, 1.0, 1.0, 0.9, ()),
        QuestionResult("Q2", "policy", 0.5, 1.0, 0.5, 0.2, ()),
        QuestionResult("Q3", "case_pattern", 0.0, 0.0, 0.0, 0.7, ()),
    ]
    s = summarize(rows)
    assert s["recall"] == 0.5
    assert s["misses"] == 2
    assert s["vocabulary_mismatch_misses"] == 1
    assert s["by_group"]["policy"]["questions"] == 2


def test_score_flags_other_kind_documents_in_the_top_k() -> None:
    question = GoldenQuestion("Q", "q", frozenset({"case-note/CN-0001"}), "case_specific")
    assert score(question, ["case-note/CN-0002", "handbook/H-01"], 0.9, 6).other_kind
    assert not score(question, ["case-note/CN-0002", "case-note/CN-0001"], 0.9, 6).other_kind
    assert not score(question, ["case-note/CN-0002", "handbook/H-01"], 0.9, 1).other_kind


def test_percentile_matches_linear_interpolation() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == pytest.approx(50.5)
    assert percentile(values, 99) == pytest.approx(99.01)
    assert percentile([3.0], 97) == 3.0
    with pytest.raises(ValueError, match="no values"):
        percentile([], 50)
