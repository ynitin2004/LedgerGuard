"""M13 dataset builder (ADR-051): a training set as known at a cut-off time.

Leakage properties: nothing after the cut-off (a payment, a label) changes a row; every
row is a matured payment; an earlier cut-off never has a payment a later one lacks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from ledgerguard.domain.labels import Label, LabelEvent, LabelSource, OutcomeKind
from ledgerguard.risk.dataset import (
    MATURITY,
    PaymentRecord,
    build_dataset,
    build_rows,
)
from ledgerguard.synthetic import SyntheticTxn

T0 = datetime(2026, 9, 1, tzinfo=UTC)
HORIZON_DAYS = 120  # payments and cut-offs within 120 days of T0

# (kind, label, source) combinations the labels table accepts.
KINDS = [
    (OutcomeKind.CHARGEBACK, Label.FRAUD, LabelSource.MERCHANT),
    (OutcomeKind.CONFIRMED_FRAUD, Label.FRAUD, LabelSource.MERCHANT),
    (OutcomeKind.CONFIRMED_LEGIT, Label.LEGIT, LabelSource.MERCHANT),
    (OutcomeKind.REFUND, None, LabelSource.MERCHANT),
    (OutcomeKind.ANALYST_DISPOSITION, Label.FRAUD, LabelSource.ANALYST),
    (OutcomeKind.ANALYST_DISPOSITION, Label.LEGIT, LabelSource.ANALYST),
    (OutcomeKind.CHARGEBACK, Label.FRAUD, LabelSource.GENERATOR),
]


def at(seconds: int) -> datetime:
    return T0 + timedelta(seconds=seconds)


# Hypothesis leans to small integers; sampling the day keeps times spread over the horizon
# (and puts labels on both sides of the cut-off), the seconds make ties rare but possible.
def times(days: int) -> st.SearchStrategy[int]:
    return st.builds(
        lambda d, s: d * 86_400 + s,
        st.sampled_from(range(days + 1)),
        st.sampled_from([0, 1, 3_600, 43_200, 86_399]),
    )


@st.composite
def payment(draw: st.DrawFn, index: int) -> PaymentRecord:
    return PaymentRecord(
        transaction_id=f"t{index}",
        customer_token=draw(st.sampled_from(["c1", "c2", "c3"])),
        merchant_id=draw(st.sampled_from(["m1", "m2"])),
        merchant_category=draw(st.sampled_from(["5411", "5732"])),
        amount_minor=draw(st.integers(100, 500_000)),
        currency="USD",
        created_at=at(draw(times(HORIZON_DAYS))),
        status=draw(st.sampled_from(["settled_sim", "failed_sim"])),
        device_id=draw(st.sampled_from([None, "d1", "d2"])),
    )


@st.composite
def history(draw: st.DrawFn) -> tuple[list[PaymentRecord], dict[str, list[LabelEvent]]]:
    n = draw(st.integers(0, 25))
    payments = [draw(payment(i)) for i in range(n)]
    labels: dict[str, list[LabelEvent]] = {}
    for p in payments:
        for _ in range(draw(st.integers(0, 3))):
            kind, label, source = draw(st.sampled_from(KINDS))
            # A label arrives at or after its payment (the table's CHECK and clamp).
            delay = draw(times(60))
            available = p.created_at + timedelta(seconds=delay)
            labels.setdefault(p.transaction_id, []).append(
                LabelEvent(kind, label, source, available)
            )
    return payments, labels


cutoffs = times(HORIZON_DAYS).map(at)


@settings(max_examples=200, deadline=None)
@given(history(), cutoffs, st.booleans())
def test_nothing_after_the_cutoff_reaches_a_row(
    known: tuple[list[PaymentRecord], dict[str, list[LabelEvent]]],
    cutoff: datetime,
    include_analyst: bool,
) -> None:
    payments, labels = known
    # Keep only what was known at the cut-off ...
    past_payments = [p for p in payments if p.created_at <= cutoff]
    past_ids = {p.transaction_id for p in past_payments}
    past_labels = {
        t: [e for e in events if e.available_at <= cutoff]
        for t, events in labels.items()
        if t in past_ids
    }
    # ... and the answer is the same as with everything that happened later.
    full = build_dataset(payments, labels, cutoff=cutoff, include_analyst=include_analyst)
    past = build_dataset(past_payments, past_labels, cutoff=cutoff, include_analyst=include_analyst)
    assert full == past


@settings(max_examples=200, deadline=None)
@given(history(), cutoffs, times(30))
def test_rows_are_matured_and_an_earlier_cutoff_adds_none(
    known: tuple[list[PaymentRecord], dict[str, list[LabelEvent]]],
    cutoff: datetime,
    back_s: int,
) -> None:
    payments, labels = known
    cut = build_dataset(payments, labels, cutoff=cutoff)
    assert all(r.created_at <= cutoff - MATURITY for r in cut.rows)
    assert cut.fraud + cut.legit + cut.assumed_legit == len(cut.rows)
    assert sum(r.is_fraud for r in cut.rows) == cut.fraud
    seen = sum(1 for p in payments if p.created_at <= cutoff)
    assert len(cut.rows) + cut.excluded_young == seen
    earlier = build_dataset(payments, labels, cutoff=cutoff - timedelta(seconds=back_s))
    assert {r.transaction_id for r in earlier.rows} <= {r.transaction_id for r in cut.rows}


def test_labels_count_only_once_known() -> None:
    p = [
        PaymentRecord("old", "c1", "m1", "5411", 1000, "USD", at(0), "settled_sim"),
        PaymentRecord("legit", "c1", "m1", "5411", 1000, "USD", at(3600), "settled_sim"),
        PaymentRecord("analyst", "c2", "m1", "5411", 1000, "USD", at(7200), "settled_sim"),
        PaymentRecord("young", "c2", "m1", "5411", 1000, "USD", at(50 * 86_400), "settled_sim"),
    ]
    chargeback_at = at(30 * 86_400)
    labels = {
        "old": [
            LabelEvent(OutcomeKind.CHARGEBACK, Label.FRAUD, LabelSource.MERCHANT, chargeback_at)
        ],
        "legit": [
            LabelEvent(OutcomeKind.CONFIRMED_LEGIT, Label.LEGIT, LabelSource.MERCHANT, at(86_400))
        ],
        "analyst": [
            LabelEvent(OutcomeKind.ANALYST_DISPOSITION, Label.FRAUD, LabelSource.ANALYST, at(9000))
        ],
        "young": [
            LabelEvent(OutcomeKind.CHARGEBACK, Label.FRAUD, LabelSource.MERCHANT, at(51 * 86_400))
        ],
    }
    # Before the chargeback arrives, "old" is an unlabelled, matured payment: assumed legit.
    before = build_dataset(p, labels, cutoff=chargeback_at - timedelta(seconds=1))
    assert [(r.transaction_id, r.is_fraud) for r in before.rows] == [
        ("old", False),
        ("legit", False),
        ("analyst", False),
    ]
    assert (before.fraud, before.legit, before.assumed_legit, before.excluded_young) == (0, 1, 2, 0)
    # Once it has arrived, the same payment is fraud. "young" is within 21 days: left out.
    after = build_dataset(p, labels, cutoff=at(60 * 86_400))
    assert [(r.transaction_id, r.is_fraud) for r in after.rows] == [
        ("old", True),
        ("legit", False),
        ("analyst", False),
    ]
    assert (after.fraud, after.legit, after.assumed_legit, after.excluded_young) == (1, 1, 1, 1)
    # Analyst dispositions only when asked (they only exist for flagged payments).
    with_analyst = build_dataset(p, labels, cutoff=at(60 * 86_400), include_analyst=True)
    assert [r.is_fraud for r in with_analyst.rows] == [True, False, True]
    # ``since`` drops rows but keeps their history: "legit" still sees "old" in c1's past.
    since = build_dataset(p, labels, cutoff=at(60 * 86_400), since=at(1800))
    assert [r.transaction_id for r in since.rows] == ["legit", "analyst"]
    assert since.rows[0].features == after.rows[1].features


def test_trusted_fraud_is_a_customer_confirmation_known_at_the_cutoff() -> None:
    """M16 (ADR-054): only ``confirmed_fraud`` marks a row trusted, and only once known."""
    p = [
        PaymentRecord("confirmed", "c1", "m1", "5411", 1000, "USD", at(0), "settled_sim"),
        PaymentRecord("chargeback", "c2", "m1", "5411", 1000, "USD", at(60), "settled_sim"),
        PaymentRecord("analyst", "c3", "m1", "5411", 1000, "USD", at(120), "settled_sim"),
    ]
    confirmed_at = at(2 * 86_400)
    labels = {
        "confirmed": [
            LabelEvent(OutcomeKind.CONFIRMED_FRAUD, Label.FRAUD, LabelSource.MERCHANT, confirmed_at)
        ],
        "chargeback": [
            LabelEvent(OutcomeKind.CHARGEBACK, Label.FRAUD, LabelSource.MERCHANT, at(86_400))
        ],
        "analyst": [
            LabelEvent(OutcomeKind.ANALYST_DISPOSITION, Label.FRAUD, LabelSource.ANALYST, at(300))
        ],
    }
    cut = build_dataset(p, labels, cutoff=at(40 * 86_400), include_analyst=True)
    assert [(r.transaction_id, r.is_fraud, r.trusted_fraud) for r in cut.rows] == [
        ("confirmed", True, True),
        ("chargeback", True, False),  # a chargeback may be friendly fraud
        ("analyst", True, False),  # an analyst only saw what the model flagged
    ]
    # One second before the confirmation is known, the row is not trusted (and not fraud).
    early = build_dataset(
        p, labels, cutoff=confirmed_at - timedelta(seconds=1), maturity=timedelta(0)
    )
    assert (early.rows[0].is_fraud, early.rows[0].trusted_fraud) == (False, False)


def test_build_rows_is_the_same_walk() -> None:
    """The synthetic builder and the cut-off builder compute identical features."""
    txns = [
        SyntheticTxn("c1", "m1", "5411", 1200, "USD", at(0), "settled_sim", False, None, "d1"),
        SyntheticTxn("c1", "m2", "5732", 90_000, "USD", at(60), "failed_sim", True, "ato", "d1"),
        SyntheticTxn("c2", "m2", "5732", 80_000, "USD", at(120), "settled_sim", True, "ato", "d1"),
    ]
    records = [
        PaymentRecord(
            f"t{i}",
            t.customer_token,
            t.merchant_id,
            t.merchant_category,
            t.amount_minor,
            t.currency,
            t.created_at,
            t.status,
            t.device_id,
        )
        for i, t in enumerate(txns)
    ]
    cut = build_dataset(records, {}, cutoff=at(0) + MATURITY + timedelta(days=1))
    assert [r.features for r in cut.rows] == [r.features for r in build_rows(txns)]
