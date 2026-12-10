"""Contract tests, consumer and producer side (M15; real Postgres + Redis).

Consumer side: every consumer the worker runs handles the frozen example of every
released (event type, version) through the inbox without an error, and either does its
work or ignores the event on purpose. The examples' ids are swapped for rows that exist
(a consumer may look the transaction up); every other value is the frozen one.

Producer side: the events the app writes to the outbox for a real payment and a real
analyst override parse as their released version and carry exactly the example's fields.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.events import FeatureUpdater, process_once
from ledgerguard.application.investigation import CaseOpener
from ledgerguard.application.shadow import CachedShadowModel, ShadowScorer
from ledgerguard.application.webhooks import WebhookFanout
from ledgerguard.events.schemas import SCHEMAS, Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.redis import RedisVelocityStore, create_redis
from tests.contract.released import load_example, released
from tests.pg import (
    REPO_ROOT,
    Database,
    api_client,
    migrated_database,
    new_client,
    owner_query,
    redis_server,
    register_model,
)

pytestmark = pytest.mark.integration

SECRET = "contract-jwt-secret-0123456789abcdef012345"
SETTINGS: dict[str, Any] = {
    "jwt_secret": SECRET,
    "api_key_cache_ttl_s": 0,
    "webhook_master_key": "contract-webhook-master-key-0123456789",
    "webhook_allow_insecure": True,
}
# Every consumer the worker runs (apps/worker): a new one must be added here.
CONSUMER_NAMES = ("feature-updater", "shadow-scorer", "investigator", "webhook-sender")
Handler = Any  # (event, envelope, uow) -> Awaitable[None]


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:  # lr-v1 decides
        tree = REPO_ROOT / "models" / "lgbm-v3.json"
        asyncio.run(register_model(database, tree, activate=False, shadow=True))
        yield database


@pytest.fixture(scope="module")
def redis_url() -> Iterator[str]:
    with redis_server() as url:
        yield url


def _bearer(tenant: UUID, sub: str) -> dict[str, str]:
    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": sub,
        "exp": int(time.time()) + 600,
        "app_metadata": {"role": "analyst", "tenant_id": str(tenant)},
    }
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


async def _outbox(db: Database, txn: str) -> dict[str, Envelope]:
    rows = await owner_query(
        db,
        "SELECT event_id, event_type, schema_version, aggregate_id, payload "
        "FROM outbox_events WHERE aggregate_id = :t",
        t=txn,
    )
    return {r[1]: Envelope(*r) for r in rows}


def _swap(event_type: str, version: int, ids: dict[str, str]) -> Envelope:
    payload = load_example(event_type, version)
    payload.update({k: v for k, v in ids.items() if k in payload})
    return Envelope(uuid4(), event_type, version, payload["transaction_id"], payload, "contract")


async def _consume_with_all(db: Database, redis_url: str, envelope: Envelope) -> dict[str, bool]:
    """Each consumer handles the event once, through its own inbox, as the worker role."""
    engine = create_async_engine(db.app_url)
    redis = create_redis(redis_url, 1.0)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        handlers: list[Handler] = [
            FeatureUpdater(RedisVelocityStore(redis)),
            ShadowScorer(CachedShadowModel(factory)),
            CaseOpener(),
            WebhookFanout(),
        ]
        assert tuple(h.name for h in handlers) == CONSUMER_NAMES
        return {h.name: await process_once(factory, h.name, envelope, h) for h in handlers}
    finally:
        await redis.aclose()
        await engine.dispose()


async def _counts(db: Database, txn: str, decision: str, event_id: UUID) -> dict[str, int]:
    row = (
        await owner_query(
            db,
            "SELECT (SELECT count(*) FROM investigation_cases WHERE transaction_id = :t), "
            "(SELECT count(*) FROM shadow_scores WHERE risk_decision_id = :d), "
            "(SELECT count(*) FROM webhook_deliveries WHERE event_id = :e)",
            t=UUID(txn),
            d=UUID(decision),
            e=event_id,
        )
    )[0]
    return {"cases": row[0], "shadow_scores": row[1], "deliveries": row[2]}


def test_every_released_version_has_an_example_consumers_were_run_on() -> None:
    # The scenario below swaps ids into exactly these; a new version must be added there.
    assert released() == [
        ("transaction.decision_overridden", 1),
        ("transaction.evaluated", 1),
    ]


def test_consumers_accept_every_released_version_and_producers_emit_them(
    db: Database, redis_url: str
) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "contract")
        key = {"X-API-Key": merchant.raw_key}
        async with api_client(db, **SETTINGS) as http:
            created = await http.post(
                "/v1/webhook-endpoints",
                json={
                    "url": "http://127.0.0.1:9009/hook",
                    "events": ["transaction.evaluated", "transaction.decision_overridden"],
                },
                headers=key,
            )
            assert created.status_code == 201, created.text
            review = None
            for i in range(6):  # a burst trips the velocity rule: review
                resp = await http.post(
                    "/v1/transactions",
                    json={
                        "merchant_id": "m_1",
                        "merchant_category": "5411",
                        "customer_token": "cus_contract",
                        "amount_minor": 300,
                        "currency": "USD",
                    },
                    headers={**key, "Idempotency-Key": f"c{i}"},
                )
                assert resp.status_code == 201, resp.text
                if resp.json()["decision"] == "review":
                    review = resp.json()
            assert review is not None, "the burst should produce a review decision"
            txn = review["id"]
            decision = str(
                (
                    await owner_query(
                        db, "SELECT id FROM risk_decisions WHERE transaction_id = :t", t=UUID(txn)
                    )
                )[0][0]
            )
            ids = {
                "transaction_id": txn,
                "client_id": str(merchant.client.id),
                "risk_decision_id": decision,
            }

            # transaction.evaluated v1: every consumer does its work.
            evaluated = _swap("transaction.evaluated", 1, ids)
            assert await _consume_with_all(db, redis_url, evaluated) == dict.fromkeys(
                CONSUMER_NAMES, True
            )
            assert await _counts(db, txn, decision, evaluated.event_id) == {
                "cases": 1,
                "shadow_scores": 1,
                "deliveries": 1,
            }
            check = Redis.from_url(redis_url)
            try:
                velocity_key = RedisVelocityStore.key(
                    merchant.client.id, evaluated.payload["customer_token"]
                )
                assert await check.zscore(velocity_key, txn) is not None
            finally:
                await check.aclose()
            # Redelivered (at-least-once): the inbox drops it for every consumer.
            assert await _consume_with_all(db, redis_url, evaluated) == dict.fromkeys(
                CONSUMER_NAMES, False
            )

            # A real analyst override produces transaction.decision_overridden v1.
            case_id = (
                await owner_query(
                    db,
                    "SELECT id FROM investigation_cases WHERE transaction_id = :t",
                    t=UUID(txn),
                )
            )[0][0]
            headers = _bearer(merchant.client.tenant_id, "contract-analyst")
            for body in ({"action": "assign"}, {"action": "approve"}):
                r = await http.post(
                    f"/v1/investigations/{case_id}/actions", json=body, headers=headers
                )
                assert r.status_code == 200, r.text

        # Producer side: what the app wrote is the released shape, field for field.
        produced = await _outbox(db, txn)
        assert set(produced) == {t for t, _ in released()}
        for event_type, env in produced.items():
            event: BaseModel = env.parse()
            assert isinstance(event, SCHEMAS[(event_type, env.schema_version)])
            assert sorted(env.payload) == sorted(load_example(event_type, env.schema_version))

        # transaction.decision_overridden v1: only the webhook sender acts on it; the
        # others record it in their inbox and ignore it on purpose.
        override_decision = str(
            produced["transaction.decision_overridden"].payload["risk_decision_id"]
        )
        overridden = _swap(
            "transaction.decision_overridden",
            1,
            {**ids, "case_id": str(case_id), "risk_decision_id": override_decision},
        )
        assert await _consume_with_all(db, redis_url, overridden) == dict.fromkeys(
            CONSUMER_NAMES, True
        )
        assert await _counts(db, txn, override_decision, overridden.event_id) == {
            "cases": 1,  # no second case
            "shadow_scores": 0,  # overrides keep the original snapshot: nothing to score
            "deliveries": 1,
        }

    asyncio.run(scenario())
