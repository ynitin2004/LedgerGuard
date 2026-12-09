"""Simulated outcomes for synthetic payments (M13, ADR-051). Pure: no I/O.

What happens to a payment after its decision, drawn from its ground truth with the noise
real labels have:

- a fraud gets a chargeback 80 % of the time, after 3-25 days (median about 10);
- otherwise the customer confirms the fraud 15 % of the time, after 1-3 days;
- the remaining 5 % of frauds are never labelled;
- 0.3 % of legitimate payments get a chargeback anyway ("friendly fraud": a wrong label);
- 2 % of legitimate payments are refunded after 1-14 days (a refund carries no label).

Delays are when the outcome reaches the platform; the simulator also uses them as the
time it happened.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from ledgerguard.domain.labels import OutcomeKind


@dataclass(frozen=True, slots=True)
class OutcomeRates:
    chargeback: float = 0.80
    confirmed_fraud: float = 0.15  # the rest of the frauds (5 %) are never labelled
    friendly_fraud: float = 0.003
    refund: float = 0.02
    chargeback_median_days: float = 10.0
    chargeback_sigma: float = 0.45
    chargeback_min_days: float = 3.0
    chargeback_max_days: float = 25.0


@dataclass(frozen=True, slots=True)
class SimulatedOutcome:
    index: int  # position of the payment in the input
    kind: OutcomeKind
    delay: timedelta  # after the payment


def simulate_outcomes(
    is_fraud: Sequence[bool], *, seed: int, rates: OutcomeRates | None = None
) -> list[SimulatedOutcome]:
    """At most one outcome per payment, in input order. Same seed, same outcomes."""
    r = rates or OutcomeRates()
    rng = random.Random(seed)  # noqa: S311 - simulation, not cryptography

    def chargeback_delay() -> timedelta:
        days = r.chargeback_median_days * math.exp(rng.gauss(0.0, r.chargeback_sigma))
        days = min(max(days, r.chargeback_min_days), r.chargeback_max_days)
        return timedelta(days=days)

    outcomes: list[SimulatedOutcome] = []
    for i, fraud in enumerate(is_fraud):
        u = rng.random()
        if fraud:
            if u < r.chargeback:
                outcomes.append(SimulatedOutcome(i, OutcomeKind.CHARGEBACK, chargeback_delay()))
            elif u < r.chargeback + r.confirmed_fraud:
                delay = timedelta(days=rng.uniform(1.0, 3.0))
                outcomes.append(SimulatedOutcome(i, OutcomeKind.CONFIRMED_FRAUD, delay))
        elif u < r.friendly_fraud:
            outcomes.append(SimulatedOutcome(i, OutcomeKind.CHARGEBACK, chargeback_delay()))
        elif u < r.friendly_fraud + r.refund:
            delay = timedelta(days=rng.uniform(1.0, 14.0))
            outcomes.append(SimulatedOutcome(i, OutcomeKind.REFUND, delay))
    return outcomes
