"""M15: merchants list their webhook deliveries and redeliver a dead one through the API.

Scoped to the merchant's own endpoints (404 otherwise), newest first with a keyset cursor,
redelivery only for the latest attempt of a dead delivery on an active endpoint, never
twice (a repeat or a concurrent request gets 409), and audited as the merchant.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from tests.integration.test_webhooks_admin import LOCAL_OK, fan_out, payment, send
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def _down(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503)


def _up(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200)


async def _dead_endpoint(db: Database, name: str, payments: int = 1) -> tuple[Any, str]:
    """A merchant whose endpoint failed every attempt of ``payments`` events (all dead)."""
    merchant = await new_client(db, name)
    key = {"X-API-Key": merchant.raw_key}
    async with api_client(db, **LOCAL_OK) as http:
        created = await http.post(
            "/v1/webhook-endpoints",
            json={"url": "http://127.0.0.1:9009/down", "events": ["transaction.evaluated"]},
            headers=key,
        )
        assert created.status_code == 201, created.text
        for i in range(payments):
            r = await http.post(
                "/v1/transactions",
                json=payment(f"cus_{name}_{i}"),
                headers={**key, "Idempotency-Key": f"{name}-{i}"},
            )
            assert r.status_code == 201, r.text
    await fan_out(db, merchant.client.id)
    await send(db, _down, rounds=6)
    return merchant, created.json()["id"]


def test_the_log_is_scoped_newest_first_paged_and_filtered(db: Database) -> None:
    async def scenario() -> None:
        merchant, endpoint = await _dead_endpoint(db, "log", payments=2)
        other = await new_client(db, "log-other")
        url = f"/v1/webhook-endpoints/{endpoint}/deliveries"
        async with api_client(db, **LOCAL_OK) as http:
            key = {"X-API-Key": merchant.raw_key}
            seen: list[dict[str, Any]] = []
            cursor = None
            while True:
                params: dict[str, Any] = {"limit": 3}
                if cursor:
                    params["cursor"] = cursor
                r = await http.get(url, params=params, headers=key)
                assert r.status_code == 200, r.text
                body = r.json()
                seen.extend(body["items"])
                cursor = body["next_cursor"]
                if cursor is None:
                    break
            assert len(seen) == len({d["id"] for d in seen}) == 10  # 2 events x 5 attempts
            stamps = [(d["created_at"], d["id"]) for d in seen]
            assert stamps == sorted(stamps, reverse=True)
            assert "payload" not in seen[0]
            assert {d["http_status"] for d in seen} == {503}

            dead = (await http.get(url, params={"status": "dead"}, headers=key)).json()
            assert [(d["attempt"], d["status"]) for d in dead["items"]] == [(5, "dead")] * 2
            assert dead["next_cursor"] is None

            assert (await http.get(url, params={"cursor": "nope"}, headers=key)).status_code == 400
            assert (await http.get(url, params={"status": "lost"}, headers=key)).status_code == 422
            # Another merchant cannot read it, nor learn that the endpoint exists.
            r = await http.get(url, headers={"X-API-Key": other.raw_key})
            assert r.status_code == 404
            assert r.json()["title"] == "Webhook endpoint not found"

    asyncio.run(scenario())


def test_redelivery_rules_and_a_successful_retry(db: Database) -> None:
    async def scenario() -> None:
        merchant, endpoint = await _dead_endpoint(db, "redo")
        other = await new_client(db, "redo-other")
        key = {"X-API-Key": merchant.raw_key}
        base = f"/v1/webhook-endpoints/{endpoint}/deliveries"
        async with api_client(db, **LOCAL_OK) as http:
            by_attempt = {
                d["attempt"]: d for d in (await http.get(base, headers=key)).json()["items"]
            }
            dead, failed = by_attempt[5], by_attempt[4]

            # Another merchant: 404, whether it names the endpoint or not.
            r = await http.post(
                f"{base}/{dead['id']}/redeliver", headers={"X-API-Key": other.raw_key}
            )
            assert r.status_code == 404
            r = await http.post(f"{base}/{failed['id']}/redeliver", headers=key)
            assert r.status_code == 409, r.text  # not dead
            assert "only a dead delivery" in r.json()["detail"]

            r = await http.post(f"{base}/{dead['id']}/redeliver", headers=key)
            assert r.status_code == 202, r.text
            scheduled = r.json()
            assert (scheduled["attempt"], scheduled["status"]) == (6, "pending")
            assert scheduled["event_id"] == dead["event_id"]
            r = await http.post(f"{base}/{dead['id']}/redeliver", headers=key)
            assert r.status_code == 409  # already redelivered: never scheduled twice
            assert "later attempt" in r.json()["detail"]

        await send(db, _up)
        audit = await owner_query(
            db,
            "SELECT actor, resource_id, metadata FROM audit_events "
            "WHERE action = 'webhook_delivery.redeliver' AND actor = :a",
            a=f"api_client:{merchant.client.id}",
        )
        assert audit == [
            (
                f"api_client:{merchant.client.id}",
                scheduled["id"],
                {"attempt": 6, "redelivers": dead["id"]},
            )
        ]
        async with api_client(db, **LOCAL_OK) as http:
            newest = (await http.get(base, headers=key)).json()["items"][0]
        assert (newest["id"], newest["attempt"], newest["status"], newest["http_status"]) == (
            scheduled["id"],
            6,
            "succeeded",
            200,
        )

    asyncio.run(scenario())


def test_concurrent_redeliveries_schedule_one_attempt(db: Database) -> None:
    async def scenario() -> None:
        merchant, endpoint = await _dead_endpoint(db, "race")
        key = {"X-API-Key": merchant.raw_key}
        base = f"/v1/webhook-endpoints/{endpoint}/deliveries"
        async with api_client(db, **LOCAL_OK) as http:
            dead = (await http.get(base, params={"status": "dead"}, headers=key)).json()["items"]
            url = f"{base}/{dead[0]['id']}/redeliver"
            results = await asyncio.gather(*(http.post(url, headers=key) for _ in range(8)))
        assert sorted(r.status_code for r in results) == [202] + [409] * 7
        rows = await owner_query(
            db,
            "SELECT count(*) FROM webhook_deliveries WHERE endpoint_id = :e AND attempt = 6",
            e=endpoint,
        )
        assert rows == [(1,)]

    asyncio.run(scenario())


def test_a_disabled_endpoint_gets_no_redelivery(db: Database) -> None:
    async def scenario() -> None:
        merchant, endpoint = await _dead_endpoint(db, "off")
        key = {"X-API-Key": merchant.raw_key}
        base = f"/v1/webhook-endpoints/{endpoint}/deliveries"
        async with api_client(db, **LOCAL_OK) as http:
            dead = (await http.get(base, params={"status": "dead"}, headers=key)).json()["items"]
            assert (
                await http.delete(f"/v1/webhook-endpoints/{endpoint}", headers=key)
            ).status_code == 204
            # The log stays readable after the endpoint is disabled.
            assert (await http.get(base, headers=key)).status_code == 200
            r = await http.post(f"{base}/{dead[0]['id']}/redeliver", headers=key)
        assert r.status_code == 409
        assert r.json()["detail"] == "the endpoint is disabled"

    asyncio.run(scenario())
