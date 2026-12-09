"""M12 shadow scoring on real Postgres (ADR-048): the challenger scores every decision
from its stored snapshot, through the inbox, and changes no decision."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.events import process_batch, process_once
from ledgerguard.application.shadow import CachedShadowModel, ShadowScorer
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_any_model_file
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

TREE = REPO_ROOT / "models" / "lgbm-v3.json"
DECISIONS = (
    "SELECT id, transaction_id, decision, score, model_score, reason_codes, policy_version, "
    "feature_snapshot FROM risk_decisions ORDER BY id"
)


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:  # lr-v1 decides
        asyncio.run(register_model(database, TREE, activate=False, shadow=True))
        yield database


def payment(customer: str, amount: int, **extra: Any) -> dict[str, Any]:
    return {
        "merchant_id": "m_1",
        "merchant_category": "5411",
        "customer_token": customer,
        "amount_minor": amount,
        "currency": "USD",
        **extra,
    }


async def _pay(db: Database, prefix: str) -> str:
    """Four payments for a new client; returns its id. Same inputs for every prefix."""
    issued = await new_client(db, prefix)
    async with api_client(db) as http:
        for i, amount in enumerate((1_200, 45_000, 990_000, 3_300)):
            extra = {"device_id": "dev_shared"} if i % 2 else {}
            resp = await http.post(
                "/v1/transactions",
                json=payment(f"cus_{i % 3}", amount, **extra),
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"k{i}"},
            )
            assert resp.status_code == 201, resp.text
    return str(issued.client.id)


async def _evaluated(db: Database, client_id: str) -> list[Envelope]:
    rows = await owner_query(
        db,
        "SELECT event_id, event_type, schema_version, aggregate_id, payload "
        "FROM outbox_events WHERE event_type = 'transaction.evaluated' "
        "AND payload->>'client_id' = :c ORDER BY created_at",
        c=client_id,
    )
    return [Envelope(*r) for r in rows]


async def _decisions(db: Database, client_id: str) -> list[tuple[Any, ...]]:
    return await owner_query(
        db,
        "SELECT d.decision, d.score, d.model_score, d.reason_codes, d.policy_version, "
        "d.feature_snapshot FROM risk_decisions d JOIN transactions t ON t.id = d.transaction_id "
        "WHERE t.client_id = :c ORDER BY t.created_at",
        c=client_id,
    )


def _factory(engine: Any) -> SqlAlchemyUnitOfWorkFactory:
    return SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))


async def _consume(db: Database, envelopes: list[Envelope], *, batch: bool = False) -> Any:
    engine = create_async_engine(db.app_url)  # the worker's role: proves the INSERT grant
    try:
        factory = _factory(engine)
        scorer = ShadowScorer(CachedShadowModel(factory))
        if batch:
            return await process_batch(factory, scorer.name, envelopes, scorer)
        return [await process_once(factory, scorer.name, env, scorer) for env in envelopes]
    finally:
        await engine.dispose()


def test_every_decision_gets_the_tree_score_of_its_snapshot(db: Database) -> None:
    async def scenario() -> None:
        client_id = await _pay(db, "a")
        envelopes = await _evaluated(db, client_id)
        assert len(envelopes) == 4
        result = await _consume(db, envelopes, batch=True)  # the worker's normal path
        assert (result.processed, result.duplicates) == (4, 0)
        assert await _consume(db, envelopes) == [False] * 4  # inbox dedupe

        tree = load_any_model_file(TREE)
        scores = await owner_query(
            db,
            "SELECT s.model_version, s.score, d.feature_snapshot FROM shadow_scores s "
            "JOIN risk_decisions d ON d.id = s.risk_decision_id "
            "JOIN transactions t ON t.id = d.transaction_id WHERE t.client_id = :c",
            c=client_id,
        )
        assert len(scores) == 4
        for version, score, snapshot in scores:
            assert version == "v3"
            assert score == Decimal(str(tree.score(snapshot)))

    asyncio.run(scenario())


def test_decisions_are_the_same_with_and_without_a_shadow_model(db: Database) -> None:
    # The real "never decides" check: identical payments decided with the shadow model
    # registered and scored, then without it, get identical decisions, scores and
    # snapshots. (The app role cannot UPDATE risk_decisions at all, so comparing rows
    # before and after scoring would prove nothing.)
    async def scenario() -> None:
        with_shadow = await _pay(db, "with")
        await _consume(db, await _evaluated(db, with_shadow), batch=True)
        await owner_query(db, "UPDATE model_registry SET shadow = false")
        try:
            without = await _pay(db, "without")
            fresh = await _evaluated(db, without)
            result = await _consume(db, fresh, batch=True)
            assert result.processed == 4  # consumed through the inbox...
            unscored = await owner_query(
                db,
                "SELECT count(*) FROM shadow_scores s JOIN risk_decisions d "
                "ON d.id = s.risk_decision_id JOIN transactions t ON t.id = d.transaction_id "
                "WHERE t.client_id = :c",
                c=without,
            )
            assert unscored == [(0,)]  # ...and nothing scored without a shadow model
        finally:
            await owner_query(db, "UPDATE model_registry SET shadow = true WHERE algo='lightgbm'")
        assert await _decisions(db, with_shadow) == await _decisions(db, without)

    asyncio.run(scenario())
