"""M15 failure drills for the parts added in M11-M13 (FAILURE_MATRIX F15-F17).

F15: the shadow model is switched or removed while events are flowing; F16: the model
watcher's registry query fails with a real connection error; F17: ``POST /v1/outcomes``
when the database drops the connection, and 20 concurrent reports of one outcome.
F14 (shadow-scorer SIGKILLed under load) is in the chaos drill, ``scripts/chaos.py``;
F18 (a metrics run dies before commit) is in ``test_model_metrics.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.events import process_once
from ledgerguard.application.ports import UnitOfWork
from ledgerguard.application.shadow import CachedShadowModel, ShadowScorer
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_engine_provider import RiskEngineProvider
from tests.integration.test_failures import (
    FAST,
    assert_db_unavailable,
    kill_app_connections,
    table_locked,
)
from tests.pg import (
    REPO_ROOT,
    Database,
    api_client,
    migrated_database,
    new_client,
    owner_query,
    register_model,
)

pytestmark = pytest.mark.integration

DECISIONS = (
    "SELECT d.id, d.decision, d.score, d.model_score, d.policy_version FROM risk_decisions d "
    "JOIN transactions t ON t.id = d.transaction_id WHERE t.client_id = :c ORDER BY d.id"
)


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:  # lr-v1 active
        models = REPO_ROOT / "models"
        asyncio.run(register_model(database, models / "lgbm-v3.json", activate=False, shadow=True))
        asyncio.run(register_model(database, models / "lr-v2.json", activate=False))
        yield database


def payment(customer: str, amount: int = 1500) -> dict[str, Any]:
    return {
        "merchant_id": "m_1",
        "merchant_category": "5411",
        "customer_token": customer,
        "amount_minor": amount,
        "currency": "USD",
    }


async def _owner_uow(db: Database, work: Any) -> None:
    engine = create_async_engine(db.owner_url)
    try:
        async with SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))() as uow:
            await work(uow)
            await uow.commit()
    finally:
        await engine.dispose()


def test_f15_switching_or_removing_the_shadow_model_mid_stream(db: Database) -> None:
    """Each event is scored by the shadow model of the moment it is handled, the score row
    says which, a removed shadow model scores nothing (the inbox still records the event),
    a redelivery is not re-scored, and no decision changes."""

    async def scenario() -> None:
        issued = await new_client(db, "f15")
        async with api_client(db) as http:
            for i in range(6):
                r = await http.post(
                    "/v1/transactions",
                    json=payment(f"cus_f15_{i % 2}", 1_500 + i),
                    headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"f15-{i}"},
                )
                assert r.status_code == 201, r.text
        client = str(issued.client.id)
        before = await owner_query(db, DECISIONS, c=client)
        rows = await owner_query(
            db,
            "SELECT event_id, event_type, schema_version, aggregate_id, payload FROM "
            "outbox_events WHERE event_type = 'transaction.evaluated' "
            "AND payload->>'client_id' = :c ORDER BY created_at",
            c=client,
        )
        envelopes = [Envelope(*r) for r in rows]
        assert len(envelopes) == 6

        engine = create_async_engine(db.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            scorer = ShadowScorer(CachedShadowModel(factory, refresh_s=0))  # re-read each time

            async def consume(batch: list[Envelope]) -> list[bool]:
                return [await process_once(factory, scorer.name, e, scorer) for e in batch]

            assert await consume(envelopes[:2]) == [True, True]

            async def to_v2(uow: UnitOfWork) -> None:
                await uow.models.set_shadow("v2")

            async def to_none(uow: UnitOfWork) -> None:
                await uow.models.set_shadow(None)

            await _owner_uow(db, to_v2)
            assert await consume(envelopes[2:4]) == [True, True]
            await _owner_uow(db, to_none)
            assert await consume(envelopes[4:]) == [True, True]
            assert await consume(envelopes[:1]) == [False]  # redelivered: not re-scored
        finally:
            await engine.dispose()

        scored = await owner_query(
            db,
            "SELECT s.risk_decision_id, s.model_version FROM shadow_scores s "
            "JOIN risk_decisions d ON d.id = s.risk_decision_id "
            "JOIN transactions t ON t.id = d.transaction_id WHERE t.client_id = :c",
            c=client,
        )
        by_decision = {str(d): v for d, v in scored}
        expected = {
            str(e.payload["risk_decision_id"]): v
            for e, v in zip(envelopes, ["v3", "v3", "v2", "v2"], strict=False)
        }
        assert by_decision == expected
        assert await owner_query(db, DECISIONS, c=client) == before
        inbox = await owner_query(
            db,
            "SELECT count(*) FROM consumer_inbox WHERE consumer_name = 'shadow-scorer' "
            "AND event_id = ANY(:e)",
            e=[e.event_id for e in envelopes],
        )
        assert inbox == [(6,)]

        async def restore(uow: UnitOfWork) -> None:
            await uow.models.set_shadow("v3")

        await _owner_uow(db, restore)

    asyncio.run(scenario())


class _Switchable:
    """A unit-of-work factory whose database can be made unreachable (connection refused)."""

    def __init__(self, up: SqlAlchemyUnitOfWorkFactory, down: SqlAlchemyUnitOfWorkFactory) -> None:
        self._up, self._down = up, down
        self.reachable = True

    def __call__(self) -> UnitOfWork:
        return (self._up if self.reachable else self._down)()


def test_f16_the_watcher_keeps_the_loaded_model_while_the_registry_is_unreachable(
    db: Database,
) -> None:
    async def scenario() -> None:
        engine = create_async_engine(db.app_url)
        nowhere = create_async_engine(
            "postgresql+asyncpg://ledgerguard_app:x@127.0.0.1:1/none",
            connect_args={"timeout": 1},
        )
        try:
            factory = _Switchable(
                SqlAlchemyUnitOfWorkFactory(create_session_factory(engine)),
                SqlAlchemyUnitOfWorkFactory(create_session_factory(nowhere)),
            )
            provider = RiskEngineProvider(factory, REPO_ROOT, "1.1", "1.1")
            assert (await provider.current()).model.version == "v1"

            factory.reachable = False
            stop = asyncio.Event()
            watcher = asyncio.create_task(provider.watch(0.1, stop))
            await asyncio.sleep(1.0)  # several failed refreshes (real connection errors)
            assert not watcher.done()
            assert (await provider.current()).model.version == "v1"  # still serving

            async def activate_v2(uow: UnitOfWork) -> None:
                await uow.models.activate("v2")

            await _owner_uow(db, activate_v2)
            factory.reachable = True
            for _ in range(50):  # the next successful tick swaps the model
                if (await provider.current()).model.version == "v2":
                    break
                await asyncio.sleep(0.1)
            assert (await provider.current()).model.version == "v2"
            stop.set()
            await asyncio.wait_for(watcher, timeout=2)
        finally:
            await engine.dispose()
            await nowhere.dispose()

        async def back_to_v1(uow: UnitOfWork) -> None:
            await uow.models.activate("v1")

        await _owner_uow(db, back_to_v1)

    asyncio.run(scenario())


def test_f17_an_outcome_survives_a_dropped_connection_and_concurrent_reports(
    db: Database,
) -> None:
    async def scenario() -> None:
        issued = await new_client(db, "f17")
        key = {"X-API-Key": issued.raw_key}
        async with api_client(db, **(FAST | {"db_command_timeout_s": 5.0})) as http:
            r = await http.post(
                "/v1/transactions", json=payment("cus_f17"), headers={**key, "Idempotency-Key": "p"}
            )
            txn = r.json()
            body = {
                "transaction_id": txn["id"],
                "kind": "chargeback",
                "reference": "cb_f17",
                "occurred_at": txn["created_at"],
            }
            async with table_locked(db, "labels"):
                inflight = asyncio.create_task(
                    http.post("/v1/outcomes", json=body, headers={**key, "Idempotency-Key": "o-1"})
                )
                await asyncio.sleep(0.5)
                assert await kill_app_connections(db) >= 1
                assert_db_unavailable(await inflight)
            assert await owner_query(
                db, "SELECT count(*) FROM labels WHERE transaction_id = :t", t=txn["id"]
            ) == [(0,)]
            retry = await http.post(
                "/v1/outcomes", json=body, headers={**key, "Idempotency-Key": "o-1"}
            )
            assert retry.status_code == 201, retry.text

            # 20 concurrent reports of another outcome, each with its own key: one label.
            other = await http.post(
                "/v1/transactions",
                json=payment("cus_f17b"),
                headers={**key, "Idempotency-Key": "q"},
            )
            body2 = body | {"transaction_id": other.json()["id"], "reference": "cb_f17b"}
            results = await asyncio.gather(
                *(
                    http.post(
                        "/v1/outcomes", json=body2, headers={**key, "Idempotency-Key": f"c{i}"}
                    )
                    for i in range(20)
                )
            )
        codes = sorted(r.status_code for r in results)
        assert codes == [201] + [409] * 19, [r.text for r in results if r.status_code != 409][:3]
        assert {r.json()["type"] for r in results if r.status_code == 409} == {
            "urn:ledgerguard:problem:outcome-reference-exists"
        }
        labels = await owner_query(
            db,
            "SELECT external_id, count(*) FROM labels WHERE client_id = :c GROUP BY external_id",
            c=issued.client.id,
        )
        assert sorted(labels) == [("cb_f17", 1), ("cb_f17b", 1)]

    asyncio.run(scenario())
