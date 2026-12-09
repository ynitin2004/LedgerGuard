"""Model metrics over time for one client (M13, ADR-051).

    uv run python scripts/model_metrics.py --client-id <uuid>
    uv run python scripts/model_metrics.py --client-id <uuid> --cutoff 2026-11-30T00:00:00Z

Cuts the client's payments and labels at ``--cutoff`` (default now): rows are payments at
least 21 days old, labelled as known at the cut-off (unlabelled: assumed legitimate, and
counted). Decides each again with the active model and the shadow model (released rules
and policy), prints precision and recall at the flag and decline thresholds and PR-AUC per
week, marks weeks that meet the fixed "degraded" rule, and appends the numbers to
``model_metric_snapshots`` (read back by ``GET /v1/admin/model-metrics``). Connects as
the app role, like the API. ``--json`` also writes the run to a file.

``--truth FILE`` (from ``simulate_outcomes.py history --truth``) also prints the same
weeks against each payment's ground truth. That is a check of the label-based numbers
for simulated data only: it is never stored, and a real platform has no such file.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.model_metrics import MetricsRun, run_model_metrics, score_weeks
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_policy, load_rules
from ledgerguard.risk.dataset import MATURITY
from ledgerguard.risk.monitoring import (
    BASELINE_WEEKS,
    DEGRADED_DROP,
    DEGRADED_MIN_FRAUDS,
    WeekMetrics,
)
from ledgerguard.risk.policy import Policy
from ledgerguard.risk.rules import RuleSet
from ledgerguard.risk.tree_model import ScoringModel


def _pct(x: float | None) -> str:
    return "   -  " if x is None else f"{100 * x:5.1f}%"


def report(run: MetricsRun) -> str:
    cut = run.cut
    lines = [
        f"run {run.run_id}: rules {run.rules_version}, thresholds {run.thresholds_version}",
        f"cut-off {cut.cutoff.isoformat()}, rows up to {cut.row_cutoff.isoformat()} "
        f"(maturity {cut.maturity.days} days)",
        f"rows {len(cut.rows)}: fraud {cut.fraud}, legit {cut.legit}, "
        f"assumed legit (no label) {cut.assumed_legit}; too young {cut.excluded_young}",
        f"degraded: flag recall more than {DEGRADED_DROP * 100:.0f} points below the mean of "
        f"the previous {BASELINE_WEEKS} weeks, with at least {DEGRADED_MIN_FRAUDS} frauds",
    ]
    for m in run.models:
        lines.append(f"\nmodel {m.model_version} ({m.role})")
        lines.extend(_week_lines(m.weeks, m.overall))
    return "\n".join(lines) + "\n"


def _week_lines(weeks: list[WeekMetrics], overall: WeekMetrics | None) -> list[str]:
    lines = ["week        payments frauds flagged  P@flag  R@flag  P@decl  R@decl  PR-AUC"]
    for w in [*weeks, *([overall] if overall else [])]:
        lines.append(
            f"{'all weeks ' if w is overall else w.week_start}  "
            f"{w.payments:8d} {w.frauds:6d} {w.flagged:7d}  "
            f"{_pct(w.precision_flag)}  {_pct(w.recall_flag)}  "
            f"{_pct(w.precision_decline)}  {_pct(w.recall_decline)}  "
            f"{'   -  ' if w.pr_auc is None else f'{w.pr_auc:6.3f}'}"
            f"{'  DEGRADED' if w.degraded else ''}"
        )
    return lines


def truth_report(
    run: MetricsRun,
    truth: dict[str, bool],
    rules: RuleSet,
    policy: Policy,
    models: dict[str, ScoringModel],
) -> tuple[str, list[dict[str, Any]]]:
    rows = [replace(r, is_fraud=truth[r.transaction_id or ""]) for r in run.cut.rows]
    cut = replace(run.cut, rows=rows)
    lines = [f"\nagainst ground truth (not stored): {sum(r.is_fraud for r in rows)} frauds"]
    out: list[dict[str, Any]] = []
    for m in run.models:
        weeks, overall = score_weeks(cut, rules, models[m.model_version], policy)
        lines.append(f"\nmodel {m.model_version} ({m.role}), ground truth")
        lines.extend(_week_lines(weeks, overall))
        out.append(_model_json(m.model_version, m.role, weeks, overall))
    return "\n".join(lines) + "\n", out


def as_json(run: MetricsRun) -> dict[str, Any]:
    cut = run.cut
    return {
        "run_id": str(run.run_id),
        "rules_version": run.rules_version,
        "thresholds_version": run.thresholds_version,
        "cutoff": cut.cutoff.isoformat(),
        "maturity_days": cut.maturity.days,
        "rows": len(cut.rows),
        "fraud": cut.fraud,
        "legit": cut.legit,
        "assumed_legit": cut.assumed_legit,
        "excluded_young": cut.excluded_young,
        "models": [_model_json(m.model_version, m.role, m.weeks, m.overall) for m in run.models],
    }


def _week_json(w: WeekMetrics) -> dict[str, Any]:
    return {**asdict(w), "week_start": w.week_start.isoformat()}


def _model_json(
    version: str, role: str, weeks: list[WeekMetrics], overall: WeekMetrics | None
) -> dict[str, Any]:
    return {
        "model_version": version,
        "role": role,
        "weeks": [_week_json(w) for w in weeks],
        "all_weeks": None if overall is None else {**_week_json(overall), "degraded": None},
    }


async def _run(
    client_id: UUID, cutoff: datetime, maturity: timedelta, truth: Path | None
) -> tuple[str, dict[str, Any]]:
    settings = get_settings()
    rules = load_rules(settings.risk_assets_dir, settings.rules_version)
    policy = load_policy(settings.risk_assets_dir, settings.policy_version)
    engine = create_async_engine(settings.database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        run = await run_model_metrics(
            factory, client_id, rules=rules, policy=policy, cutoff=cutoff, maturity=maturity
        )
        text = report(run)
        doc = as_json(run)
        if truth is not None:
            with truth.open(encoding="utf-8") as f:
                known = {r["transaction_id"]: bool(r["is_fraud"]) for r in map(json.loads, f)}
            models: dict[str, ScoringModel] = {}
            async with factory() as uow:
                for m in run.models:
                    model = await uow.models.get_any(m.model_version)
                    if model is not None:
                        models[m.model_version] = model
            extra, doc["ground_truth"] = truth_report(run, known, rules, policy, models)
            text += extra
    finally:
        await engine.dispose()
    return text, doc


def main() -> None:
    parser = argparse.ArgumentParser(description="Model metrics over time (M13).")
    parser.add_argument("--client-id", type=UUID, required=True)
    parser.add_argument("--cutoff", type=datetime.fromisoformat, default=None)
    parser.add_argument("--maturity-days", type=int, default=MATURITY.days)
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--truth", type=Path, default=None, help="ground truth (simulated data)")
    args = parser.parse_args()
    cutoff: datetime = args.cutoff or datetime.now(UTC)
    if cutoff.tzinfo is None:
        raise SystemExit("--cutoff needs a time zone")
    text, doc = asyncio.run(
        _run(args.client_id, cutoff, timedelta(days=args.maturity_days), args.truth)
    )
    sys.stdout.write(text)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
