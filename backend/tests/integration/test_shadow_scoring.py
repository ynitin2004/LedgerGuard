"""M12 shadow scoring on real Postgres (ADR-048): the challenger scores every decision
from its stored snapshot, through the inbox, and changes no decision."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.events import process_once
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


async def _pay(db: Database, prefix: str) -> None:
    issued = await new_client(db, prefix)
    async with api_client(db) as http:
        for i, amount in enumerate((1_200, 45_000, 990_000, 3_300)):
            extra = {"device_id": "dev_shared"} if i % 2 else {}
            resp = await http.post(
                "/v1/transactions",
                json=payment(f"cus_{prefix}_{i % 3}", amount, **extra),
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"{prefix}{i}"},
            )
            assert resp.status_code == 201, resp.text


async def _evaluated(db: Database) -> list[Envelope]:
    rows = await owner_query(
        db,
        "SELECT event_id, event_type, schema_version, aggregate_id, payload "
        "FROM outbox_events WHERE event_type = 'transaction.evaluated' ORDER BY created_at",
    )
    return [Envelope(*r) for r in rows]


async def _consume(db: Database, envelopes: list[Envelope]) -> list[bool]:
    engine = create_async_engine(db.app_url)  # the worker's role: proves the INSERT grant
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        scorer = ShadowScorer(CachedShadowModel(factory))
        return [await process_once(factory, scorer.name, env, scorer) for env in envelopes]
    finally:
        await engine.dispose()


def test_every_decision_gets_the_shadow_score_and_no_decision_changes(db: Database) -> None:
    async def scenario() -> None:
        await _pay(db, "a")
        envelopes = await _evaluated(db)
        before = await owner_query(db, DECISIONS)
        assert await _consume(db, envelopes) == [True] * len(envelopes)
        assert await _consume(db, envelopes) == [False] * len(envelopes)  # inbox dedupe
        assert await owner_query(db, DECISIONS) == before  # nothing on a decision moved

        tree = load_any_model_file(TREE)
        scores = await owner_query(
            db,
            "SELECT s.model_version, s.score, d.feature_snapshot, d.model_score "
            "FROM shadow_scores s JOIN risk_decisions d ON d.id = s.risk_decision_id",
        )
        assert len(scores) == len(envelopes) == 4
        for version, score, snapshot, active_score in scores:
            assert version == "v3"
            assert score == Decimal(str(tree.score(snapshot)))
            assert 0 <= score <= 1
            assert active_score is not None  # the active model's own score is untouched

    asyncio.run(scenario())


def test_without_a_shadow_model_events_are_consumed_and_nothing_is_scored(
    db: Database,
) -> None:
    async def scenario() -> None:
        await owner_query(db, "UPDATE model_registry SET shadow = false")
        try:
            seen = {e.event_id for e in await _evaluated(db)}
            scored = await owner_query(db, "SELECT count(*) FROM shadow_scores")
            await _pay(db, "b")
            fresh = [e for e in await _evaluated(db) if e.event_id not in seen]
            assert len(fresh) == 4
            assert await _consume(db, fresh) == [True] * 4
            assert await owner_query(db, "SELECT count(*) FROM shadow_scores") == scored
        finally:
            await owner_query(db, "UPDATE model_registry SET shadow = true WHERE algo='lightgbm'")

    asyncio.run(scenario())
