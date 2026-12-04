"""M8 retrieval building blocks and faithfulness metrics (pure; no database, no models)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import pytest

from ledgerguard.infrastructure.llm import MockLLMClient
from ledgerguard.investigation.evidence import (
    DecisionFacts,
    MerchantStats,
    PaymentFacts,
    PolicyExcerpt,
    build_evidence,
    policy_query,
)
from ledgerguard.rag.answer import (
    ANSWER_SCHEMA,
    JUDGE_SCHEMA,
    Answer,
    Claim,
    GradedAnswer,
    InvalidOutputError,
    answer_message,
    chunk_context,
    faithfulness_metrics,
    grade,
    judge_message,
    judged_claims,
    parse_answer,
    parse_judgement,
)
from ledgerguard.rag.chunking import (
    FixedChunker,
    RecursiveChunker,
    SemanticChunker,
    WholeChunker,
    chunk_document,
    sentences,
)
from ledgerguard.rag.corpus import SourceDocument
from ledgerguard.rag.search import (
    ChunkHit,
    DenseIndex,
    IndexedChunk,
    documents_in_order,
    reciprocal_rank_fusion,
)

DOC = SourceDocument(
    source_key="handbook/H-99",
    kind="handbook",
    title="Test policy",
    body="First paragraph. It has two sentences.\n\n" + " ".join(f"w{i}." for i in range(200)),
)


def hit(cid: str, source: str | None = None) -> ChunkHit:
    return ChunkHit(cid, source or cid.split("#")[0], "handbook", f"text of {cid}", 0.0)


# --- chunkers -------------------------------------------------------------------------


def test_every_chunk_carries_the_header_and_a_stable_id() -> None:
    chunks = chunk_document(DOC, RecursiveChunker())
    assert [c.chunk_id for c in chunks] == [f"handbook/H-99#{i}" for i in range(len(chunks))]
    assert all(c.text.startswith("Handbook: Test policy. ") for c in chunks)
    assert chunks[0].content_sha256 != chunks[1].content_sha256


def test_whole_chunker_keeps_the_document() -> None:
    assert WholeChunker().split(DOC.body) == [DOC.body]


def test_fixed_windows_overlap_and_cover_everything() -> None:
    body = " ".join(f"t{i}" for i in range(100))
    windows = FixedChunker(words=40, overlap=10).split(body)
    assert [len(w.split()) for w in windows] == [40, 40, 40]
    assert windows[0].split()[-10:] == windows[1].split()[:10]
    assert windows[-1].split()[-1] == "t99"
    with pytest.raises(ValueError, match="overlap"):
        FixedChunker(words=10, overlap=10)


def test_recursive_keeps_paragraphs_and_bounds_length() -> None:
    pieces = RecursiveChunker(max_words=80).split(DOC.body)
    assert pieces[0] == "First paragraph. It has two sentences."
    assert all(len(p.split()) <= 80 for p in pieces)
    assert " ".join(pieces[1:]).split() == DOC.body.split("\n\n")[1].split()


def test_semantic_splits_at_the_least_similar_boundary() -> None:
    text = "Cats purr. Cats nap. Dogs bark. Dogs dig."

    def embed(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] if t.startswith("Cats") else [0.0, 1.0] for t in texts]

    assert sentences(text) == ["Cats purr.", "Cats nap.", "Dogs bark.", "Dogs dig."]
    assert SemanticChunker(embed, percentile=25.0).split(text) == [
        "Cats purr. Cats nap.",
        "Dogs bark. Dogs dig.",
    ]


# --- search primitives ----------------------------------------------------------------


def test_dense_index_is_exact_cosine() -> None:
    index = DenseIndex(
        [
            IndexedChunk("a#0", "a", "handbook", "a", (1.0, 0.0)),
            IndexedChunk("b#0", "b", "handbook", "b", (3.0, 3.0)),  # norm does not matter
            IndexedChunk("c#0", "c", "handbook", "c", (0.0, 1.0)),
        ]
    )
    hits = index.search([1.0, 0.2], k=2)
    assert [h.chunk_id for h in hits] == ["a#0", "b#0"]
    assert hits[0].score == pytest.approx(0.9806, abs=1e-4)


def test_rrf_rewards_agreement_between_rankings() -> None:
    fused = reciprocal_rank_fusion([[hit("a#0"), hit("b#0")], [hit("b#0"), hit("c#0")]], k=60)
    assert [h.chunk_id for h in fused] == ["b#0", "a#0", "c#0"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)


def test_documents_rank_at_their_best_chunk() -> None:
    hits = [hit("a#2"), hit("b#0"), hit("a#0"), hit("c#1")]
    assert documents_in_order(hits) == ["a", "b", "c"]


# --- faithfulness ---------------------------------------------------------------------


def test_answer_and_judgement_parsing() -> None:
    answer = parse_answer(
        json.dumps({"answerable": True, "claims": [{"claim": "x", "chunk_ids": ["a#0"]}]})
    )
    assert answer.claims[0].chunk_ids == ["a#0"]
    with pytest.raises(InvalidOutputError, match="not JSON"):
        parse_answer("Sure, here you go")
    with pytest.raises(InvalidOutputError, match="schema"):
        parse_answer(json.dumps({"answerable": True}))
    ok = json.dumps({"verdicts": [{"claim_index": 0, "supported": True}]})
    assert parse_judgement(ok, [0]) == {0: True}
    with pytest.raises(InvalidOutputError, match="one verdict"):
        parse_judgement(ok, [0, 1])


def test_claims_citing_unretrieved_chunks_are_unsupported_and_not_judged() -> None:
    answer = Answer(
        answerable=True,
        claims=[
            Claim(claim="grounded", chunk_ids=["a#0"]),
            Claim(claim="invented source", chunk_ids=["zzz#9"]),
            Claim(claim="mixed", chunk_ids=["b#0", "zzz#9"]),
        ],
    )
    context = {"a#0", "b#0"}
    assert judged_claims(answer, context) == [0, 2]
    message = json.loads(judge_message(answer, [0, 2], {"a#0": "A", "b#0": "B"}))
    assert message["claims"] == [
        {"claim_index": 0, "claim": "grounded", "sources": ["A"]},
        {"claim_index": 2, "claim": "mixed", "sources": ["B"]},
    ]
    graded = grade("Q02", answer, context, {0: True, 2: False})
    assert (graded.claims, graded.supported) == (3, 1)
    assert (graded.citations, graded.out_of_context_citations) == (4, 2)


def test_faithfulness_metrics() -> None:
    graded = [
        GradedAnswer("Q02", True, 2, 2, 2, 0),
        GradedAnswer("Q04", True, 2, 1, 4, 1),
        GradedAnswer("Q06", False, 0, 0, 0, 0),
        GradedAnswer("Q08", False, 0, 0, 0, 0, error="LLMError: HTTP 500"),
    ]
    m = faithfulness_metrics(graded)
    assert m == {
        "answers": 4,
        "failed": 1,
        "abstentions": 1,
        "claims": 4,
        "faithfulness": 0.75,
        "unsupported_claim_rate": 0.25,
        "fully_faithful_answers": 0.5,
        "out_of_context_citation_rate": round(1 / 6, 4),
    }
    assert faithfulness_metrics([])["faithfulness"] == 0.0


def test_mock_llm_answers_the_rag_schemas() -> None:
    llm = MockLLMClient()
    user = answer_message("q?", chunk_context([hit("a#0"), hit("b#0")]))
    raw = asyncio.run(
        llm.complete(system="s", user=user, json_schema=ANSWER_SCHEMA, max_output_tokens=10)
    ).text
    answer = parse_answer(raw)
    assert answer.answerable
    assert answer.claims[0].chunk_ids == ["a#0"]
    judge = judge_message(answer, [0], {"a#0": "text"})
    raw = asyncio.run(
        llm.complete(system="s", user=judge, json_schema=JUDGE_SCHEMA, max_output_tokens=10)
    ).text
    assert parse_judgement(raw, [0]) == {0: True}


# --- investigator evidence ------------------------------------------------------------


def test_policy_excerpts_become_citable_kb_items() -> None:
    now = datetime(2026, 12, 4, tzinfo=UTC)
    decision = DecisionFacts("rd1", "decline", "0.9", "0.4", ["VELOCITY_5M"], {}, "p")
    evidence = build_evidence(
        PaymentFacts("t1", "m_1", "5411", 100, "USD", now),
        decision,
        [],
        MerchantStats("m_1", 3, 100, 1),
        [PolicyExcerpt("handbook/H-04#0", "x" * 1000)],
    )
    kb = evidence[-1]
    assert kb["id"] == "kb:handbook/H-04#0"
    assert kb["kind"] == "policy"
    assert len(kb["text"]) == 400
    assert policy_query(decision) == "VELOCITY_5M decline"


# --- Golden v2 (ADR-044) ----------------------------------------------------------------


def test_golden_v2_is_frozen_and_valid() -> None:
    """v2 was written by a separate agent before any M8.1 tuning; any edit must be deliberate
    (and logged in ADR-044), so the file is pinned by its hash."""
    import hashlib
    from collections import Counter
    from pathlib import Path

    from ledgerguard.infrastructure.rag_assets import load_corpus, load_golden_file

    backend = Path(__file__).resolve().parents[2]
    path = backend / "evals" / "golden_v2.yaml"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "dcdc44c7ad96ea5c68b2fdae387d94fd0080f9a60525461e781857a21a7ae5f3"
    )
    version, questions = load_golden_file(path, load_corpus(backend))
    assert version == "2.0"
    assert Counter(q.group for q in questions) == {
        "policy": 25,
        "definition": 11,
        "case_pattern": 16,
        "case_specific": 8,
    }


# --- soft routing (ADR-044 step 3) ----------------------------------------------------------


def test_router_picks_the_nearest_kind_with_a_confidence() -> None:
    from ledgerguard.rag.routing import KindRouter

    router = KindRouter.from_descriptions(
        [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]],
        ["handbook", "handbook", "case_note"],
        temperature=0.05,
    )
    route = router.route([1.0, 0.05])
    assert route.kind == "handbook"
    assert route.confidence > 0.99
    symmetric = KindRouter({"handbook": [1.0, 0.0], "case_note": [0.0, 1.0]})
    assert symmetric.route([1.0, 1.0]).confidence == pytest.approx(0.5)  # equidistant


def test_router_boosts_only_when_confident_and_never_drops_hits() -> None:
    from ledgerguard.rag.routing import KindRouter, Route

    hits = [
        ChunkHit("handbook/H-01#0", "handbook/H-01", "handbook", "a", 5.0),
        ChunkHit("case-note/CN-0001#0", "case-note/CN-0001", "case_note", "b", 4.0),
        ChunkHit("case-note/CN-0002#0", "case-note/CN-0002", "case_note", "c", 1.0),
    ]
    router = KindRouter({"handbook": [1.0], "case_note": [1.0]}, threshold=0.8, boost=2.0)
    boosted = router.apply(Route("case_note", 0.9), hits)
    assert [h.chunk_id for h in boosted] == [
        "case-note/CN-0001#0",
        "handbook/H-01#0",
        "case-note/CN-0002#0",
    ]
    assert boosted[0].score == 6.0
    assert router.apply(Route("case_note", 0.5), hits) == hits  # not confident: unchanged


def test_router_descriptions_cover_every_kind() -> None:
    from ledgerguard.rag.chunking import KIND_LABEL
    from ledgerguard.rag.routing import description_items

    texts, kinds = description_items()
    assert set(kinds) == set(KIND_LABEL)
    assert len(texts) == len(kinds) == len(set(texts))


def test_parent_context_gives_each_parent_document_once_in_rank_order() -> None:
    from ledgerguard.rag.answer import parent_context

    hits = [hit("b#2", "b"), hit("a#0", "a"), hit("b#0", "b"), hit("zzz#0", "zzz")]
    items = parent_context(hits, {"a": "doc A", "b": "x" * 2000}, max_chars=100)
    assert [i.id for i in items] == ["b", "a"]  # unknown parents are skipped
    assert items[0].text == "x" * 100
    assert items[1].text == "doc A"
