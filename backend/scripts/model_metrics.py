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

M16 (ADR-054 section 3) adds, per model, printed and written to ``--json`` but not stored:
every rate over all weeks with its 95 % Wilson interval; recall on trusted positives (a
customer confirmed the fraud); "degraded v2" (latest 4 weeks against the 8 before, firing
when the intervals do not overlap); and score drift per week (PSI against the first 4
weeks, and the flag rate), which uses no label and therefore also covers payments too
young for the label-based metrics.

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

from ledgerguard.application.datasets import load_dataset
from ledgerguard.application.model_metrics import (
    MetricsRun,
    run_model_metrics,
    score_rows,
    score_weeks,
)
from ledgerguard.config import get_settings
from ledgerguard.domain.transactions import Decision
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_policy, load_rules
from ledgerguard.risk.dataset import MATURITY, DatasetCut
from ledgerguard.risk.monitoring import (
    BASELINE_WEEKS,
    DEGRADED_DROP,
    DEGRADED_MIN_FRAUDS,
    PSI_ALARM,
    RECENT_WEEKS,
    REFERENCE_WEEKS,
    DriftWeek,
    Rate,
    ScoredRow,
    WeekMetrics,
    WindowCheck,
    decline_precision,
    degraded_v2,
    trusted_recall,
    weekly_drift,
    wilson,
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


def _rate(r: Rate | None) -> str:
    if r is None:
        return "      -      (0 cases)"
    return f"{100 * r.value:5.1f}% [{100 * r.low:5.1f}, {100 * r.high:5.1f}] ({r.n} cases)"


def _rate_json(r: Rate | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return {"successes": r.successes, "n": r.n, "value": r.value, "low": r.low, "high": r.high}


def v2_section(
    rows: list[ScoredRow], drift_rows: list[ScoredRow] | None
) -> tuple[list[str], dict[str, Any]]:
    """Intervals, trusted-positive recall, degraded v2 and (given rows) score drift."""
    frauds = [r for r in rows if r.is_fraud]
    flag_recall = wilson(sum(r.decision is not Decision.APPROVE for r in frauds), len(frauds))
    trusted, precision = trusted_recall(rows), decline_precision(rows)
    checks = degraded_v2(rows)
    lines = [
        "  all weeks, 95 % Wilson intervals:",
        f"    recall at flag, all fraud labels      {_rate(flag_recall)}",
        f"    recall at flag, trusted positives     {_rate(trusted)}",
        f"    precision at decline                  {_rate(precision)}",
        f"  degraded v2: latest {RECENT_WEEKS} weeks against the {REFERENCE_WEEKS} before; "
        "fires when the intervals do not overlap",
    ]
    if not checks:
        lines.append(f"    fewer than {RECENT_WEEKS + REFERENCE_WEEKS} weeks of data: no check")
    for c in checks:
        drop = c.recall_detectable_drop
        lines.append(
            f"    to {c.week_start}  trusted recall {_rate(c.recall_recent)} "
            f"vs {_rate(c.recall_reference)}"
            f"{'  DEGRADED' if c.recall_degraded else ''}; smallest drop this volume could "
            f"show: {'none' if drop is None else f'{100 * drop:.1f} points'}"
        )
        lines.append(
            f"    {'':13}  P@decline      {_rate(c.precision_recent)} "
            f"vs {_rate(c.precision_reference)}{'  DEGRADED' if c.precision_degraded else ''}"
        )
    doc: dict[str, Any] = {
        "recall_flag_all_labels": _rate_json(flag_recall),
        "recall_flag_trusted": _rate_json(trusted),
        "precision_decline": _rate_json(precision),
        "degraded_v2": [_check_json(c) for c in checks],
    }
    if drift_rows is not None:
        drift = weekly_drift(drift_rows)
        lines.append(
            f"  score drift, no labels (PSI against the first {BASELINE_WEEKS} weeks, "
            f"alarm above {PSI_ALARM}; includes payments too young for labels):"
        )
        lines.extend(_drift_line(d) for d in drift)
        doc["drift"] = [{**asdict(d), "week_start": d.week_start.isoformat()} for d in drift]
    return lines, doc


def _drift_line(d: DriftWeek) -> str:
    value = "reference" if d.psi is None else f"PSI {d.psi:6.3f}"
    return (
        f"    {d.week_start}  {d.payments:8d} payments  flag rate {100 * d.flag_rate:5.2f}%  "
        f"{value}{'  ALARM' if d.alarm else ''}"
    )


def _check_json(c: WindowCheck) -> dict[str, Any]:
    return {
        "week_start": c.week_start.isoformat(),
        "recall_recent": _rate_json(c.recall_recent),
        "recall_reference": _rate_json(c.recall_reference),
        "recall_degraded": c.recall_degraded,
        "recall_detectable_drop": c.recall_detectable_drop,
        "precision_recent": _rate_json(c.precision_recent),
        "precision_reference": _rate_json(c.precision_reference),
        "precision_degraded": c.precision_degraded,
    }


def v2_report(
    run: MetricsRun,
    all_rows: DatasetCut,
    rules: RuleSet,
    policy: Policy,
    models: dict[str, ScoringModel],
) -> tuple[str, list[dict[str, Any]]]:
    lines = ["\nM16 (ADR-054): intervals, trusted positives, degraded v2, score drift"]
    out: list[dict[str, Any]] = []
    for m in run.models:
        model = models[m.model_version]
        section, doc = v2_section(
            score_rows(run.cut, rules, model, policy), score_rows(all_rows, rules, model, policy)
        )
        lines.append(f"\nmodel {m.model_version} ({m.role})")
        lines.extend(section)
        out.append({"model_version": m.model_version, "role": m.role, **doc})
    return "\n".join(lines) + "\n", out


def truth_report(
    run: MetricsRun,
    truth: dict[str, bool],
    rules: RuleSet,
    policy: Policy,
    models: dict[str, ScoringModel],
) -> tuple[str, list[dict[str, Any]]]:
    rows = [
        replace(
            r,
            is_fraud=truth[r.transaction_id or ""],
            trusted_fraud=truth[r.transaction_id or ""],
        )
        for r in run.cut.rows
    ]
    cut = replace(run.cut, rows=rows)
    lines = [f"\nagainst ground truth (not stored): {sum(r.is_fraud for r in rows)} frauds"]
    out: list[dict[str, Any]] = []
    for m in run.models:
        weeks, overall = score_weeks(cut, rules, models[m.model_version], policy)
        lines.append(f"\nmodel {m.model_version} ({m.role}), ground truth")
        lines.extend(_week_lines(weeks, overall))
        # Against the truth every fraud is a trusted positive: what degraded v2 would
        # say with perfect labels, to judge what it says with the platform's.
        section, doc = v2_section(score_rows(cut, rules, models[m.model_version], policy), None)
        lines.extend(section)
        out.append({**_model_json(m.model_version, m.role, weeks, overall), "v2": doc})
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
        models: dict[str, ScoringModel] = {}
        async with factory() as uow:
            for m in run.models:
                model = await uow.models.get_any(m.model_version)
                if model is not None:
                    models[m.model_version] = model
        # Drift needs no label, so it also reads the payments too young for the cut above.
        everything = await load_dataset(factory, client_id, cutoff=cutoff, maturity=timedelta(0))
        extra, doc["v2"] = v2_report(run, everything, rules, policy, models)
        text += extra
        if truth is not None:
            with truth.open(encoding="utf-8") as f:
                known = {r["transaction_id"]: bool(r["is_fraud"]) for r in map(json.loads, f)}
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
