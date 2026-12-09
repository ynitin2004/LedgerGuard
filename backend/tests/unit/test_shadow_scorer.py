"""ShadowScorer and CachedShadowModel without a database (M12, ADR-048)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self
from uuid import UUID, uuid4

import pytest

from ledgerguard.application.shadow import CachedShadowModel, ShadowScorer
from ledgerguard.events.schemas import Envelope, TransactionEvaluatedV1
from ledgerguard.risk.features import FEATURE_NAMES
from ledgerguard.risk.tree_model import Tree, TreeEnsembleModel

MODEL = TreeEnsembleModel(
    version="v9",
    algo="lightgbm",
    features=("velocity_5m", "has_device"),
    trees=(Tree(feature=(-1,), threshold=(0.0,), left=(-1,), right=(-1,), value=(0.0,)),),
)


class FakeModels:
    def __init__(self) -> None:
        self.shadow: TreeEnsembleModel | None = MODEL
        self.reads = 0
        self.fail = False

    async def get_shadow(self) -> TreeEnsembleModel | None:
        self.reads += 1
        if self.fail:
            raise ConnectionError("db down")
        return self.shadow


class FakeDecisions:
    def __init__(self, snapshot: dict[str, Any] | None) -> None:
        self.snapshot = snapshot

    async def feature_snapshot(self, risk_decision_id: UUID) -> dict[str, Any] | None:
        return self.snapshot


class FakeScores:
    def __init__(self) -> None:
        self.added: list[tuple[UUID, str, float]] = []

    async def add(self, risk_decision_id: UUID, model_version: str, score: float) -> bool:
        self.added.append((risk_decision_id, model_version, score))
        return True


class FakeUow:
    def __init__(self, models: FakeModels, snapshot: dict[str, Any] | None = None) -> None:
        self.models = models
        self.risk_decisions = FakeDecisions(snapshot)
        self.shadow_scores = FakeScores()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def _event() -> tuple[TransactionEvaluatedV1, Envelope]:
    event = TransactionEvaluatedV1(
        transaction_id=uuid4(),
        client_id=uuid4(),
        customer_token="cus_1",
        merchant_id="m_1",
        merchant_category="5411",
        amount_minor=100,
        currency="USD",
        status="evaluated",
        decision="approve",
        risk_score="0.01000",
        reason_codes=[],
        policy_version="rules@1.1+model@v2+thresholds@1.1",
        risk_decision_id=uuid4(),
        created_at=datetime.now(UTC),
    )
    envelope = Envelope(uuid4(), "transaction.evaluated", 1, str(event.transaction_id), {})
    return event, envelope


class StaticSource:
    def __init__(self, model: TreeEnsembleModel | None) -> None:
        self.model = model

    async def current(self) -> TreeEnsembleModel | None:
        return self.model


def test_scores_the_stored_snapshot() -> None:
    uow = FakeUow(FakeModels(), dict.fromkeys(FEATURE_NAMES, 0.0))
    event, envelope = _event()
    asyncio.run(ShadowScorer(StaticSource(MODEL))(event, envelope, uow))  # type: ignore[arg-type]
    assert uow.shadow_scores.added == [(event.risk_decision_id, "v9", 0.5)]


def test_an_override_event_is_not_scored() -> None:
    uow = FakeUow(FakeModels(), dict.fromkeys(FEATURE_NAMES, 0.0))
    _, envelope = _event()
    other = FakeModels()  # any non-TransactionEvaluatedV1 event
    asyncio.run(ShadowScorer(StaticSource(MODEL))(other, envelope, uow))  # type: ignore[arg-type]
    assert uow.shadow_scores.added == []


@pytest.mark.parametrize(
    ("model", "snapshot"),
    [
        (None, dict.fromkeys(FEATURE_NAMES, 0.0)),  # no shadow model
        (MODEL, None),  # decision not found
        (MODEL, {"velocity_5m": 1.0}),  # pre-M11 snapshot: no device keys
    ],
    ids=["no-model", "no-decision", "missing-features"],
)
def test_skips_without_writing(
    model: TreeEnsembleModel | None, snapshot: dict[str, Any] | None
) -> None:
    uow = FakeUow(FakeModels(), snapshot)
    event, envelope = _event()
    asyncio.run(ShadowScorer(StaticSource(model))(event, envelope, uow))  # type: ignore[arg-type]
    assert uow.shadow_scores.added == []


def test_cache_rereads_after_the_refresh_interval_and_survives_a_failed_refresh() -> None:
    models, clock = FakeModels(), Clock()
    cache = CachedShadowModel(lambda: FakeUow(models), refresh_s=30, clock=clock)  # type: ignore[arg-type]

    async def scenario() -> None:
        assert await cache.current() is MODEL
        clock.now = 29.0
        models.shadow = None
        assert await cache.current() is MODEL  # cached
        assert models.reads == 1
        clock.now = 30.0
        assert await cache.current() is None  # removal reaches the worker
        models.shadow = MODEL
        clock.now = 60.0
        assert await cache.current() is MODEL  # and so does a new shadow
        models.shadow, models.fail = None, True
        clock.now = 90.0
        assert await cache.current() is MODEL  # a failed refresh keeps the cached model
        assert models.reads == 4

    asyncio.run(scenario())


def test_cache_raises_when_the_first_load_fails() -> None:
    models = FakeModels()
    models.fail = True
    cache = CachedShadowModel(lambda: FakeUow(models))  # type: ignore[arg-type]
    with pytest.raises(ConnectionError):
        asyncio.run(cache.current())
