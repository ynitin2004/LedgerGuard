"""M13 label rules (ADR-051): implied labels, analyst labels, and the label as of a time."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerguard.domain.labels import (
    CLOCK_SKEW,
    InvalidOutcomeError,
    Label,
    LabelEvent,
    LabelSource,
    OutcomeKind,
    analyst_label,
    check_occurred_at,
    effective_label,
    label_for,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def ev(kind: OutcomeKind, days: float, label: Label | None = None) -> LabelEvent:
    source = (
        LabelSource.ANALYST if kind is OutcomeKind.ANALYST_DISPOSITION else LabelSource.MERCHANT
    )
    resolved = label if kind is OutcomeKind.ANALYST_DISPOSITION else label_for(kind)
    return LabelEvent(kind, resolved, source, T0 + timedelta(days=days))


def test_the_kind_implies_the_label() -> None:
    assert label_for(OutcomeKind.CHARGEBACK) is Label.FRAUD
    assert label_for(OutcomeKind.CONFIRMED_FRAUD) is Label.FRAUD
    assert label_for(OutcomeKind.CONFIRMED_LEGIT) is Label.LEGIT
    assert label_for(OutcomeKind.REFUND) is None
    assert label_for(OutcomeKind.DISPUTE_OPENED) is None
    with pytest.raises(InvalidOutcomeError):
        label_for(OutcomeKind.CHARGEBACK, Label.LEGIT)  # a chargeback is never "legit"


def test_only_an_analyst_disposition_brings_its_own_label() -> None:
    assert label_for(OutcomeKind.ANALYST_DISPOSITION, Label.LEGIT) is Label.LEGIT
    with pytest.raises(InvalidOutcomeError):
        label_for(OutcomeKind.ANALYST_DISPOSITION)
    assert analyst_label("approve") is Label.LEGIT
    assert analyst_label("decline") is Label.FRAUD
    with pytest.raises(InvalidOutcomeError):
        analyst_label("review")


def test_occurred_at_must_be_between_the_payment_and_now() -> None:
    now = T0 + timedelta(days=5)
    assert check_occurred_at(T0 + timedelta(days=1), T0, now) == T0 + timedelta(days=1)
    # Within the clock skew allowance a time is clamped into [payment, now], not refused.
    assert check_occurred_at(now + CLOCK_SKEW, T0, now) == now
    assert check_occurred_at(T0 - CLOCK_SKEW, T0, now) == T0
    with pytest.raises(InvalidOutcomeError, match="future"):
        check_occurred_at(now + CLOCK_SKEW + timedelta(seconds=1), T0, now)
    with pytest.raises(InvalidOutcomeError, match="before the payment"):
        check_occurred_at(T0 - CLOCK_SKEW - timedelta(seconds=1), T0, now)
    with pytest.raises(InvalidOutcomeError, match="time zone"):
        check_occurred_at(datetime(2026, 12, 2), T0, now)  # noqa: DTZ001 - the point


def test_effective_label_uses_only_what_had_arrived() -> None:
    events = [ev(OutcomeKind.CONFIRMED_LEGIT, 1), ev(OutcomeKind.CHARGEBACK, 10)]
    assert effective_label(events, T0) is None
    assert effective_label(events, T0 + timedelta(days=1)) is Label.LEGIT
    # The chargeback arrives later and outranks the merchant's confirmation.
    assert effective_label(events, T0 + timedelta(days=10)) is Label.FRAUD


def test_priority_beats_recency_and_recency_breaks_ties() -> None:
    late_legit = [ev(OutcomeKind.CHARGEBACK, 1), ev(OutcomeKind.CONFIRMED_LEGIT, 5)]
    assert effective_label(late_legit, T0 + timedelta(days=9)) is Label.FRAUD
    analyst = [
        ev(OutcomeKind.ANALYST_DISPOSITION, 1, Label.FRAUD),
        ev(OutcomeKind.ANALYST_DISPOSITION, 2, Label.LEGIT),  # the analyst changed their mind
    ]
    assert effective_label(analyst, T0 + timedelta(days=3), include_analyst=True) is Label.LEGIT
    # An exact tie goes to the row recorded later (callers pass rows in recorded order).
    tie = [ev(OutcomeKind.CHARGEBACK, 1), ev(OutcomeKind.CONFIRMED_FRAUD, 1)]
    same = [
        ev(OutcomeKind.ANALYST_DISPOSITION, 1, Label.FRAUD),
        ev(OutcomeKind.ANALYST_DISPOSITION, 1, Label.LEGIT),
    ]
    assert effective_label(same, T0 + timedelta(days=1), include_analyst=True) is Label.LEGIT
    assert (
        effective_label(list(reversed(same)), T0 + timedelta(days=1), include_analyst=True)
        is Label.FRAUD
    )
    assert effective_label(tie, T0 + timedelta(days=1)) is Label.FRAUD


def test_analyst_labels_are_left_out_unless_asked_for() -> None:
    events = [ev(OutcomeKind.ANALYST_DISPOSITION, 1, Label.FRAUD), ev(OutcomeKind.REFUND, 2)]
    later = T0 + timedelta(days=3)
    assert effective_label(events, later) is None  # a refund carries no label
    assert effective_label(events, later, include_analyst=True) is Label.FRAUD
    # Any network or merchant label outranks the analyst.
    events.append(ev(OutcomeKind.CONFIRMED_LEGIT, 2.5))
    assert effective_label(events, later, include_analyst=True) is Label.LEGIT


_KINDS = st.sampled_from(list(OutcomeKind))


@st.composite
def _events(draw: st.DrawFn) -> list[LabelEvent]:
    out = []
    for kind, minutes in draw(st.lists(st.tuples(_KINDS, st.integers(0, 60 * 24 * 60)))):
        label = draw(st.sampled_from([Label.FRAUD, Label.LEGIT]))
        out.append(ev(kind, minutes / (60 * 24), label))
    return out


@given(_events(), _events(), st.integers(0, 60 * 24 * 60), st.booleans())
def test_later_labels_never_change_the_label_as_of_a_cutoff(
    before: list[LabelEvent], extra: list[LabelEvent], cutoff_min: int, analyst: bool
) -> None:
    """The leakage property at the domain level: whatever arrives after the cut-off,
    the label as of the cut-off is the same."""
    cutoff = T0 + timedelta(minutes=cutoff_min)
    known = [e for e in before if e.available_at <= cutoff]
    future = [
        LabelEvent(e.kind, e.label, e.source, cutoff + timedelta(seconds=1) + (e.available_at - T0))
        for e in extra
    ]
    assert effective_label(known + future, cutoff, include_analyst=analyst) == effective_label(
        known, cutoff, include_analyst=analyst
    )
