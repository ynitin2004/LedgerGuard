"""Model metrics over time and the "degraded" rule (M13, ADR-051). Pure: no I/O.

Each matured payment is decided again by a model with the released rules and policy, as
the hot path would (``decide``). Per week of payments, the metrics compare those
decisions with the labels known at the cut-off: precision and recall at the decline
threshold, at the flag threshold (review or decline), and PR-AUC of the model score.

"Degraded" was fixed before any metric was measured: recall at the flag threshold for a
week more than 10 points below the mean of the previous 4 weeks, with at least 30 frauds
labelled in that week.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from ledgerguard.domain.transactions import Decision
from ledgerguard.risk.policy import Policy
from ledgerguard.risk.rules import RuleSet
from ledgerguard.risk.tree_model import ScoringModel

DEGRADED_DROP = 0.10  # recall points below the baseline
DEGRADED_MIN_FRAUDS = 30  # labelled frauds the week needs before the rule applies
BASELINE_WEEKS = 4


def decide(
    rules: RuleSet, model: ScoringModel, policy: Policy, features: Mapping[str, float]
) -> tuple[Decision, float]:
    """The decision and model score, as ``RiskEngine.evaluate`` computes them, for any model
    (the engine itself only takes the active logistic model)."""
    hits = tuple(rules.evaluate(features))
    model_score = model.score(features)
    return policy.decide(policy.combined_score(model_score, hits), hits), model_score


@dataclass(frozen=True, slots=True)
class ScoredRow:
    created_at: datetime
    is_fraud: bool
    decision: Decision
    model_score: float


@dataclass(frozen=True, slots=True)
class WeekMetrics:
    week_start: date  # Monday, UTC
    payments: int
    frauds: int
    flagged: int  # review or decline
    declined: int
    precision_flag: float | None  # None: nothing flagged
    recall_flag: float | None  # None: no fraud labelled
    precision_decline: float | None
    recall_decline: float | None
    pr_auc: float | None
    degraded: bool = False


def average_precision(y: Sequence[bool], p: Sequence[float]) -> float:
    """sklearn's average_precision_score (ties broken as one threshold)."""
    pairs = sorted(zip(p, y, strict=True), key=lambda t: -t[0])
    positives = sum(y)
    tp = fp = 0
    ap = prev_recall = 0.0
    i = 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            tp += pairs[j][1]
            fp += not pairs[j][1]
            j += 1
        recall = tp / positives
        ap += (recall - prev_recall) * tp / (tp + fp)
        prev_recall, i = recall, j
    return ap


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def week_of(at: datetime) -> date:
    day = at.date()
    return day - timedelta(days=day.weekday())


def period_metrics(start: date, rows: Sequence[ScoredRow]) -> WeekMetrics:
    """The metrics over ``rows`` (a week, or a whole cut), labelled with ``start``."""
    frauds = sum(r.is_fraud for r in rows)
    flagged = [r for r in rows if r.decision is not Decision.APPROVE]
    declined = [r for r in rows if r.decision is Decision.DECLINE]
    caught_flag = sum(r.is_fraud for r in flagged)
    caught_decline = sum(r.is_fraud for r in declined)
    return WeekMetrics(
        week_start=start,
        payments=len(rows),
        frauds=frauds,
        flagged=len(flagged),
        declined=len(declined),
        precision_flag=_ratio(caught_flag, len(flagged)),
        recall_flag=_ratio(caught_flag, frauds),
        precision_decline=_ratio(caught_decline, len(declined)),
        recall_decline=_ratio(caught_decline, frauds),
        pr_auc=(
            None
            if frauds == 0
            else average_precision([r.is_fraud for r in rows], [r.model_score for r in rows])
        ),
    )


def weekly_metrics(rows: Iterable[ScoredRow]) -> list[WeekMetrics]:
    """One entry per calendar week (Monday to Sunday, UTC) with payments, oldest first,
    each marked ``degraded`` by the fixed rule."""
    by_week: dict[date, list[ScoredRow]] = {}
    for r in rows:
        by_week.setdefault(week_of(r.created_at), []).append(r)
    weeks = [period_metrics(start, by_week[start]) for start in sorted(by_week)]
    flags = degraded(weeks)
    return [replace(w, degraded=flag) for w, flag in zip(weeks, flags, strict=True)]


def degraded(weeks: Sequence[WeekMetrics]) -> list[bool]:
    """Per week: flag recall more than ``DEGRADED_DROP`` below the mean of the previous
    ``BASELINE_WEEKS`` consecutive weeks, with at least ``DEGRADED_MIN_FRAUDS`` frauds.

    The baseline needs all of those weeks, each with a recall (some fraud labelled);
    without it, or with too few frauds, a week is not degraded.
    """
    out: list[bool] = []
    for i, w in enumerate(weeks):
        prior = weeks[max(0, i - BASELINE_WEEKS) : i]
        consecutive = len(prior) == BASELINE_WEEKS and all(
            p.week_start == w.week_start - timedelta(weeks=BASELINE_WEEKS - k)
            for k, p in enumerate(prior)
        )
        recalls = [p.recall_flag for p in prior if p.recall_flag is not None]
        if (
            not consecutive
            or len(recalls) < BASELINE_WEEKS
            or w.recall_flag is None
            or w.frauds < DEGRADED_MIN_FRAUDS
        ):
            out.append(False)
            continue
        # "More than" 10 points: an exact drop of 10 is not degraded (float-safe).
        out.append(sum(recalls) / len(recalls) - w.recall_flag > DEGRADED_DROP + 1e-9)
    return out
