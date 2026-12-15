"""Model metrics over time (M13, ADR-051).

One run: cut the client's payments and labels at ``cutoff`` (``load_dataset``), decide
each matured payment again with the active model and, if there is one, the shadow model
(the released rules and policy around both), and append one snapshot row per model and
week. Runs only add rows, so the history of what was known when stays readable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from ledgerguard.application.datasets import load_dataset
from ledgerguard.application.ports import (
    MetricSnapshot,
    ModelSummary,
    Principal,
    UnitOfWorkFactory,
)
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


class MetricsClientNotFoundError(LookupError):
    """No metric snapshots for this client are visible to the caller (M14)."""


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


def score_rows(
    cut: DatasetCut, rules: RuleSet, model: ScoringModel, policy: Policy
) -> list[ScoredRow]:
    """Each row of the cut decided again by ``model`` with the released rules and policy."""
    rows = []
    for r in cut.rows:
        decision, model_score = decide(rules, model, policy, r.features)
        rows.append(ScoredRow(r.created_at, r.is_fraud, decision, model_score, r.trusted_fraud))
    return rows


def score_weeks(
    cut: DatasetCut, rules: RuleSet, model: ScoringModel, policy: Policy
) -> tuple[list[WeekMetrics], WeekMetrics | None]:
    """Weekly metrics and the same over the whole cut (not stored: a summary)."""
    rows = score_rows(cut, rules, model, policy)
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


# --- read views (M13 admin endpoint, M14 Models page) ---------------------------------------


def week_view(s: MetricSnapshot) -> dict[str, Any]:
    w = s.week
    return {
        "week_start": w.week_start.isoformat(),
        "payments": w.payments,
        "frauds": w.frauds,
        "flagged": w.flagged,
        "declined": w.declined,
        "precision_flag": w.precision_flag,
        "recall_flag": w.recall_flag,
        "precision_decline": w.precision_decline,
        "recall_decline": w.recall_decline,
        "pr_auc": w.pr_auc,
        "degraded": w.degraded,
    }


def runs_view(rows: list[MetricSnapshot]) -> list[dict[str, Any]]:
    """Snapshot rows (``latest_runs`` order) grouped by run, then model, then week."""
    items: list[dict[str, Any]] = []
    for s in rows:
        if not items or items[-1]["run_id"] != str(s.run_id):
            items.append(
                {
                    "run_id": str(s.run_id),
                    "cutoff": s.cutoff.isoformat(),
                    "computed_at": None if s.computed_at is None else s.computed_at.isoformat(),
                    "maturity_days": s.maturity_days,
                    "rules_version": s.rules_version,
                    "thresholds_version": s.thresholds_version,
                    "models": [],
                }
            )
        models: list[dict[str, Any]] = items[-1]["models"]
        if not models or models[-1]["model_version"] != s.model_version:
            models.append({"model_version": s.model_version, "role": s.role, "weeks": []})
        models[-1]["weeks"].append(week_view(s))
    return items


def model_view(m: ModelSummary) -> dict[str, Any]:
    return {
        "model_version": m.model_version,
        "algo": m.algo,
        "role": "active" if m.active else "shadow" if m.shadow else "inactive",
        "trained_at": m.trained_at.isoformat(),
        "activated_at": None if m.activated_at is None else m.activated_at.isoformat(),
        # Held-out numbers from training (the artifact's own metrics), not live performance.
        "training_metrics": m.metrics,
    }


async def models_page(
    uow_factory: UnitOfWorkFactory, principal: Principal, *, client_id: UUID | None, runs: int
) -> dict[str, Any]:
    """Registered models with their training-time metrics, plus the weekly metric runs of
    one API client of the caller's tenant (default: the client with the newest run)."""
    async with uow_factory() as uow:
        models = await uow.models.list_models()
        clients = await uow.metric_snapshots.clients_with_runs(principal.tenant_id)
        visible = {c[0] for c in clients}
        if client_id is not None and client_id not in visible:
            raise MetricsClientNotFoundError(str(client_id))
        chosen = client_id if client_id is not None else (clients[0][0] if clients else None)
        rows = await uow.metric_snapshots.latest_runs(chosen, runs=runs) if chosen else []
    return {
        "models": [model_view(m) for m in models],
        "metrics_clients": [
            {"client_id": str(cid), "name": name, "last_computed_at": at.isoformat()}
            for cid, name, at in clients
        ],
        "client_id": None if chosen is None else str(chosen),
        "runs": runs_view(rows),
    }
