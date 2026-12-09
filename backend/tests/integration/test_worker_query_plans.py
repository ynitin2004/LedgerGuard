"""The workers' hot queries can be served by their indexes (M9.1, ADR-050).

Each index is partial or covering, so a small change to the query (an extra OR arm, a
dropped predicate, another column) silently stops the planner from using it, and the query
goes back to a full scan that only hurts once tables are large. These tests capture the SQL
the repositories actually send and EXPLAIN it with sequential scans disabled: if the planner
still cannot use the index, the query and the index no longer match.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ledgerguard.application.ports import UnitOfWork
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


async def captured_sql(
    db: Database, call: Callable[[UnitOfWork], Awaitable[Any]], needle: str
) -> tuple[str, Any]:
    """Run ``call`` in a unit of work; return the one statement containing ``needle``."""
    engine = create_async_engine(db.app_url)  # workers run as the app role
    seen: list[tuple[str, Any]] = []

    def keep(_c: Any, _cur: Any, statement: str, parameters: Any, *_: Any) -> None:
        seen.append((statement, parameters))

    event.listen(engine.sync_engine, "before_cursor_execute", keep)
    try:
        async with SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))() as uow:
            await call(uow)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", keep)
        await engine.dispose()
    matches = [s for s in seen if needle in s[0]]
    assert len(matches) == 1, [s[0][:80] for s in seen]
    return matches[0]


async def plan(db: Database, statement: str, parameters: Any) -> str:
    engine: AsyncEngine = create_async_engine(db.app_url)
    try:
        async with engine.connect() as conn:
            await conn.exec_driver_sql("SET enable_seqscan = off")
            rows = await conn.exec_driver_sql(f"EXPLAIN {statement}", parameters)
            return "\n".join(r[0] for r in rows)
    finally:
        await engine.dispose()


async def one_payment(db: Database) -> tuple[UUID, UUID]:
    issued = await new_client(db)
    async with api_client(db) as http:
        body = (
            await http.post(
                "/v1/transactions",
                json={
                    "amount_minor": 1_200_000,
                    "currency": "USD",
                    "merchant_id": "m_plans",
                    "merchant_category": "5411",
                    "customer_token": "cus_plans",
                },
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": "plans-1"},
            )
        ).json()
    txn = UUID(body["id"])
    rows = await owner_query(db, "SELECT id FROM risk_decisions WHERE transaction_id = :t", t=txn)
    return txn, rows[0][0]


def test_the_case_lease_can_use_the_claimable_index(db: Database) -> None:
    async def scenario() -> None:
        sql, params = await captured_sql(
            db, lambda uow: uow.cases.lease(limit=5, lease_s=60), "investigation_cases"
        )
        assert "ix_investigation_cases_claimable" in await plan(db, sql, params)

    asyncio.run(scenario())


def test_the_budget_sums_can_use_the_paid_rows_index(db: Database) -> None:
    async def scenario() -> None:
        sql, params = await captured_sql(db, lambda uow: uow.llm_usage.total_spend(), "llm_usage")
        assert "ix_llm_usage_paid" in await plan(db, sql, params)

    asyncio.run(scenario())


def test_the_merchant_baseline_is_an_index_only_scan(db: Database) -> None:
    async def scenario() -> None:
        txn, decision = await one_payment(db)
        sql, params = await captured_sql(
            db,
            lambda uow: uow.cases.gather_evidence(txn, decision),
            "percentile_disc",
        )
        explained = await plan(db, sql, params)
        assert "Index Only Scan using ix_transactions_client_merchant_created_at" in explained

    asyncio.run(scenario())


def test_the_hot_path_device_lookup_uses_the_partial_device_index(db: Database) -> None:
    # M11: the repository's own device_history query (not a copy) must match the partial
    # covering index, or every payment with a device scans the tenant's transactions.
    async def scenario() -> None:
        issued = await new_client(db)
        sql, params = await captured_sql(
            db,
            lambda uow: uow.transactions.device_history(
                client_id=issued.client.id,
                device_id="dev_plans_0001",
                now=datetime.now(UTC),
                limit=500,
            ),
            "device_id",
        )
        assert "ix_transactions_client_device_created_at" in await plan(db, sql, params)

    asyncio.run(scenario())
