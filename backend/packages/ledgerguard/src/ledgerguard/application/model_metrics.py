"""Model metrics over time (M13, ADR-051).

One run: cut the client's payments and labels at ``cutoff`` (``load_dataset``), decide
each matured payment again with the active model and, if there is one, the shadow model
(the released rules and policy around both), and append one snapshot row per model and
week. Runs only add rows, so the history of what was known when stays readable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from ledgerguard.application.datasets import load_dataset
from ledgerguard.application.ports import MetricSnapshot, UnitOfWorkFactory
from ledgerguard.risk.dataset import MATURITY, DatasetCut
from ledgerguard.risk.monitoring import (
    ScoredRow,
    WeekMetrics,
    decide,
    period_metrics,
    weekly_metrics,
)
from ledgerguard.risk.policy import Policy
from ledgerguard.risk.rules import RuleSet
from ledgerguard.risk.tree_model import ScoringModel


class NoActiveModelError(RuntimeError):
    """There is no active model to measure."""


@dataclass(frozen=True, slots=True)
class ModelWeeks:
    model_version: str
    role: str
    weeks: list[WeekMetrics]
    overall: WeekMetrics | None  # every row of the cut together; None if it has no rows


@dataclass(frozen=True, slots=True)
class MetricsRun:
    run_id: UUID
    cut: DatasetCut
    models: list[ModelWeeks]
    rules_version: str
    thresholds_version: str


def score_weeks(
    cut: DatasetCut, rules: RuleSet, model: ScoringModel, policy: Policy
) -> tuple[list[WeekMetrics], WeekMetrics | None]:
    """Weekly metrics and the same over the whole cut (not stored: a summary)."""
    rows = []
    for r in cut.rows:
        decision, model_score = decide(rules, model, policy, r.features)
        rows.append(ScoredRow(r.created_at, r.is_fraud, decision, model_score))
    weeks = weekly_metrics(rows)
    return weeks, (period_metrics(weeks[0].week_start, rows) if weeks else None)


async def run_model_metrics(
    uow_factory: UnitOfWorkFactory,
    client_id: UUID,
    *,
    rules: RuleSet,
    policy: Policy,
    cutoff: datetime,
    since: datetime | None = None,
    maturity: timedelta = MATURITY,
) -> MetricsRun:
    async with uow_factory() as uow:
        active_version = await uow.models.active_version()
        shadow_version = await uow.models.shadow_version()
        roles: list[tuple[str, str]] = []
        models: dict[str, ScoringModel] = {}
        for version, role in ((active_version, "active"), (shadow_version, "shadow")):
            if version is None:
                continue
            model = await uow.models.get_any(version)
            if model is not None:
                roles.append((version, role))
                models[version] = model
    if active_version is None or active_version not in models:
        raise NoActiveModelError("no active model in model_registry")
    cut = await load_dataset(uow_factory, client_id, cutoff=cutoff, since=since, maturity=maturity)
    run_id = uuid4()
    results = [
        ModelWeeks(version, role, *score_weeks(cut, rules, models[version], policy))
        for version, role in roles
    ]
    async with uow_factory() as uow:
        await uow.metric_snapshots.add_many(
            [
                MetricSnapshot(
                    run_id=run_id,
                    client_id=client_id,
                    model_version=m.model_version,
                    role=m.role,
                    rules_version=rules.version,
                    thresholds_version=policy.version,
                    cutoff=cutoff,
                    maturity_days=maturity.days,
                    week=w,
                )
                for m in results
                for w in m.weeks
            ]
        )
        await uow.commit()
    return MetricsRun(run_id, cut, results, rules.version, policy.version)


async def metrics_history(
    uow_factory: UnitOfWorkFactory, client_id: UUID, *, runs: int
) -> list[MetricSnapshot]:
    async with uow_factory() as uow:
        return await uow.metric_snapshots.latest_runs(client_id, runs=runs)
