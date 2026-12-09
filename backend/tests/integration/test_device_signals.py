"""M11 device features on the hot path: rule set 1.1, tenant isolation, index use."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.pg import Database, api_client, migrated_database, new_client

pytestmark = pytest.mark.integration

DEVICE = "dev_shared_0001"


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def payment(customer: str, **extra: Any) -> dict[str, Any]:
    return {
        "merchant_id": "m_7",
        "merchant_category": "5411",
        "customer_token": customer,
        "amount_minor": 1250,
        "currency": "USD",
        **extra,
    }


async def decide(http: Any, key: str, idem: str, body: dict[str, Any]) -> dict[str, Any]:
    resp = await http.post(
        "/v1/transactions", json=body, headers={"X-API-Key": key, "Idempotency-Key": idem}
    )
    assert resp.status_code == 201, resp.text
    (decision,) = (
        await http.get(
            f"/v1/transactions/{resp.json()['id']}/decisions", headers={"X-API-Key": key}
        )
    ).json()
    return dict(decision)


def test_a_device_ring_is_flagged_and_never_links_across_tenants(db: Database) -> None:
    async def scenario() -> None:
        a, b = await new_client(db), await new_client(db)
        async with api_client(db) as http:
            seen = [
                await decide(http, a.raw_key, f"a{i}", payment(f"cus_{i}", device_id=DEVICE))
                for i in range(4)
            ]
            # Tenant B uses the same device string: a different device as far as B knows.
            other = await decide(http, b.raw_key, "b0", payment("cus_b", device_id=DEVICE))
            plain = await decide(http, a.raw_key, "a-plain", payment("cus_9"))

        counts = [d["feature_snapshot"]["device_customers_30d"] for d in seen]
        assert counts == [1, 2, 3, 4]
        assert ["SHARED_DEVICE" in d["reason_codes"] for d in seen] == [False] * 3 + [True]
        assert seen[-1]["decision"] in {"review", "decline"}
        assert seen[-1]["rules_version"] == "1.1"

        assert other["feature_snapshot"]["device_customers_30d"] == 1
        assert "SHARED_DEVICE" not in other["reason_codes"]

        assert plain["feature_snapshot"]["has_device"] == 0
        assert plain["feature_snapshot"]["device_customers_30d"] == 0

    asyncio.run(scenario())


def test_the_device_lookup_uses_the_partial_device_index(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        engine = create_async_engine(db.owner_url)
        try:
            async with engine.begin() as conn:
                await conn.execute(text("SET LOCAL enable_seqscan = off"))
                result = await conn.execute(
                    text(
                        "EXPLAIN SELECT created_at, customer_token, status FROM transactions "
                        "WHERE client_id = :c AND device_id = :d "
                        "AND created_at > now() - interval '30 days' AND created_at <= now() "
                        "ORDER BY created_at DESC LIMIT 500"
                    ),
                    {"c": issued.client.id, "d": DEVICE},
                )
                plan = "\n".join(str(r[0]) for r in result.all())
        finally:
            await engine.dispose()
        assert "ix_transactions_client_device_created_at" in plan, plan

    asyncio.run(scenario())
