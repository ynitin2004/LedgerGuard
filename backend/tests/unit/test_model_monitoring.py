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
    weekly_metrics,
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
