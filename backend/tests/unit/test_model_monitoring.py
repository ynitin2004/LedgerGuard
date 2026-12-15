"""M13 (ADR-051): simulated outcomes, weekly model metrics and the fixed "degraded" rule."""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from ledgerguard.domain.labels import OutcomeKind
from ledgerguard.domain.transactions import Decision
from ledgerguard.infrastructure.risk_assets import load_model_file, load_policy, load_rules
from ledgerguard.risk.dataset import build_rows
from ledgerguard.risk.engine import RiskEngine
from ledgerguard.risk.monitoring import (
    ScoredRow,
    WeekMetrics,
    decide,
    degraded,
    degraded_v2,
    detectable_drop,
    psi,
    trusted_recall,
    week_of,
    weekly_drift,
    weekly_metrics,
    wilson,
)
from ledgerguard.synthetic import SyntheticConfig, generate
from ledgerguard.synthetic_outcomes import simulate_outcomes

REPO_ROOT = Path(__file__).resolve().parents[2]
APPROVE, REVIEW, DECLINE = Decision.APPROVE, Decision.REVIEW, Decision.DECLINE


def test_outcome_rates_and_delays() -> None:
    n = 200_000
    frauds = [i % 10 == 0 for i in range(n)]  # 20,000 frauds, 180,000 legitimate
    outcomes = simulate_outcomes(frauds, seed=3)
    assert outcomes == simulate_outcomes(frauds, seed=3)  # same seed, same outcomes
    assert len({o.index for o in outcomes}) == len(outcomes)  # at most one per payment
    on_fraud = Counter(o.kind for o in outcomes if frauds[o.index])
    on_legit = Counter(o.kind for o in outcomes if not frauds[o.index])
    assert on_fraud[OutcomeKind.CHARGEBACK] / 20_000 == pytest.approx(0.80, abs=0.01)
    assert on_fraud[OutcomeKind.CONFIRMED_FRAUD] / 20_000 == pytest.approx(0.15, abs=0.01)
    unlabelled = 20_000 - on_fraud.total()
    assert unlabelled / 20_000 == pytest.approx(0.05, abs=0.006)
    assert on_legit[OutcomeKind.CHARGEBACK] / 180_000 == pytest.approx(0.003, abs=0.0006)
    assert on_legit[OutcomeKind.REFUND] / 180_000 == pytest.approx(0.02, abs=0.002)
    assert set(on_fraud) <= {OutcomeKind.CHARGEBACK, OutcomeKind.CONFIRMED_FRAUD}
    assert set(on_legit) <= {OutcomeKind.CHARGEBACK, OutcomeKind.REFUND}
    cb_days = [o.delay / timedelta(days=1) for o in outcomes if o.kind is OutcomeKind.CHARGEBACK]
    assert min(cb_days) >= 3
    assert max(cb_days) <= 25
    assert statistics.median(cb_days) == pytest.approx(10, abs=0.5)
    confirmed = [
        o.delay / timedelta(days=1) for o in outcomes if o.kind is OutcomeKind.CONFIRMED_FRAUD
    ]
    assert min(confirmed) >= 1
    assert max(confirmed) <= 3
    refunds = [o.delay / timedelta(days=1) for o in outcomes if o.kind is OutcomeKind.REFUND]
    assert min(refunds) >= 1
    assert max(refunds) <= 14


def test_decide_matches_the_risk_engine() -> None:
    """The metrics decide exactly as the hot path does with the same model."""
    rules = load_rules(REPO_ROOT, "1.1")
    policy = load_policy(REPO_ROOT, "1.1")
    model = load_model_file(REPO_ROOT / "models" / "lr-v2.json")
    engine = RiskEngine(rules=rules, model=model, policy=policy)
    rows = build_rows(generate(SyntheticConfig(seed=5, customers=200, days=10, devices=True)))
    assert any(r.is_fraud for r in rows)
    for r in rows:
        outcome = engine.evaluate(r.features)
        assert decide(rules, model, policy, r.features) == (outcome.decision, outcome.model_score)


def at(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 11, 2, hour, tzinfo=UTC) + timedelta(days=day)  # a Monday


def test_weekly_metrics_by_hand() -> None:
    rows = [
        ScoredRow(at(0), True, DECLINE, 0.9),
        ScoredRow(at(1), True, REVIEW, 0.6),
        ScoredRow(at(2), True, APPROVE, 0.2),
        ScoredRow(at(3), False, DECLINE, 0.8),
        ScoredRow(at(6, 23), False, APPROVE, 0.1),  # Sunday: still week one
        ScoredRow(at(7, 0), False, APPROVE, 0.1),  # Monday 00:00: week two, no fraud
    ]
    one, two = weekly_metrics(rows)
    assert one == WeekMetrics(
        week_start=date(2026, 11, 2),
        payments=5,
        frauds=3,
        flagged=3,
        declined=2,
        precision_flag=2 / 3,
        recall_flag=2 / 3,
        precision_decline=1 / 2,
        recall_decline=1 / 3,
        pr_auc=pytest.approx((1 / 3) * 1 + (1 / 3) * (2 / 3) + (1 / 3) * (3 / 4)),  # type: ignore[arg-type]
    )
    assert (two.week_start, two.payments, two.frauds) == (date(2026, 11, 9), 1, 0)
    assert (two.precision_flag, two.recall_flag, two.pr_auc) == (None, None, None)


def week(n: int, recall: float | None, frauds: int = 40) -> WeekMetrics:
    return WeekMetrics(
        date(2026, 9, 7) + timedelta(weeks=n), 1000, frauds, 50, 20, 0.5, recall, 0.5, recall, 0.5
    )


def test_degraded_only_by_the_fixed_rule() -> None:
    base = [week(i, 0.80) for i in range(4)]
    # More than 10 points below the 4-week mean (0.80): degraded.
    assert degraded([*base, week(4, 0.69)]) == [False] * 4 + [True]
    # Exactly 10 points: not.
    assert degraded([*base, week(4, 0.70)])[-1] is False
    # Too few frauds in the week: not, however low.
    assert degraded([*base, week(4, 0.10, frauds=29)])[-1] is False
    assert degraded([*base, week(4, 0.10, frauds=30)])[-1] is True
    # Fewer than 4 weeks before it, a gap in them, or one without recall: no baseline.
    assert degraded([*base[1:], week(4, 0.10)])[-1] is False
    gap = [week(0, 0.8), week(1, 0.8), week(2, 0.8), week(4, 0.8), week(5, 0.1)]
    assert degraded(gap)[-1] is False
    assert degraded([*base[:3], week(3, None, frauds=0), week(4, 0.10)])[-1] is False
    # The mean is over the 4 weeks just before, not all history.
    old = [week(i, 0.99) for i in range(4)] + [week(i, 0.60) for i in range(4, 8)]
    assert degraded([*old, week(8, 0.55)])[-1] is False
    # weekly_metrics applies it.
    rows = []
    for n, caught in enumerate([30, 30, 30, 30, 20]):
        start = 7 * n
        rows += [ScoredRow(at(start), True, REVIEW, 0.7) for _ in range(caught)]
        rows += [ScoredRow(at(start), True, APPROVE, 0.1) for _ in range(40 - caught)]
    assert [w.degraded for w in weekly_metrics(rows)] == [False] * 4 + [True]


# ---------------------------------------------------------------- M16 (ADR-054 section 3)


def _rows(
    week: int, n: int, *, flagged: int, trusted: bool = True, fraud: bool = True
) -> list[ScoredRow]:
    """``n`` rows in calendar week ``week`` (0 = the week of 2026-01-05), ``flagged`` of
    them reviewed and the rest approved."""
    at = datetime(2026, 1, 5, 12, tzinfo=UTC) + timedelta(weeks=week)
    return [
        ScoredRow(at, fraud, REVIEW if i < flagged else APPROVE, 0.5, trusted_fraud=trusted)
        for i in range(n)
    ]


def test_wilson_interval() -> None:
    rate = wilson(80, 100)
    assert rate is not None
    assert rate.value == 0.8
    # Published values for 80 of 100 at 95 %.
    assert rate.low == pytest.approx(0.7112, abs=5e-4)
    assert rate.high == pytest.approx(0.8666, abs=5e-4)
    assert wilson(0, 0) is None
    edge = wilson(0, 10)
    assert edge is not None
    assert edge.low == 0.0
    assert 0.25 < edge.high < 0.31  # never a zero-width interval on a small sample
    with pytest.raises(ValueError, match="between 0 and n"):
        wilson(11, 10)


def test_trusted_recall_ignores_labels_a_customer_did_not_confirm() -> None:
    # 40 confirmed frauds, 36 flagged; 400 chargeback-only "frauds" the model approved
    # (friendly fraud). Label recall collapses; trusted recall does not move.
    rows = _rows(0, 40, flagged=36) + _rows(0, 400, flagged=0, trusted=False)
    trusted = trusted_recall(rows)
    assert trusted is not None
    assert (trusted.successes, trusted.n) == (36, 40)
    assert weekly_metrics(rows)[0].recall_flag == pytest.approx(36 / 440)
    assert trusted_recall(_rows(0, 5, flagged=5, trusted=False)) is None


def test_degraded_v2_fires_only_when_the_intervals_separate() -> None:
    reference = [r for w in range(8) for r in _rows(w, 50, flagged=45)]  # 90 % of 400
    steady = [r for w in range(8, 12) for r in _rows(w, 50, flagged=44)]
    checks = degraded_v2(reference + steady)
    assert [c.week_start for c in checks] == [date(2026, 3, 23)]  # the 12th week
    assert not checks[0].recall_degraded
    assert checks[0].recall_reference is not None
    assert checks[0].recall_reference.n == 400
    # A real drop on enough cases: 90 % -> 60 % of 200.
    dropped = [r for w in range(8, 12) for r in _rows(w, 50, flagged=30)]
    assert degraded_v2(reference + dropped)[0].recall_degraded
    # A 15-point drop on 2 cases a week (6 of 8 flagged) cannot be told from noise: it
    # does not fire, and the check says how large a drop this volume could have shown.
    thin = [r for w in range(8, 12) for r in _rows(w, 2, flagged=2 - w % 2)]
    thin_check = degraded_v2(reference + thin)[0]
    assert thin_check.recall_recent is not None
    assert (thin_check.recall_recent.successes, thin_check.recall_recent.n) == (6, 8)
    assert not thin_check.recall_degraded
    assert thin_check.recall_detectable_drop is not None
    assert thin_check.recall_detectable_drop > 0.15
    # Fewer than 12 weeks of data: no check at all.
    assert degraded_v2(reference) == []
    # An empty week inside the span is a week with nothing in it, not a gap to skip.
    holed = [r for r in reference + dropped if week_of(r.created_at) != date(2026, 1, 19)]
    assert [c.week_start for c in degraded_v2(holed)] == [date(2026, 3, 23)]


def test_degraded_v2_precision_at_decline() -> None:
    def declines(week: int, frauds: int, legit: int) -> list[ScoredRow]:
        at = datetime(2026, 1, 5, 12, tzinfo=UTC) + timedelta(weeks=week)
        return [ScoredRow(at, i < frauds, DECLINE, 0.9) for i in range(frauds + legit)]

    reference = [r for w in range(8) for r in declines(w, 45, 5)]
    worse = [r for w in range(8, 12) for r in declines(w, 25, 25)]
    check = degraded_v2(reference + worse)[0]
    assert check.precision_degraded
    assert not check.recall_degraded  # no trusted positives: that signal cannot fire
    assert check.recall_recent is None


def test_detectable_drop_shrinks_with_volume() -> None:
    reference = wilson(360, 400)
    assert reference is not None
    small, large = detectable_drop(reference, 25), detectable_drop(reference, 2000)
    assert small is not None
    assert large is not None
    assert large < 0.06 < 0.15 < small
    assert detectable_drop(reference, 0) is None


def test_psi() -> None:
    reference = [i / 1000 for i in range(1000)]
    assert psi(reference, reference) == pytest.approx(0.0, abs=1e-12)
    shifted = [min(1.0, x + 0.3) for x in reference]
    value = psi(reference, shifted)
    assert value is not None
    assert value > 0.2
    assert psi([], reference) is None
    assert psi(reference, []) is None
    # A score that is almost always 0: equal cut points merge instead of failing.
    lumpy = [0.0] * 990 + [0.9] * 10
    assert psi(lumpy, lumpy) == pytest.approx(0.0, abs=1e-12)
    moved = psi(lumpy, [0.0] * 900 + [0.9] * 100)
    assert moved is not None
    assert moved > 0.2


def test_weekly_drift_needs_no_labels() -> None:
    def week(k: int, score: float, flagged: int) -> list[ScoredRow]:
        at = datetime(2026, 1, 5, 12, tzinfo=UTC) + timedelta(weeks=k)
        return [
            ScoredRow(at, False, REVIEW if i < flagged else APPROVE, score + i / 10_000)
            for i in range(200)
        ]

    rows = [r for k in range(5) for r in week(k, 0.05, 4)] + week(5, 0.60, 120)
    drift = weekly_drift(rows)
    assert [d.psi for d in drift[:4]] == [None, None, None, None]  # the reference itself
    assert drift[4].psi is not None
    assert not drift[4].alarm
    assert drift[5].alarm
    assert drift[5].flag_rate == pytest.approx(0.6)
