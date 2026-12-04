"""M8 on real Postgres: chunk sync (owner), retrieval pipelines and the faithfulness
ledger (app role), the app role's read-only access to chunks (ADR-017, ADR-041).

Models are replaced by deterministic fakes (bag-of-words vectors, word-overlap reranker),
so the tests need neither fastembed nor a model download.
"""

from __future__ import annotations

import asyncio
import dataclasses
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.corpus import sync_corpus
from ledgerguard.application.faithfulness import (
    BudgetExhaustedError,
    LedgerConfig,
    LedgeredLLM,
    evaluate_answer,
)
from ledgerguard.application.retrieval import Retriever, RetrieverName, sync_chunks
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.llm import MockLLMClient
from ledgerguard.infrastructure.rag_assets import load_corpus
from ledgerguard.rag.answer import chunk_context
from ledgerguard.rag.chunking import RecursiveChunker
from ledgerguard.rag.corpus import SourceDocument
from tests.pg import Database, migrated_database, owner_query

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
DIM = 64


class FakeEmbedder:
    model = "fake-bow-64"

    def __init__(self) -> None:
        self.embedded = 0

    def _vector(self, text: str) -> list[float]:
        v = [0.0] * DIM
        for word in text.lower().split():
            v[zlib.crc32(word.strip(".,:;?").encode()) % DIM] += 1.0
        return v

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        self.embedded += len(texts)
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class FakeReranker:
    model = "fake-overlap"

    def __init__(self) -> None:
        self.batches: list[int] = []

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.batches.append(len(texts))
        q = set(query.lower().split())
        return [float(len(q & set(t.lower().split()))) for t in texts]


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database(with_model=False) as database:
        yield database


@pytest.fixture(scope="module")
def corpus() -> list[SourceDocument]:
    return load_corpus(BACKEND)


def factory(url: str) -> tuple[Any, SqlAlchemyUnitOfWorkFactory]:
    engine = create_async_engine(url)
    return engine, SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))


async def ingest(
    db: Database, docs: list[SourceDocument], embedder: FakeEmbedder
) -> tuple[int, int, int]:
    engine, uow = factory(db.owner_url)
    try:
        await sync_corpus(uow, docs, corpus_version="1.0")
        r = await sync_chunks(uow, docs, RecursiveChunker(), embedder)
        return r.upserted, r.deleted, r.unchanged
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def ingested(db: Database, corpus: list[SourceDocument]) -> int:
    upserted, deleted, unchanged = asyncio.run(ingest(db, corpus, FakeEmbedder()))
    assert (deleted, unchanged) == (0, 0)
    return upserted


def test_chunk_sync_is_idempotent_and_embeds_only_changes(
    db: Database, corpus: list[SourceDocument], ingested: int
) -> None:
    assert ingested > len(corpus)  # recursive splits the longer documents
    embedder = FakeEmbedder()
    assert asyncio.run(ingest(db, corpus, embedder)) == (0, 0, ingested)
    assert embedder.embedded == 0

    edited = dataclasses.replace(corpus[0], body=corpus[0].body + " Revised.")
    changed = asyncio.run(ingest(db, [edited, *corpus[1:]], embedder))
    assert changed[0] >= 1
    assert embedder.embedded == changed[0]
    assert asyncio.run(ingest(db, corpus, FakeEmbedder()))[0] == changed[0]  # back again


def test_retrievers_as_the_app_role(db: Database, ingested: int) -> None:
    async def run(kind: RetrieverName, reranker: FakeReranker | None) -> list[str]:
        engine, uow = factory(db.app_url)
        try:
            retriever = await Retriever.load(
                uow, chunker="recursive", retriever=kind, embedder=FakeEmbedder(), reranker=reranker
            )
            return [h.chunk_id for h in await retriever.search("card testing attack", 6)]
        finally:
            await engine.dispose()

    reranker = FakeReranker()
    results = {
        kind: asyncio.run(run(kind, reranker))
        for kind in ("lexical", "dense", "hybrid", "hybrid_rerank")
    }
    assert all(len(ids) == 6 and len(set(ids)) == 6 for ids in results.values())
    assert reranker.batches == [20]  # the reranker sees the top 20 fused candidates
    assert any(
        i.startswith(("handbook/H-04#", "glossary/card-testing#")) for i in results["lexical"]
    )


def test_lexical_chunk_search_filters_by_kind(db: Database, ingested: int) -> None:
    async def search() -> list[str]:
        engine, uow = factory(db.app_url)
        try:
            async with uow() as u:
                hits = await u.chunks.search(
                    "VELOCITY_5M decline", chunker="recursive", k=3, kind="handbook"
                )
                return [h.kind for h in hits]
        finally:
            await engine.dispose()

    kinds = asyncio.run(search())
    assert kinds
    assert set(kinds) == {"handbook"}


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE chunks SET text = 'tampered'",
        "DELETE FROM chunks",
    ],
)
def test_app_role_cannot_write_chunks(db: Database, ingested: int, sql: str) -> None:
    async def attempt() -> None:
        engine = create_async_engine(db.app_url)
        try:
            async with engine.begin() as conn:
                await conn.exec_driver_sql(sql)
        finally:
            await engine.dispose()

    with pytest.raises(DBAPIError, match="permission denied"):
        asyncio.run(attempt())


def test_faithfulness_calls_go_through_the_ledger(db: Database, ingested: int) -> None:
    async def scenario() -> None:
        engine, uow = factory(db.app_url)
        try:
            retriever = await Retriever.load(uow, chunker="recursive", retriever="lexical")
            context = chunk_context(await retriever.search("card testing attack", 6))
            free = LedgerConfig(2.0, 0.25, 0.0, 0.0)
            graded = await evaluate_answer(
                LedgeredLLM(uow, MockLLMClient(), free), "Q02", "card testing?", context
            )
            assert (graded.claims, graded.supported, graded.error) == (1, 1, None)

            fabricated = await evaluate_answer(
                LedgeredLLM(uow, MockLLMClient("fabricate"), free), "Q04", "q", context
            )
            assert fabricated.out_of_context_citations == 1

            broke = LedgerConfig(0.0, 0.25, 0.20, 1.25)  # any priced call exceeds $0
            with pytest.raises(BudgetExhaustedError):
                await evaluate_answer(LedgeredLLM(uow, MockLLMClient(), broke), "Q06", "q", context)
        finally:
            await engine.dispose()

    asyncio.run(scenario())
    rows = asyncio.run(
        owner_query(
            db,
            "SELECT prompt_version, outcome, count(*) FROM llm_usage WHERE case_id IS NULL "
            "GROUP BY 1, 2 ORDER BY 1",
        )
    )
    assert rows == [("rag-answer-v1", "ok", 2), ("rag-judge-v1", "ok", 2)]


def test_deleting_a_document_deletes_its_chunks(
    db: Database, corpus: list[SourceDocument], ingested: int
) -> None:
    key = corpus[-1].source_key
    asyncio.run(owner_query(db, "DELETE FROM documents WHERE source_key = :k", k=key))
    assert asyncio.run(
        owner_query(db, "SELECT count(*) FROM chunks WHERE source_key = :k", k=key)
    ) == [(0,)]


def test_search_reports_stage_timings(db: Database, ingested: int) -> None:
    async def stages(kind: RetrieverName) -> set[str]:
        engine, uow = factory(db.app_url)
        try:
            retriever = await Retriever.load(
                uow,
                chunker="recursive",
                retriever=kind,
                embedder=FakeEmbedder(),
                reranker=FakeReranker(),
            )
            timings: dict[str, float] = {}
            await retriever.search("card testing attack", 6, timings)
            assert all(ms >= 0 for ms in timings.values())
            return set(timings)
        finally:
            await engine.dispose()

    assert asyncio.run(stages("lexical")) == {"lexical"}
    assert asyncio.run(stages("dense")) == {"embed", "dense"}
    assert asyncio.run(stages("hybrid_rerank")) == {"embed", "dense", "lexical", "fuse", "rerank"}


def test_routed_pipeline_runs_and_reports_the_route_stage(db: Database, ingested: int) -> None:
    async def run() -> tuple[list[str], set[str]]:
        engine, uow = factory(db.app_url)
        try:
            retriever = await Retriever.load(
                uow,
                chunker="recursive",
                retriever="hybrid_rerank",
                embedder=FakeEmbedder(),
                reranker=FakeReranker(),
                routing={"temperature": 0.02, "threshold": 0.0, "boost": 2.0},
            )
            assert retriever.router is not None
            timings: dict[str, float] = {}
            hits = await retriever.search("have we seen similar past cases", 6, timings)
            return [h.chunk_id for h in hits], set(timings)
        finally:
            await engine.dispose()

    ids, stages = asyncio.run(run())
    assert len(ids) == 6
    assert "route" in stages


def test_chunks_carry_their_document_title_weighted_in_search(db: Database, ingested: int) -> None:
    rows = asyncio.run(
        owner_query(
            db,
            "SELECT count(*) FILTER (WHERE c.title <> d.title), "
            "count(*) FILTER (WHERE NOT c.tsv @@ to_tsquery('english', 'card')) "
            "FROM chunks c JOIN documents d USING (source_key) "
            "WHERE d.title ILIKE '%card testing%'",
        )
    )
    assert rows == [(0, 0)]  # every chunk of a "card testing" document matches via its title


def test_retrieval_service_answers_with_ranked_chunks(db: Database, ingested: int) -> None:
    """The internal service (ADR-044 step 5): validated input, ranked chunks, stage timings,
    problem+json on bad input."""
    import httpx

    from apps.rag_service.main import create_app
    from tests.helpers import make_settings

    async def scenario() -> None:
        engine, uow = factory(db.app_url)
        try:
            retriever = await Retriever.load(
                uow,
                chunker="recursive",
                retriever="hybrid_rerank",
                embedder=FakeEmbedder(),
                reranker=FakeReranker(),
            )
            app = create_app(make_settings(database_url=db.app_url), retriever=retriever)
            async with (
                app.router.lifespan_context(app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://rag"
                ) as http,
            ):
                assert (await http.get("/readyz")).json() == {
                    "status": "ready",
                    "pipeline": "recursive/hybrid_rerank",
                }
                resp = await http.post("/v1/retrieve", json={"query": "card testing", "k": 4})
                assert resp.status_code == 200
                body = resp.json()
                assert len(body["chunks"]) == 4
                scores = [c["score"] for c in body["chunks"]]
                assert scores == sorted(scores, reverse=True)
                assert {"rerank", "total"} <= set(body["timings_ms"])
                bad = await http.post("/v1/retrieve", json={"query": "", "k": 99})
                assert bad.status_code == 422
                assert bad.headers["content-type"].startswith("application/problem+json")
        finally:
            await engine.dispose()

    asyncio.run(scenario())
