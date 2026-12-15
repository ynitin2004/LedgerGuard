"""Model metrics over time and the "degraded" rule (M13, ADR-051). Pure: no I/O.

Each matured payment is decided again by a model with the released rules and policy, as
the hot path would (``decide``). Per week of payments, the metrics compare those
decisions with the labels known at the cut-off: precision and recall at the decline
threshold, at the flag threshold (review or decline), and PR-AUC of the model score.

"Degraded" was fixed before any metric was measured: recall at the flag threshold for a
week more than 10 points below the mean of the previous 4 weeks, with at least 30 frauds
labelled in that week.

M16 (ADR-054 section 3) adds, next to that rule and also fixed before measuring:
- Wilson intervals for every rate;
- recall on *trusted positives* (payments whose fraud a customer confirmed), which
  friendly-fraud chargebacks cannot dilute;
- "degraded v2": the latest 4 weeks against the 8 before them, firing only when the two
  95 % intervals do not overlap, for trusted recall and for precision at decline;
- score drift without labels: the population stability index of the model score per week
  against the first 4 weeks, and the flag rate.
"""

from __future__ import annotations

import math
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
RECENT_WEEKS = 4  # degraded v2: the window judged
REFERENCE_WEEKS = 8  # degraded v2: the weeks before it
Z95 = 1.959963984540054
PSI_BINS = 10
PSI_ALARM = 0.2  # the usual convention: above 0.2 the distribution has shifted
PSI_FLOOR = 1e-4  # an empty bin counts as this share, so the logarithm is defined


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
    trusted_fraud: bool = False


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


# ---------------------------------------------------------------- M16: intervals and v2


@dataclass(frozen=True, slots=True)
class Rate:
    """``successes`` of ``n`` with its 95 % Wilson interval."""

    successes: int
    n: int
    low: float
    high: float

    @property
    def value(self) -> float:
        return self.successes / self.n


def wilson(successes: int, n: int) -> Rate | None:
    """The 95 % Wilson score interval; None when there is nothing to count."""
    if n <= 0:
        return None
    if not 0 <= successes <= n:
        raise ValueError("successes must lie between 0 and n")
    p = successes / n
    z2 = Z95 * Z95
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return Rate(successes, n, max(0.0, centre - half), min(1.0, centre + half))


def trusted_recall(rows: Iterable[ScoredRow]) -> Rate | None:
    """Recall at the flag threshold over payments whose fraud a customer confirmed."""
    trusted = [r for r in rows if r.trusted_fraud]
    return wilson(sum(r.decision is not Decision.APPROVE for r in trusted), len(trusted))


def decline_precision(rows: Iterable[ScoredRow]) -> Rate | None:
    """Share of declined payments labelled fraud."""
    declined = [r for r in rows if r.decision is Decision.DECLINE]
    return wilson(sum(r.is_fraud for r in declined), len(declined))


def detectable_drop(reference: Rate, recent_n: int) -> float | None:
    """The smallest drop (in rate, steps of half a point) that would make the recent
    interval fall wholly below the reference interval, if the recent window held
    ``recent_n`` cases. None if no drop could: the windows are too small to fire at all."""
    if recent_n <= 0:
        return None
    for half_points in range(1, 201):
        drop = half_points / 200
        rate = reference.value - drop
        if rate < 0:
            return None
        recent = wilson(round(rate * recent_n), recent_n)
        if recent is not None and recent.high < reference.low:
            return drop
    return None


@dataclass(frozen=True, slots=True)
class WindowCheck:
    """Degraded v2 for the ``RECENT_WEEKS`` ending with ``week_start``'s week."""

    week_start: date  # the last week of the recent window
    recall_recent: Rate | None
    recall_reference: Rate | None
    recall_degraded: bool
    recall_detectable_drop: float | None
    precision_recent: Rate | None
    precision_reference: Rate | None
    precision_degraded: bool


def _below(recent: Rate | None, reference: Rate | None) -> bool:
    return recent is not None and reference is not None and recent.high < reference.low


def degraded_v2(rows: Iterable[ScoredRow]) -> list[WindowCheck]:
    """One check per calendar week that has ``RECENT_WEEKS + REFERENCE_WEEKS`` weeks of
    data ending with it. A signal fires when the recent window's 95 % interval lies wholly
    below the reference window's; a window with nothing to count cannot fire."""
    by_week: dict[date, list[ScoredRow]] = {}
    for r in rows:
        by_week.setdefault(week_of(r.created_at), []).append(r)
    if not by_week:
        return []
    first, last = min(by_week), max(by_week)
    span = RECENT_WEEKS + REFERENCE_WEEKS
    out: list[WindowCheck] = []
    end = first + timedelta(weeks=span - 1)
    while end <= last:

        def window(newest: int, oldest: int, end: date = end) -> list[ScoredRow]:
            return [
                r
                for k in range(newest, oldest + 1)
                for r in by_week.get(end - timedelta(weeks=k), ())
            ]

        recent, reference = window(0, RECENT_WEEKS - 1), window(RECENT_WEEKS, span - 1)
        rr, rf = trusted_recall(recent), trusted_recall(reference)
        pr, pf = decline_precision(recent), decline_precision(reference)
        out.append(
            WindowCheck(
                week_start=end,
                recall_recent=rr,
                recall_reference=rf,
                recall_degraded=_below(rr, rf),
                recall_detectable_drop=(
                    None if rr is None or rf is None else detectable_drop(rf, rr.n)
                ),
                precision_recent=pr,
                precision_reference=pf,
                precision_degraded=_below(pr, pf),
            )
        )
        end += timedelta(weeks=1)
    return out


def psi(reference: Sequence[float], current: Sequence[float]) -> float | None:
    """Population stability index of ``current`` against ``reference`` over up to
    ``PSI_BINS`` quantile bins of the reference (equal cut points are merged, so a score
    with most of its mass at one value gets fewer bins). None if either side is empty."""
    if not reference or not current:
        return None
    ordered = sorted(reference)
    cuts = sorted(
        {ordered[min(len(ordered) - 1, len(ordered) * k // PSI_BINS)] for k in range(1, PSI_BINS)}
    )

    def shares(values: Sequence[float]) -> list[float]:
        counts = [0] * (len(cuts) + 1)
        for v in values:
            i = 0
            while i < len(cuts) and v > cuts[i]:
                i += 1
            counts[i] += 1
        return [max(c / len(values), PSI_FLOOR) for c in counts]

    return math.fsum(
        (a - e) * math.log(a / e) for e, a in zip(shares(reference), shares(current), strict=True)
    )


@dataclass(frozen=True, slots=True)
class DriftWeek:
    week_start: date
    payments: int
    flag_rate: float
    psi: float | None  # None for the reference weeks themselves
    alarm: bool


def weekly_drift(rows: Iterable[ScoredRow]) -> list[DriftWeek]:
    """Score drift per week against the first ``BASELINE_WEEKS`` weeks. Uses no label, so
    it can run on payments too young to have one."""
    by_week: dict[date, list[ScoredRow]] = {}
    for r in rows:
        by_week.setdefault(week_of(r.created_at), []).append(r)
    weeks = sorted(by_week)
    reference = [r.model_score for w in weeks[:BASELINE_WEEKS] for r in by_week[w]]
    out: list[DriftWeek] = []
    for i, w in enumerate(weeks):
        scores = [r.model_score for r in by_week[w]]
        value = None if i < BASELINE_WEEKS else psi(reference, scores)
        out.append(
            DriftWeek(
                week_start=w,
                payments=len(scores),
                flag_rate=sum(r.decision is not Decision.APPROVE for r in by_week[w]) / len(scores),
                psi=value,
                alarm=value is not None and value > PSI_ALARM,
            )
        )
    return out
