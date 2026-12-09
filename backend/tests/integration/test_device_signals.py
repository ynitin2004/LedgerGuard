"""M11 device features on the hot path: rule set 1.1 and tenant isolation.

The device lookup's index use is checked in test_worker_query_plans.py.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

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

        device_keys = (
            "has_device",
            "device_customers_30d",
            "customer_devices_30d",
            "device_new_for_customer",
            "device_failed_24h",
        )
        assert {k: plain["feature_snapshot"][k] for k in device_keys} == dict.fromkeys(
            device_keys, 0
        )

    asyncio.run(scenario())
