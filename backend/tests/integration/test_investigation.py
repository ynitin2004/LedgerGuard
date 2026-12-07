"""M4 acceptance on real Postgres with the mock LLM ($0).

- invalid / fabricated evidence IDs are rejected;
- an LLM timeout leaves the transaction (and its decision) untouched;
- the needs_review path works (exhausted attempts, timeout, budget cap);
- cases exist only for review/decline payments, once per payment.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.events import process_once
from ledgerguard.application.investigation import CaseOpener, CaseSummarizer, SummarizerConfig
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.llm import MockLLMClient
from ledgerguard.investigation.prompt import (
    SYSTEM_PROMPT,
    cost_usd,
    estimate_input_tokens,
    user_message,
)
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration

FREE = SummarizerConfig(budget_usd=2.0, price_in_per_mtok=0.0, price_out_per_mtok=0.0)


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def payment(customer: str, amount: int = 300) -> dict[str, Any]:
    return {
        "merchant_id": "m_1",
        "merchant_category": "5411",
        "customer_token": customer,
        "amount_minor": amount,
        "currency": "USD",
    }


async def make_cases(db: Database, customer: str) -> list[UUID]:
    """A velocity burst (4 approves + 1 review) and one declined big payment; consumes
    every resulting event with the investigator and returns the review/decline txn ids."""
    issued = await new_client(db)
    async with api_client(db) as http:
        bodies = [
            (
                await http.post(
                    "/v1/transactions",
                    json=payment(customer, amount),
                    headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"{customer}-{i}"},
                )
            ).json()
            for i, amount in enumerate([300, 300, 300, 300, 300, 1_200_000])
        ]
    rows = await owner_query(
        db,
        "SELECT o.event_id, o.event_type, o.schema_version, o.aggregate_id, o.payload "
        "FROM outbox_events o JOIN transactions t ON t.id::text = o.aggregate_id "
        "WHERE t.client_id = :c",
        c=issued.client.id,
    )
    engine, factory = factory_for(db)
    try:
        for r in rows:
            await process_once(
                factory, "investigator", Envelope(r[0], r[1], r[2], r[3], r[4]), CaseOpener()
            )
    finally:
        await engine.dispose()
    return [UUID(b["id"]) for b in bodies if b["decision"] in ("review", "decline")]


def factory_for(db: Database) -> tuple[Any, SqlAlchemyUnitOfWorkFactory]:
    engine = create_async_engine(db.app_url)  # the investigator runs as the app role
    return engine, SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))


async def case(db: Database, txn: UUID) -> dict[str, Any]:
    rows = await owner_query(
        db,
        "SELECT status, attempts, last_error, summary, evidence_refs, evidence, llm_model, id "
        "FROM investigation_cases WHERE transaction_id = :t",
        t=txn,
    )
    status, attempts, error, summary, refs, evidence, model, case_id = rows[0]
    return {
        "status": status,
        "attempts": attempts,
        "error": error,
        "summary": summary,
        "refs": refs,
        "evidence": evidence,
        "model": model,
        "id": case_id,
    }


async def summarize(db: Database, llm: MockLLMClient, config: SummarizerConfig = FREE) -> None:
    engine, factory = factory_for(db)
    try:
        while await CaseSummarizer(factory, llm, config).run_once(limit=10):
            pass
    finally:
        await engine.dispose()


async def frozen_state(db: Database, txns: list[UUID]) -> list[tuple[Any, ...]]:
    return await owner_query(
        db,
        "SELECT t.id, t.status, t.decision, t.risk_score, d.decision, d.score, d.reason_codes "
        "FROM transactions t JOIN risk_decisions d ON d.transaction_id = t.id "
        "WHERE t.id = ANY(:ids) ORDER BY t.id",
        ids=txns,
    )


async def reset_open(db: Database) -> None:
    """Earlier tests' cases are already finished; only this test's cases stay open."""
    await owner_query(db, "UPDATE investigation_cases SET status = 'closed' WHERE status = 'open'")


def test_cases_only_for_review_and_decline_and_only_once(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_once")
        assert len(txns) == 2  # 5th burst payment (review) + the big one (decline)
        rows = await owner_query(
            db,
            "SELECT decision, priority, status FROM investigation_cases "
            "WHERE transaction_id = ANY(:t) "
            "ORDER BY priority",
            t=txns,
        )
        assert rows == [("decline", 1, "open"), ("review", 2, "open")]
        # Same events again (at-least-once delivery): no second case.
        engine, factory = factory_for(db)
        try:
            again = await owner_query(
                db,
                "SELECT event_id, event_type, schema_version, aggregate_id, payload "
                "FROM outbox_events "
                "WHERE aggregate_id = :a",
                a=str(txns[0]),
            )
            env = Envelope(*again[0])
            assert await process_once(factory, "investigator", env, CaseOpener()) is False
        finally:
            await engine.dispose()
        count = await owner_query(
            db, "SELECT count(*) FROM investigation_cases WHERE transaction_id = :t", t=txns[0]
        )
        assert count[0][0] == 1

    asyncio.run(scenario())


def test_valid_summary_cites_real_evidence_and_never_touches_the_decision(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_valid")
        before = await frozen_state(db, txns)
        llm = MockLLMClient("valid")
        await summarize(db, llm)
        assert llm.calls == 2
        for txn in txns:
            c = await case(db, txn)
            assert c["status"] == "summarized"
            assert c["attempts"] == 1
            assert c["model"] == "mock-llm"
            ids = {e["id"] for e in c["evidence"]}
            assert set(c["refs"]) <= ids
            assert c["summary"]["recommended_action"] in {"escalate", "request_more_info"}
        assert await frozen_state(db, txns) == before
        usage = await owner_query(
            db,
            "SELECT outcome, cost_usd FROM llm_usage WHERE provider = 'mock' AND case_id = :c",
            c=(await case(db, txns[0]))["id"],
        )
        assert usage == [("ok", 0)]

    asyncio.run(scenario())


def test_fabricated_evidence_is_rejected_then_needs_review(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_fake")
        llm = MockLLMClient("fabricate")
        await summarize(db, llm)
        assert llm.calls == 4  # 2 cases x 2 attempts
        for txn in txns:
            c = await case(db, txn)
            assert c["status"] == "needs_review"
            assert c["attempts"] == 2
            assert "does not exist" in c["error"]
            assert c["summary"] is None  # nothing unvalidated is stored
        outcomes = await owner_query(
            db,
            "SELECT outcome FROM llm_usage WHERE case_id = :c",
            c=(await case(db, txns[0]))["id"],
        )
        assert [o for (o,) in outcomes] == ["invalid", "invalid"]

    asyncio.run(scenario())


def test_timeout_leaves_payment_untouched_and_needs_review(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_timeout")
        before = await frozen_state(db, txns)
        await summarize(db, MockLLMClient("timeout"))
        for txn in txns:
            c = await case(db, txn)
            assert (c["status"], c["error"]) == ("needs_review", "LLM timeout")
        assert await frozen_state(db, txns) == before

    asyncio.run(scenario())


def test_budget_cap_blocks_calls_before_they_happen(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_budget")
        engine, factory = factory_for(db)
        try:
            async with factory() as uow:
                spent = float(await uow.llm_usage.total_spend())
        finally:
            await engine.dispose()
        # Priced like gpt-5.4-nano; the remaining budget is smaller than one call's max cost.
        priced = SummarizerConfig(
            budget_usd=spent + 0.0001, price_in_per_mtok=0.20, price_out_per_mtok=1.25
        )
        llm = MockLLMClient("valid")
        await summarize(db, llm, priced)
        assert llm.calls == 0  # refused before calling: the cap holds even for one call
        for txn in txns:
            c = await case(db, txn)
            assert c["status"] == "needs_review"
            assert "budget exhausted" in c["error"]
        engine, factory = factory_for(db)
        try:
            async with factory() as uow:
                assert float(await uow.llm_usage.total_spend()) == pytest.approx(spent)
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_daily_cap_blocks_a_runaway_backlog(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_daily")
        # Plenty of total budget, but today's allowance covers exactly one call: the first
        # reservation (worst case) fits; after it settles at its real cost, a second
        # worst-case reservation would not.
        first = await case(db, txns[0])
        worst = cost_usd(
            estimate_input_tokens(SYSTEM_PROMPT, user_message(first["evidence"])), 400, 0.20, 1.25
        )
        one_call = SummarizerConfig(
            budget_usd=100.0,
            daily_budget_usd=worst * 1.2,
            price_in_per_mtok=0.20,
            price_out_per_mtok=1.25,
        )
        engine, factory = factory_for(db)
        try:
            async with factory() as uow:
                before = float(await uow.llm_usage.total_spend())
        finally:
            await engine.dispose()
        # Older spend recorded today would count too: start from a clean "today".
        await owner_query(
            db,
            "UPDATE llm_usage SET created_at = created_at - interval '2 days' WHERE cost_usd > 0",
        )
        llm = MockLLMClient("valid")
        await summarize(db, llm, one_call)
        statuses = sorted([str((await case(db, t))["status"]) for t in txns])
        assert llm.calls == 1
        assert statuses == ["needs_review", "summarized"]
        assert before >= 0

    asyncio.run(scenario())


def test_billed_error_is_recorded_at_real_cost(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_billed")
        priced = SummarizerConfig(
            budget_usd=100.0,
            daily_budget_usd=100.0,
            price_in_per_mtok=0.20,
            price_out_per_mtok=1.25,
        )
        await summarize(db, MockLLMClient("truncated"), priced)
        c = await case(db, txns[0])
        assert c["status"] == "needs_review"
        assert "truncated" in c["error"]
        rows = await owner_query(
            db,
            "SELECT outcome, input_tokens, output_tokens, cost_usd FROM llm_usage "
            "WHERE case_id = :c",
            c=c["id"],
        )
        # 600 in + 150 out at $0.20 / $1.25 per 1M = $0.0003075 per call, two attempts.
        assert [(o, i, out, float(cost)) for o, i, out, cost in rows] == [
            ("error", 600, 150, 0.0003075)
        ] * 2

    asyncio.run(scenario())


def test_abandoned_lease_is_picked_up_again(db: Database) -> None:
    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_lease")
        # A worker died mid-summary: its lease expired long ago.
        await owner_query(
            db,
            "UPDATE investigation_cases SET status = 'summarizing', "
            "lease_until = now() - interval '1 minute' "
            "WHERE transaction_id = ANY(:t)",
            t=txns,
        )
        await summarize(db, MockLLMClient("valid"))
        assert {(await case(db, t))["status"] for t in txns} == {"summarized"}

    asyncio.run(scenario())


def test_cases_carry_citable_handbook_excerpts(db: Database) -> None:
    """M8: with the corpus ingested, the evidence pack gets the top handbook chunks for the
    rules that fired (``kb:<chunk_id>``), and a summary may cite them."""
    from pathlib import Path

    from ledgerguard.application.corpus import sync_corpus
    from ledgerguard.application.retrieval import sync_chunks
    from ledgerguard.infrastructure.rag_assets import load_corpus
    from ledgerguard.rag.chunking import RecursiveChunker

    docs = load_corpus(Path(__file__).resolve().parents[2])

    async def scenario() -> None:
        engine = create_async_engine(db.owner_url)
        try:
            owner = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            await sync_corpus(owner, docs, corpus_version="1.0")
            await sync_chunks(owner, docs, RecursiveChunker(), None)  # lexical only
        finally:
            await engine.dispose()
        await reset_open(db)
        txns = await make_cases(db, "cus_kb")
        await summarize(db, MockLLMClient("valid"))
        for txn in txns:
            c = await case(db, txn)
            kb = [e for e in c["evidence"] if e["kind"] == "policy"]
            assert len(kb) == 2
            assert all(e["id"].startswith("kb:handbook/H-") for e in kb)
            assert c["status"] == "summarized"
            assert any(r.startswith("kb:") for r in c["refs"])

    asyncio.run(scenario())


def test_an_analyst_action_during_summarising_is_not_overwritten(db: Database) -> None:
    """M9.1 defect: the analyst closes or escalates a case while the worker holds its lease.
    The summary still lands (it is advisory), but the analyst's status must stand."""

    async def scenario() -> None:
        await reset_open(db)
        txns = await make_cases(db, "cus_race")
        engine, factory = factory_for(db)
        try:
            summarizer = CaseSummarizer(factory, MockLLMClient("valid"), FREE)
            async with factory() as uow:
                leased = await uow.cases.lease(limit=10, lease_s=120)
                await uow.commit()
            assert {(await case(db, t))["status"] for t in txns} == {"summarizing"}
            # The analyst acts mid-summary (the state machine allows it from summarizing).
            await owner_query(
                db,
                "UPDATE investigation_cases SET status = CASE priority "
                "WHEN 1 THEN 'closed' ELSE 'escalated' END WHERE transaction_id = ANY(:t)",
                t=txns,
            )
            for leased_case in leased:
                await summarizer.summarize(leased_case)
        finally:
            await engine.dispose()
        declined, reviewed = (await case(db, txns[1])), (await case(db, txns[0]))
        assert declined["status"] == "closed"
        assert reviewed["status"] == "escalated"
        for c in (declined, reviewed):
            assert c["summary"] is not None  # the advisory summary is still stored
            assert c["attempts"] == 1

    asyncio.run(scenario())
