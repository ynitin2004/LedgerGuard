"""Turn a chronological payment stream into (features, label) rows.

Each row's features come from ``compute_features`` with only the customer's strictly
earlier payments as history, the device's strictly earlier payments (any customer) as
device history, and velocity from ``velocity_from_history``: the same definitions the hot
path computes. Two differences: the hot path caps history at its newest 1,000 (customer)
and 500 (device) rows, and it cannot see payments committed at the same moment as its
own; neither occurs in the synthetic data (busiest device: 250).

Two builders share that walk (``iter_features``):

- ``build_rows``: synthetic payments that carry their own ground truth (training, M3-M12).
- ``build_dataset``: stored payments plus the labels table, as known at a cut-off time
  (M13, ADR-051). Nothing after the cut-off reaches a row: not a later payment, not a
  later label.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from ledgerguard.domain.labels import Label, LabelEvent, OutcomeKind, effective_label
from ledgerguard.risk.features import (
    HISTORY_WINDOW,
    DeviceHistoryItem,
    FeatureSnapshot,
    HistoryItem,
    PaymentAttempt,
    compute_features,
    velocity_from_history,
)
from ledgerguard.synthetic import SyntheticTxn


class PaymentLike(Protocol):
    """What the feature walk reads from a payment."""

    @property
    def customer_token(self) -> str: ...
    @property
    def merchant_id(self) -> str: ...
    @property
    def merchant_category(self) -> str: ...
    @property
    def amount_minor(self) -> int: ...
    @property
    def currency(self) -> str: ...
    @property
    def created_at(self) -> datetime: ...
    @property
    def status(self) -> str: ...
    @property
    def device_id(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class LabelledRow:
    features: FeatureSnapshot
    is_fraud: bool
    created_at: datetime
    customer_token: str
    pattern: str | None = None
    device_id: str | None = None
    amount_minor: int = 0
    transaction_id: str | None = None
    # A customer confirmed the fraud by the cut-off (M16, ADR-054): a label that friendly
    # fraud never produces, so recall measured on these rows is not diluted by it.
    trusted_fraud: bool = False


def iter_features[P: PaymentLike](
    payments: Iterable[P],
) -> Iterator[tuple[P, FeatureSnapshot]]:
    """Each payment, in time order, with the features the hot path would have computed."""
    histories: dict[str, list[HistoryItem]] = {}
    device_histories: dict[str, list[DeviceHistoryItem]] = {}
    for t in sorted(payments, key=lambda x: x.created_at):
        history = histories.setdefault(t.customer_token, [])
        # Drop items older than the window (history is append-only and time-ordered).
        while history and history[0].created_at <= t.created_at - HISTORY_WINDOW:
            history.pop(0)
        prior = [h for h in history if h.created_at < t.created_at]
        device_prior: list[DeviceHistoryItem] = []
        if t.device_id is not None:
            on_device = device_histories.setdefault(t.device_id, [])
            while on_device and on_device[0].created_at <= t.created_at - HISTORY_WINDOW:
                on_device.pop(0)
            device_prior = [d for d in on_device if d.created_at < t.created_at]
        attempt = PaymentAttempt(
            t.amount_minor,
            t.currency,
            t.merchant_id,
            t.merchant_category,
            customer_token=t.customer_token,
            device_id=t.device_id,
        )
        yield (
            t,
            compute_features(
                attempt,
                prior,
                t.created_at,
                velocity_from_history(prior, t.created_at),
                device_prior,
            ),
        )
        history.append(
            HistoryItem(
                t.created_at,
                t.amount_minor,
                t.currency,
                t.merchant_id,
                t.merchant_category,
                t.status,
                device_id=t.device_id,
            )
        )
        if t.device_id is not None:
            device_histories[t.device_id].append(
                DeviceHistoryItem(t.created_at, t.customer_token, t.status)
            )


def build_rows(txns: Iterable[SyntheticTxn]) -> list[LabelledRow]:
    return [
        LabelledRow(
            features,
            t.is_fraud,
            t.created_at,
            t.customer_token,
            t.pattern,
            t.device_id,
            t.amount_minor,
        )
        for t, features in iter_features(txns)
    ]


# A payment younger than this at the cut-off is left out: most of its fraud labels have not
# arrived yet (chargebacks take days to weeks), so calling it legit would be wrong (ADR-051).
MATURITY = timedelta(days=21)


@dataclass(frozen=True, slots=True)
class PaymentRecord:
    """A stored payment, as the dataset builder reads it."""

    transaction_id: str
    customer_token: str
    merchant_id: str
    merchant_category: str
    amount_minor: int
    currency: str
    created_at: datetime
    status: str
    device_id: str | None = None


@dataclass(frozen=True, slots=True)
class DatasetCut:
    """Rows as known at ``cutoff``, with the counts that say how they were labelled."""

    cutoff: datetime
    maturity: timedelta
    rows: list[LabelledRow]
    fraud: int  # labelled fraud by the cut-off
    legit: int  # labelled legit by the cut-off
    assumed_legit: int  # matured with no label: taken as legit
    excluded_young: int  # paid within ``maturity`` of the cut-off: left out

    @property
    def row_cutoff(self) -> datetime:
        """The newest payment time a row can have."""
        return self.cutoff - self.maturity


def build_dataset(
    payments: Iterable[PaymentRecord],
    labels: Mapping[str, Sequence[LabelEvent]],
    *,
    cutoff: datetime,
    maturity: timedelta = MATURITY,
    since: datetime | None = None,
    include_analyst: bool = False,
) -> DatasetCut:
    """The training set as it could have been built at ``cutoff`` (ADR-051).

    Payments after ``cutoff`` are ignored (also as history). A row is a payment made at
    or before ``cutoff - maturity`` (and at or after ``since``, if given; earlier payments
    still count as history). Its label is ``effective_label`` as of ``cutoff``, from
    ``labels`` (transaction id -> events in recorded order); no label means legit.
    """
    row_cutoff = cutoff - maturity
    rows: list[LabelledRow] = []
    fraud = legit = assumed = young = 0
    for p, features in iter_features(x for x in payments if x.created_at <= cutoff):
        if p.created_at > row_cutoff:
            young += 1
            continue
        if since is not None and p.created_at < since:
            continue
        events = labels.get(p.transaction_id, ())
        label = effective_label(events, cutoff, include_analyst=include_analyst)
        if label is Label.FRAUD:
            fraud += 1
        elif label is Label.LEGIT:
            legit += 1
        else:
            assumed += 1
        rows.append(
            LabelledRow(
                features,
                label is Label.FRAUD,
                p.created_at,
                p.customer_token,
                None,
                p.device_id,
                p.amount_minor,
                p.transaction_id,
                trusted_fraud=any(
                    e.kind is OutcomeKind.CONFIRMED_FRAUD and e.available_at <= cutoff
                    for e in events
                ),
            )
        )
    return DatasetCut(cutoff, maturity, rows, fraud, legit, assumed, young)
