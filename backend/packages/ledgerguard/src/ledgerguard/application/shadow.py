"""Shadow scoring (M12, ADR-048): a challenger scores every decision, after the fact.

The ``shadow-scorer`` consumer reads ``transaction.evaluated`` through the inbox, scores
the decision's stored ``feature_snapshot`` with the shadow model and appends the score to
``shadow_scores``. It never writes a decision, and nothing on the decision path reads
shadow scores: a broken or slow challenger cannot change or delay a payment.

Events processed while there is no shadow model are recorded in the inbox and never
scored later. The worker re-reads the registry every 30 s, so that also covers up to
30 s after a shadow model is registered. The model that scores an event is the one
current when the event is *processed* (a backlog or a DLQ replay can be scored by a newer
shadow). Comparisons therefore use only ``shadow_scores`` rows, per model version.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Protocol

import structlog
from pydantic import BaseModel

from ledgerguard.application.ports import UnitOfWork, UnitOfWorkFactory
from ledgerguard.events.schemas import Envelope, TransactionEvaluatedV1
from ledgerguard.risk.tree_model import ScoringModel

log = structlog.get_logger(__name__)

SHADOW_REFRESH_S = 30.0


class ShadowModelSource(Protocol):
    async def current(self) -> ScoringModel | None: ...


class CachedShadowModel:
    """The registry's shadow model, re-read at most every ``refresh_s`` seconds.

    Switching or removing the shadow model therefore reaches the worker within
    ``refresh_s`` without a restart. A failed refresh keeps the last model.
    """

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        refresh_s: float = SHADOW_REFRESH_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._uow_factory = uow_factory
        self._refresh_s = refresh_s
        self._clock = clock
        self._model: ScoringModel | None = None
        self._loaded_at: float | None = None
        self._lock = asyncio.Lock()

    async def current(self) -> ScoringModel | None:
        if self._loaded_at is not None and self._clock() - self._loaded_at < self._refresh_s:
            return self._model
        async with self._lock:
            if self._loaded_at is None or self._clock() - self._loaded_at >= self._refresh_s:
                try:
                    async with self._uow_factory() as uow:
                        self._model = await uow.models.get_shadow()
                except Exception:
                    if self._loaded_at is None:
                        raise  # nothing to fall back on: let the event be retried
                    log.warning("shadow.refresh_failed", exc_info=True)
                self._loaded_at = self._clock()
        return self._model


class ShadowScorer:
    name = "shadow-scorer"

    def __init__(self, source: ShadowModelSource) -> None:
        self._source = source

    async def __call__(self, event: BaseModel, envelope: Envelope, uow: UnitOfWork) -> None:
        if not isinstance(event, TransactionEvaluatedV1):
            return  # overrides keep the original snapshot: nothing new to score
        model = await self._source.current()
        if model is None:
            return
        snapshot = await uow.risk_decisions.feature_snapshot(event.risk_decision_id)
        if snapshot is None or any(f not in snapshot for f in model.features):
            # A decision made before the model's features existed (e.g. pre-M11).
            log.info(
                "shadow.skipped",
                risk_decision_id=str(event.risk_decision_id),
                model_version=model.version,
            )
            return
        await uow.shadow_scores.add(event.risk_decision_id, model.version, model.score(snapshot))
