"""M6 failure matrix on real Postgres: F4d (stalled query, exhausted pool) and F12
(connection killed mid-request, idle connections killed).

Each scenario asserts the plan's contract for database trouble: the request fails
fast with a 503 problem (never a hang, never a partial write), and a retry with the
same Idempotency-Key succeeds exactly once.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from ledgerguard.application.api_clients import IssuedApiKey
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration

FAST = {"db_command_timeout_s": 1.0, "db_pool_timeout_s": 1.0, "api_key_cache_ttl_s": 60}


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def payment(customer: str) -> dict[str, Any]:
    return {
        "merchant_id": "m_1",
        "merchant_category": "5411",
        "customer_token": customer,
        "amount_minor": 1500,
        "currency": "USD",
    }


async def post(
    http: httpx.AsyncClient, issued: IssuedApiKey, key: str, customer: str
) -> httpx.Response:
    return await http.post(
        "/v1/transactions",
        json=payment(customer),
        headers={"X-API-Key": issued.raw_key, "Idempotency-Key": key},
    )


@asynccontextmanager
async def table_locked(db: Database, table: str) -> AsyncIterator[AsyncConnection]:
    """Hold an ACCESS EXCLUSIVE lock (as the owner) until the block exits: any write
    to ``table`` stalls, which is how a stuck migration or a long lock looks to the API."""
    engine = create_async_engine(db.owner_url)
    try:
        async with engine.connect() as conn:
            await conn.execute(text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
            yield conn
            await conn.rollback()
    finally:
        await engine.dispose()


async def count_rows(db: Database, customer: str) -> int:
    rows = await owner_query(
        db, "SELECT count(*) FROM transactions WHERE customer_token = :c", c=customer
    )
    return int(rows[0][0])


def assert_db_unavailable(r: httpx.Response) -> None:
    assert r.status_code == 503, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["type"] == "urn:ledgerguard:problem:database-unavailable"
    assert r.headers["Retry-After"] == "1"


def test_stalled_query_fails_fast_and_writes_nothing(db: Database) -> None:
    """F4d: the outbox insert (the last write of the payment) blocks on a lock. The
    request gives up after command_timeout, the earlier inserts roll back with it."""

    async def scenario() -> None:
        issued = await new_client(db, "stall")
        async with api_client(db, **FAST) as http:
            async with table_locked(db, "outbox_events"):
                started = asyncio.get_running_loop().time()
                r = await post(http, issued, "stall-1", "cus_stall")
                elapsed = asyncio.get_running_loop().time() - started
                assert_db_unavailable(r)
                assert elapsed < 3.0  # 1 s timeout, not a hang
                assert await count_rows(db, "cus_stall") == 0  # all-or-nothing
            # Lock released: the client's retry with the same key now succeeds, once.
            retry = await post(http, issued, "stall-1", "cus_stall")
            assert retry.status_code == 201, retry.text
            again = await post(http, issued, "stall-1", "cus_stall")
            assert again.headers.get("Idempotent-Replayed") == "true"
        assert await count_rows(db, "cus_stall") == 1

    asyncio.run(scenario())


def test_exhausted_pool_fails_fast_instead_of_queueing_forever(db: Database) -> None:
    """F4d: with one pooled connection held by a stalled request, the next request waits
    at most pool_timeout and gets a 503; both succeed once the stall clears."""

    async def scenario() -> None:
        issued = await new_client(db, "pool")
        settings = FAST | {"db_pool_size": 1, "db_max_overflow": 0, "db_command_timeout_s": 3.0}
        async with api_client(db, **settings) as http:
            async with table_locked(db, "outbox_events"):
                stalled = asyncio.create_task(post(http, issued, "pool-1", "cus_pool_a"))
                await asyncio.sleep(0.3)  # let it take the only connection
                queued = await post(http, issued, "pool-2", "cus_pool_b")
                assert_db_unavailable(queued)
            first = await stalled
            assert first.status_code == 201, first.text  # lock released before its timeout
            retry = await post(http, issued, "pool-2", "cus_pool_b")
            assert retry.status_code == 201, retry.text
        assert await count_rows(db, "cus_pool_b") == 1

    asyncio.run(scenario())


async def kill_app_connections(db: Database) -> int:
    rows = await owner_query(
        db,
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE usename = 'ledgerguard_app' AND pid <> pg_backend_pid()",
    )
    return len(rows)


def test_connection_killed_mid_request_rolls_back_and_retry_succeeds(db: Database) -> None:
    """F12: the server drops the connection while the payment's transaction is open (a
    failover or a proxy reset looks the same). Nothing is half-written; the retry works."""

    async def scenario() -> None:
        issued = await new_client(db, "failover")
        async with api_client(db, **(FAST | {"db_command_timeout_s": 5.0})) as http:
            async with table_locked(db, "outbox_events"):
                inflight = asyncio.create_task(post(http, issued, "fo-1", "cus_failover"))
                await asyncio.sleep(0.5)
                assert await kill_app_connections(db) >= 1
                r = await inflight
                assert_db_unavailable(r)
                assert await count_rows(db, "cus_failover") == 0
            retry = await post(http, issued, "fo-1", "cus_failover")
            assert retry.status_code == 201, retry.text
        assert await count_rows(db, "cus_failover") == 1

    asyncio.run(scenario())


def test_killed_idle_connections_are_replaced_transparently(db: Database) -> None:
    """F12: after a failover every pooled connection is dead. pool_pre_ping notices and
    reconnects, so the next requests succeed without any error reaching the client."""

    async def scenario() -> None:
        issued = await new_client(db, "preping")
        async with api_client(db, **FAST) as http:
            for i in range(3):
                assert (await post(http, issued, f"pp-{i}", "cus_pp")).status_code == 201
            assert await kill_app_connections(db) >= 1
            results = [await post(http, issued, f"pp-after-{i}", "cus_pp") for i in range(5)]
            assert [r.status_code for r in results] == [201] * 5
        assert await count_rows(db, "cus_pp") == 8

    asyncio.run(scenario())
