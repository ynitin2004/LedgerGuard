"""Outcomes and labels (M13, ADR-051). Pure: no I/O.

An outcome is something that happened to a payment after its decision (a chargeback, a
refund, an analyst's disposition). Some outcomes carry a label (fraud or legit), some do
not. Labels arrive late and may be wrong, so every one has a time it became known
(``available_at``); the effective label of a payment is always "as of" a moment.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class OutcomeKind(StrEnum):
    CHARGEBACK = "chargeback"
    CONFIRMED_FRAUD = "confirmed_fraud"
    CONFIRMED_LEGIT = "confirmed_legit"
    REFUND = "refund"
    DISPUTE_OPENED = "dispute_opened"
    ANALYST_DISPOSITION = "analyst_disposition"


class Label(StrEnum):
    FRAUD = "fraud"
    LEGIT = "legit"


class LabelSource(StrEnum):
    MERCHANT = "merchant"  # POST /v1/outcomes
    ANALYST = "analyst"  # case approve/decline
    GENERATOR = "generator"  # simulated outcomes for seeded history


# Kinds a merchant may report; an analyst disposition only comes from a case action.
MERCHANT_KINDS = frozenset(
    {
        OutcomeKind.CHARGEBACK,
        OutcomeKind.CONFIRMED_FRAUD,
        OutcomeKind.CONFIRMED_LEGIT,
        OutcomeKind.REFUND,
        OutcomeKind.DISPUTE_OPENED,
    }
)

_IMPLIED: dict[OutcomeKind, Label | None] = {
    OutcomeKind.CHARGEBACK: Label.FRAUD,
    OutcomeKind.CONFIRMED_FRAUD: Label.FRAUD,
    OutcomeKind.CONFIRMED_LEGIT: Label.LEGIT,
    OutcomeKind.REFUND: None,  # a refund says nothing about fraud
    OutcomeKind.DISPUTE_OPENED: None,  # not resolved yet
}

# Higher wins. A network chargeback or a confirmed fraud outranks a merchant's or an
# analyst's opinion; an analyst only labels what the model flagged.
PRIORITY: dict[OutcomeKind, int] = {
    OutcomeKind.CHARGEBACK: 3,
    OutcomeKind.CONFIRMED_FRAUD: 3,
    OutcomeKind.CONFIRMED_LEGIT: 2,
    OutcomeKind.ANALYST_DISPOSITION: 1,
}


class InvalidOutcomeError(ValueError):
    """An outcome violates a domain rule."""


def label_for(kind: OutcomeKind, analyst_label: Label | None = None) -> Label | None:
    """The label an outcome carries. Only an analyst disposition brings its own."""
    if kind is OutcomeKind.ANALYST_DISPOSITION:
        if analyst_label is None:
            raise InvalidOutcomeError("an analyst disposition needs a label")
        return analyst_label
    if analyst_label is not None:
        raise InvalidOutcomeError(f"{kind.value} implies its label; none may be given")
    return _IMPLIED[kind]


def analyst_label(decision: str) -> Label:
    """Case override -> label: approve means legitimate, decline means fraud."""
    if decision == "approve":
        return Label.LEGIT
    if decision == "decline":
        return Label.FRAUD
    raise InvalidOutcomeError(f"no label for decision {decision!r}")


# Merchant and platform clocks disagree a little; within this, a time is clamped, not refused.
CLOCK_SKEW = timedelta(minutes=5)


def check_occurred_at(occurred_at: datetime, payment_at: datetime, now: datetime) -> datetime:
    """``occurred_at`` must lie between the payment and now, give or take ``CLOCK_SKEW``.

    Returns it clamped into [payment_at, now], so the stored time is never after
    ``available_at`` (now) or before the payment.
    """
    if occurred_at.tzinfo is None:
        raise InvalidOutcomeError("occurred_at needs a time zone")
    if occurred_at > now + CLOCK_SKEW:
        raise InvalidOutcomeError("occurred_at is in the future")
    if occurred_at < payment_at - CLOCK_SKEW:
        raise InvalidOutcomeError("occurred_at is before the payment")
    return min(max(occurred_at, payment_at), now)


@dataclass(frozen=True, slots=True)
class LabelEvent:
    """One labels row, as the effective-label rule needs it."""

    kind: OutcomeKind
    label: Label | None
    source: LabelSource
    available_at: datetime


def effective_label(
    events: Iterable[LabelEvent], as_of: datetime, *, include_analyst: bool = False
) -> Label | None:
    """The payment's label as known at ``as_of`` (ADR-051).

    Among labelled rows available by then (analyst rows only if asked), the highest
    priority wins; within a priority, the latest to arrive; on an exact tie, the later in
    the given order (callers pass rows in the order they were recorded). None if nothing
    qualifies.
    """
    best: LabelEvent | None = None
    for e in events:
        if e.label is None or e.available_at > as_of:
            continue
        if e.source is LabelSource.ANALYST and not include_analyst:
            continue
        if best is None or (PRIORITY[e.kind], e.available_at) >= (
            PRIORITY[best.kind],
            best.available_at,
        ):
            best = e
    return None if best is None else best.label
