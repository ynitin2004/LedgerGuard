"""M5 webhooks (SSRF guard, signed delivery, retry schedule asserted, dead after 5) and
admin API (create / revoke clients, models) on real Postgres."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import httpx
import jwt
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from apps.api.main import webhook_url_checker
from ledgerguard.application.events import process_once
from ledgerguard.application.webhooks import WebhookFanout, WebhookSender, redeliver_dead
from ledgerguard.domain.webhooks import RETRY_SCHEDULE_S, SIGNATURE_HEADER, verify
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.helpers import make_settings
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration

SECRET = "integration-jwt-secret-0123456789abcdef0123"
MASTER = "integration-webhook-master-key-0123456789"
LOCAL_OK = {"webhook_master_key": MASTER, "webhook_allow_insecure": True, "jwt_secret": SECRET}


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def admin_headers() -> dict[str, str]:
    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": "root",
        "exp": int(time.time()) + 600,
        "app_metadata": {"role": "admin"},
    }
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


def payment(customer: str) -> dict[str, Any]:
    return {
        "merchant_id": "m_1",
        "merchant_category": "5411",
        "customer_token": customer,
        "amount_minor": 1234,
        "currency": "USD",
    }


async def fan_out(db: Database, client_id: Any) -> None:
    rows = await owner_query(
        db,
        "SELECT o.event_id, o.event_type, o.schema_version, o.aggregate_id, o.payload "
        "FROM outbox_events o JOIN transactions t ON t.id::text = o.aggregate_id "
        "WHERE t.client_id = :c",
        c=client_id,
    )
    engine = create_async_engine(db.app_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        for r in rows:
            await process_once(factory, "webhook-sender", Envelope(*r), WebhookFanout())
    finally:
        await engine.dispose()


async def send(db: Database, handler: Any, rounds: int = 1) -> None:
    engine = create_async_engine(db.app_url)
    checker = webhook_url_checker(make_settings(**LOCAL_OK))
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            sender = WebhookSender(factory, http, MASTER, checker)
            for _ in range(rounds):
                await sender.run_once()
                # Make the next attempt due now by shifting BOTH timestamps back by the same
                # amount: the scheduled gap (asserted below) is preserved.
                await owner_query(
                    db,
                    "UPDATE webhook_deliveries "
                    "SET created_at = created_at - (next_retry_at - now()), "
                    "next_retry_at = now() WHERE status = 'pending' AND next_retry_at > now()",
                )
    finally:
        await engine.dispose()


def test_unsafe_webhook_urls_are_refused_at_registration(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "ssrf")
        async with api_client(db, webhook_master_key=MASTER) as http:  # production rules
            for url in (
                "http://127.0.0.1:9009/hook",
                "https://169.254.169.254/x",
                "https://10.1.2.3/h",
            ):
                r = await http.post(
                    "/v1/webhook-endpoints",
                    json={"url": url, "events": ["transaction.evaluated"]},
                    headers={"X-API-Key": merchant.raw_key},
                )
                assert r.status_code == 422, url
                assert r.json()["type"] == "urn:ledgerguard:problem:unsafe-webhook-url"

    asyncio.run(scenario())


def test_signed_delivery_succeeds_and_receiver_can_verify(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "hooks-ok")
        async with api_client(db, **LOCAL_OK) as http:
            created = await http.post(
                "/v1/webhook-endpoints",
                json={"url": "http://127.0.0.1:9009/hook", "events": ["transaction.evaluated"]},
                headers={"X-API-Key": merchant.raw_key},
            )
            assert created.status_code == 201
            secret = created.json()["secret"]
            listed = (
                await http.get("/v1/webhook-endpoints", headers={"X-API-Key": merchant.raw_key})
            ).json()
            assert "secret" not in listed["items"][0]  # shown once only
            await http.post(
                "/v1/transactions",
                json=payment("cus_hook"),
                headers={"X-API-Key": merchant.raw_key, "Idempotency-Key": "h1"},
            )
        await fan_out(db, merchant.client.id)
        received: list[httpx.Request] = []

        def receiver(request: httpx.Request) -> httpx.Response:
            received.append(request)
            return httpx.Response(200)

        await send(db, receiver)
        assert len(received) == 1
        req = received[0]
        assert verify(secret, req.headers[SIGNATURE_HEADER], req.content, int(time.time()))
        assert req.headers["LedgerGuard-Event-Type"] == "transaction.evaluated"
        rows = await owner_query(
            db,
            "SELECT d.status, d.attempt, d.http_status FROM webhook_deliveries d "
            "JOIN webhook_endpoints e ON e.id = d.endpoint_id WHERE e.client_id = :c",
            c=merchant.client.id,
        )
        assert rows == [("succeeded", 1, 200)]

    asyncio.run(scenario())


def test_failing_receiver_follows_the_retry_schedule_then_dead(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "hooks-fail")
        async with api_client(db, **LOCAL_OK) as http:
            await http.post(
                "/v1/webhook-endpoints",
                json={"url": "http://127.0.0.1:9009/down", "events": ["transaction.evaluated"]},
                headers={"X-API-Key": merchant.raw_key},
            )
            await http.post(
                "/v1/transactions",
                json=payment("cus_down"),
                headers={"X-API-Key": merchant.raw_key, "Idempotency-Key": "d1"},
            )
        await fan_out(db, merchant.client.id)
        calls = 0

        def broken(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503)

        await send(db, broken, rounds=7)  # more rounds than attempts: must stop at 5
        assert calls == 5
        rows = await owner_query(
            db,
            "SELECT d.attempt, d.status, d.http_status, "
            "extract(epoch FROM d.next_retry_at - d.created_at) FROM webhook_deliveries d "
            "JOIN webhook_endpoints e ON e.id = d.endpoint_id WHERE e.client_id = :c "
            "ORDER BY d.attempt",
            c=merchant.client.id,
        )
        assert [r[0] for r in rows] == [1, 2, 3, 4, 5]
        assert [r[1] for r in rows] == ["failed"] * 4 + ["dead"]
        assert {r[2] for r in rows} == {503}
        # Attempt n+1 was scheduled RETRY_SCHEDULE_S[n-1] seconds after attempt n failed.
        assert [round(float(r[3])) for r in rows[1:]] == list(RETRY_SCHEDULE_S)

    asyncio.run(scenario())


def test_admin_creates_and_revokes_clients_and_lists_models(db: Database) -> None:
    async def scenario() -> None:
        async with api_client(db, jwt_secret=SECRET, api_key_cache_ttl_s=0) as http:
            created = await http.post(
                "/v1/admin/api-clients", json={"name": "via-admin"}, headers=admin_headers()
            )
            assert created.status_code == 201
            key, client_id = created.json()["api_key"], created.json()["id"]
            ok = await http.post(
                "/v1/transactions",
                json=payment("cus_admin"),
                headers={"X-API-Key": key, "Idempotency-Key": "a1"},
            )
            assert ok.status_code == 201
            revoked = await http.post(
                f"/v1/admin/api-clients/{client_id}/revoke", headers=admin_headers()
            )
            assert revoked.status_code == 200
            after = await http.post(
                "/v1/transactions",
                json=payment("cus_admin"),
                headers={"X-API-Key": key, "Idempotency-Key": "a2"},
            )
            assert after.status_code == 401
            models = (await http.get("/v1/admin/models", headers=admin_headers())).json()["items"]
            assert any(m["model_version"] == "v1" and m["active"] for m in models)
            missing = await http.post("/v1/admin/models/v99/activate", headers=admin_headers())
            assert missing.status_code == 404
        audited = await owner_query(
            db, "SELECT action FROM audit_events WHERE resource_id = :c", c=client_id
        )
        assert [a for (a,) in audited] == ["api_client.revoked"]

    asyncio.run(scenario())


def test_a_disabled_endpoint_gets_no_more_retries(db: Database) -> None:
    """M9.1 defect: lease_due ignored the endpoint's status, so a merchant who deleted
    (disabled) an endpoint kept receiving its pending retries."""

    async def scenario() -> None:
        merchant = await new_client(db, "hooks-disabled")
        headers = {"X-API-Key": merchant.raw_key}
        async with api_client(db, **LOCAL_OK) as http:
            created = await http.post(
                "/v1/webhook-endpoints",
                json={"url": "http://127.0.0.1:9009/gone", "events": ["transaction.evaluated"]},
                headers=headers,
            )
            await http.post(
                "/v1/transactions",
                json=payment("cus_gone"),
                headers={**headers, "Idempotency-Key": "g1"},
            )
            await fan_out(db, merchant.client.id)
            calls = 0

            def broken(request: httpx.Request) -> httpx.Response:
                nonlocal calls
                calls += 1
                return httpx.Response(503)

            await send(db, broken)  # attempt 1 fails, attempt 2 is scheduled
            assert calls == 1
            gone = await http.delete(
                f"/v1/webhook-endpoints/{created.json()['id']}", headers=headers
            )
            assert gone.status_code == 204
            await send(db, broken, rounds=3)
        assert calls == 1  # nothing more is sent to the disabled endpoint
        rows = await owner_query(
            db,
            "SELECT d.attempt, d.status FROM webhook_deliveries d "
            "JOIN webhook_endpoints e ON e.id = d.endpoint_id WHERE e.client_id = :c "
            "ORDER BY d.attempt",
            c=merchant.client.id,
        )
        assert rows == [(1, "failed"), (2, "pending")]

    asyncio.run(scenario())


def test_merchants_cannot_reach_each_others_decisions_or_endpoints(db: Database) -> None:
    """M9.1: cross-tenant checks for GET /v1/transactions/{id}/decisions and the webhook
    endpoint list and delete (merchant API keys)."""

    async def scenario() -> None:
        a, b = await new_client(db, "tenant-a"), await new_client(db, "tenant-b")
        ha, hb = {"X-API-Key": a.raw_key}, {"X-API-Key": b.raw_key}
        async with api_client(db, **LOCAL_OK) as http:
            txn = (
                await http.post(
                    "/v1/transactions",
                    json=payment("cus_iso"),
                    headers={**ha, "Idempotency-Key": "iso1"},
                )
            ).json()["id"]
            endpoint = (
                await http.post(
                    "/v1/webhook-endpoints",
                    json={"url": "http://127.0.0.1:9009/a", "events": ["transaction.evaluated"]},
                    headers=ha,
                )
            ).json()["id"]

            own = await http.get(f"/v1/transactions/{txn}/decisions", headers=ha)
            assert own.status_code == 200
            assert len(own.json()) == 1
            other = await http.get(f"/v1/transactions/{txn}/decisions", headers=hb)
            assert other.status_code == 404
            body = other.json()  # problem+json; `instance` echoes the URL B asked for
            assert body["status"] == 404
            assert not {"decision", "score", "reason_codes", "feature_snapshot"} & set(body)

            listed = await http.get("/v1/webhook-endpoints", headers=hb)
            assert listed.status_code == 200
            assert listed.json()["items"] == []
            deleted = await http.delete(f"/v1/webhook-endpoints/{endpoint}", headers=hb)
            assert deleted.status_code == 404
            mine = (await http.get("/v1/webhook-endpoints", headers=ha)).json()["items"]
        assert [(e["id"], e["status"]) for e in mine] == [(endpoint, "active")]

    asyncio.run(scenario())


async def redeliver(db: Database, delivery_id: Any) -> list[tuple[Any, Any, int]]:
    engine = create_async_engine(db.app_url)  # the operator command runs as the app role
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        return await redeliver_dead(factory, delivery_id, "test-operator")
    finally:
        await engine.dispose()


def test_an_operator_can_redeliver_a_dead_webhook_once(db: Database) -> None:
    """M9.1 (FAILURE_MATRIX F11): after the merchant fixes the endpoint, an operator
    schedules one more attempt for a dead delivery; it is audited and idempotent."""

    async def scenario() -> None:
        merchant = await new_client(db, "hooks-redeliver")
        headers = {"X-API-Key": merchant.raw_key}
        async with api_client(db, **LOCAL_OK) as http:
            await http.post(
                "/v1/webhook-endpoints",
                json={"url": "http://127.0.0.1:9009/fixed", "events": ["transaction.evaluated"]},
                headers=headers,
            )
            await http.post(
                "/v1/transactions",
                json=payment("cus_fixed"),
                headers={**headers, "Idempotency-Key": "f1"},
            )
        await fan_out(db, merchant.client.id)
        await send(db, lambda request: httpx.Response(503), rounds=6)
        query = (
            "SELECT d.id, d.attempt, d.status FROM webhook_deliveries d "
            "JOIN webhook_endpoints e ON e.id = d.endpoint_id WHERE e.client_id = :c "
            "ORDER BY d.attempt"
        )
        rows = await owner_query(db, query, c=merchant.client.id)
        dead_id = rows[-1][0]
        assert (rows[-1][1], rows[-1][2]) == (5, "dead")

        scheduled = await redeliver(db, dead_id)
        assert [attempt for _, _, attempt in scheduled] == [6]
        assert await redeliver(db, dead_id) == []  # a later attempt exists: idempotent
        received: list[httpx.Request] = []

        def fixed(request: httpx.Request) -> httpx.Response:
            received.append(request)
            return httpx.Response(200)

        await send(db, fixed)
        assert len(received) == 1
        assert received[0].headers["LedgerGuard-Attempt"] == "6"
        rows = await owner_query(db, query, c=merchant.client.id)
        assert [(r[1], r[2]) for r in rows[-2:]] == [(5, "dead"), (6, "succeeded")]
        audit = await owner_query(
            db,
            "SELECT actor, action FROM audit_events WHERE resource_id = :r",
            r=str(scheduled[0][0]),
        )
        assert audit == [("operator:test-operator", "webhook_delivery.redeliver")]

    asyncio.run(scenario())


def test_dead_deliveries_of_a_disabled_endpoint_are_not_redelivered(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "hooks-redeliver-off")
        headers = {"X-API-Key": merchant.raw_key}
        async with api_client(db, **LOCAL_OK) as http:
            endpoint = (
                await http.post(
                    "/v1/webhook-endpoints",
                    json={"url": "http://127.0.0.1:9009/off", "events": ["transaction.evaluated"]},
                    headers=headers,
                )
            ).json()["id"]
            await http.post(
                "/v1/transactions",
                json=payment("cus_off"),
                headers={**headers, "Idempotency-Key": "o1"},
            )
            await fan_out(db, merchant.client.id)
            await send(db, lambda request: httpx.Response(503), rounds=6)
            await http.delete(f"/v1/webhook-endpoints/{endpoint}", headers=headers)
        dead = await owner_query(
            db,
            "SELECT d.id FROM webhook_deliveries d WHERE d.endpoint_id = :e AND d.status = 'dead'",
            e=UUID(endpoint),
        )
        assert len(dead) == 1
        assert await redeliver(db, dead[0][0]) == []

    asyncio.run(scenario())
