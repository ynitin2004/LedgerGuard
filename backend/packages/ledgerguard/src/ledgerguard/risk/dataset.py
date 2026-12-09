"""Turn a chronological transaction stream into (features, label) rows.

Each row's features come from ``compute_features`` with only the customer's strictly
earlier transactions as history, the device's strictly earlier transactions (any
customer) as device history, and velocity from ``velocity_from_history``: the same
definitions the hot path computes. Two differences: the hot path caps history at its
newest 1,000 (customer) and 500 (device) rows, and it cannot see payments committed at
the same moment as its own; neither occurs in the synthetic data (busiest device: 250).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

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


@dataclass(frozen=True, slots=True)
class LabelledRow:
    features: FeatureSnapshot
    is_fraud: bool
    created_at: datetime
    customer_token: str
    pattern: str | None = None
    device_id: str | None = None
    amount_minor: int = 0


def build_rows(txns: Iterable[SyntheticTxn]) -> list[LabelledRow]:
    histories: dict[str, list[HistoryItem]] = {}
    device_histories: dict[str, list[DeviceHistoryItem]] = {}
    rows: list[LabelledRow] = []
    for t in sorted(txns, key=lambda x: x.created_at):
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
        features = compute_features(
            attempt, prior, t.created_at, velocity_from_history(prior, t.created_at), device_prior
        )
        rows.append(
            LabelledRow(
                features,
                t.is_fraud,
                t.created_at,
                t.customer_token,
                t.pattern,
                t.device_id,
                t.amount_minor,
            )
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
    return rows
