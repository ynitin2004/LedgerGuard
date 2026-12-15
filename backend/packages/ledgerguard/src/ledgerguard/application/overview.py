"""Read-only views for the dashboard (M9): the overview numbers and the active risk config.

Both are advisory displays. Nothing here changes a decision.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from ledgerguard.application.ports import Principal, RiskEngineSource, UnitOfWorkFactory
from ledgerguard.risk.model import LogisticModel
from ledgerguard.risk.tree_model import TreeEnsembleModel

DECISIONS = ("approve", "review", "decline")


class GetOverview:
    def __init__(self, uow_factory: UnitOfWorkFactory, llm_budget_usd: float) -> None:
        self._uow_factory = uow_factory
        self._llm_budget_usd = llm_budget_usd

    async def __call__(
        self, principal: Principal, hours: int, now: datetime | None = None
    ) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        since = now - timedelta(hours=hours)
        async with self._uow_factory() as uow:
            stats = await uow.overview.stats(principal.tenant_id, since)
            # M14: the window before, same length, for the change on the stat tiles. Case
            # counts are a current state, not windowed, so they have no previous figure.
            before = since - timedelta(hours=hours)
            previous = await uow.overview.decision_counts(principal.tenant_id, before, since)
            spend = await uow.llm_usage.total_spend() if principal.role == "admin" else None
        series: dict[str, dict[str, Any]] = {}
        for hour, decision, n in stats.hourly:
            key = hour.isoformat()
            series.setdefault(key, {"hour": key} | dict.fromkeys(DECISIONS, 0))[decision] = n
        view: dict[str, Any] = {
            "window_hours": hours,
            "since": since.isoformat(),
            "scope": "all_tenants" if principal.tenant_id is None else "tenant",
            "decisions": {d: stats.decisions.get(d, 0) for d in DECISIONS},
            "hourly": list(series.values()),
            "top_reasons": [{"code": k, "count": n} for k, n in stats.top_reasons],
            "cases_by_status": stats.cases_by_status,
            "analyst_actions": stats.actions,
            "previous": {
                "since": before.isoformat(),
                "until": since.isoformat(),
                "decisions": {d: previous.get(d, 0) for d in DECISIONS},
            },
        }
        if spend is not None:
            view["llm"] = {"spend_usd": str(spend), "budget_usd": str(self._llm_budget_usd)}
        return view


class GetRiskConfig:
    """The rules, thresholds and model the engine is serving right now."""

    def __init__(self, engines: RiskEngineSource) -> None:
        self._engines = engines

    async def __call__(self) -> dict[str, Any]:
        engine = await self._engines.current()
        model = engine.model
        return {
            "policy_version": engine.policy_version,
            "rules": engine.rules.model_dump(mode="json"),
            "thresholds": engine.policy.model_dump(mode="json"),
            "model": {
                "version": model.version,
                "algo": model.algo,
                # A tree ensemble (ADR-054) has no coefficients: null and {} for it.
                "intercept": getattr(model, "intercept", None),
                "coefficients": (
                    dict(zip(model.features, model.coefficients, strict=True))
                    if isinstance(model, LogisticModel)
                    else {}
                ),
                "trees": len(model.trees) if isinstance(model, TreeEnsembleModel) else None,
                "metrics": model.metrics,
                "training": model.training,
            },
        }
