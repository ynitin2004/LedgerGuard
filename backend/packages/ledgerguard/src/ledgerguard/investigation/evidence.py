"""Build the evidence pack: small, factual, every item with a stable ID (plan A11).

IDs the model may cite:
- ``<risk_decision_id>:<RULE>``      a rule that fired (same refs as risk_decisions.evidence_refs)
- ``<risk_decision_id>:SCORES``      model score, combined score, decision
- ``<risk_decision_id>:FEATURES``    the feature snapshot the decision used
- ``<risk_decision_id>:DEVICE``      the payment's device and the other customers on it (M11)
- ``txn:<uuid>``                     the payment itself, or an earlier one by the customer
- ``merchant:<merchant_id>:<hash>``  this client's stats for the merchant (hash of the stats)
- ``kb:<chunk_id>``                  a fraud-handbook excerpt retrieved for the case (M8)

Values are copied from the database; nothing here is free text written by end users
beyond identifiers that the API restricts to ``[A-Za-z0-9_-]``. Handbook excerpts are
repository-controlled text (the corpus), truncated to keep the prompt small.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class PaymentFacts:
    transaction_id: str
    merchant_id: str
    merchant_category: str
    amount_minor: int
    currency: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class DecisionFacts:
    risk_decision_id: str
    decision: str
    score: str
    model_score: str
    reason_codes: list[str]
    feature_snapshot: dict[str, Any]
    policy_version: str


@dataclass(frozen=True, slots=True)
class PriorPayment:
    transaction_id: str
    created_at: datetime
    amount_minor: int
    currency: str
    merchant_id: str
    merchant_category: str
    status: str


@dataclass(frozen=True, slots=True)
class PolicyExcerpt:
    chunk_id: str
    text: str


POLICY_EXCERPT_CHARS = 400


def policy_query(decision: DecisionFacts) -> str:
    """Retrieval query for the handbook: the rules that fired and the decision."""
    return " ".join([*decision.reason_codes, decision.decision])


@dataclass(frozen=True, slots=True)
class MerchantStats:
    merchant_id: str
    client_payments_30d: int
    median_amount_minor: int | None
    customer_payments_30d: int


# Other customers listed on a device_link item. The counts come from the device's newest
# 500 earlier payments (DEVICE_EVIDENCE_ROWS), so a busier device is undercounted.
MAX_LINKED_CUSTOMERS = 10


@dataclass(frozen=True, slots=True)
class DeviceLink:
    """The payment's device in the same API client, over the 30 days before the payment."""

    device_id: str
    customers_30d: int  # distinct customers, the payer included
    payments_30d: int  # earlier payments on the device, any customer
    failed_24h: int  # earlier failed payments on the device in 24 hours, any customer
    other_customers: list[str]  # most recent first, capped at MAX_LINKED_CUSTOMERS


def _round(value: Any) -> Any:
    return round(value, 3) if isinstance(value, float) else value


def build_evidence(
    payment: PaymentFacts,
    decision: DecisionFacts,
    prior: list[PriorPayment],
    merchant: MerchantStats,
    policy: list[PolicyExcerpt] | None = None,
    device: DeviceLink | None = None,
) -> list[dict[str, Any]]:
    d = decision.risk_decision_id
    items: list[dict[str, Any]] = [
        {
            "id": f"txn:{payment.transaction_id}",
            "kind": "payment",
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
            "merchant": payment.merchant_id,
            "mcc": payment.merchant_category,
        },
        {
            "id": f"{d}:SCORES",
            "kind": "scores",
            "decision": decision.decision,
            "combined_score": decision.score,
            "model_score": decision.model_score,
        },
        {
            "id": f"{d}:FEATURES",
            "kind": "features",
            **{k: _round(v) for k, v in sorted(decision.feature_snapshot.items())},
        },
    ]
    items += [
        {"id": f"{d}:{code}", "kind": "rule_hit", "rule": code} for code in decision.reason_codes
    ]
    for p in prior:
        items.append(
            {
                "id": f"txn:{p.transaction_id}",
                "kind": "prior_payment",
                "minutes_before": int((payment.created_at - p.created_at).total_seconds() // 60),
                "amount_minor": p.amount_minor,
                "currency": p.currency,
                "merchant": p.merchant_id,
                "mcc": p.merchant_category,
                "status": p.status,
            }
        )
    if device is not None:
        items.append(
            {
                "id": f"{d}:DEVICE",
                "kind": "device_link",
                "device_id": device.device_id,
                "customers_30d": device.customers_30d,
                "payments_30d": device.payments_30d,
                "failed_24h": device.failed_24h,
                "other_customers": device.other_customers[:MAX_LINKED_CUSTOMERS],
            }
        )
    stats = {
        "client_payments_30d": merchant.client_payments_30d,
        "median_amount_minor": merchant.median_amount_minor,
        "customer_payments_30d": merchant.customer_payments_30d,
    }
    digest = hashlib.sha256(json.dumps(stats, sort_keys=True).encode()).hexdigest()[:8]
    items.append(
        {"id": f"merchant:{merchant.merchant_id}:{digest}", "kind": "merchant_stats", **stats}
    )
    items += [
        {"id": f"kb:{p.chunk_id}", "kind": "policy", "text": p.text[:POLICY_EXCERPT_CHARS]}
        for p in policy or []
    ]
    return items


def evidence_ids(evidence: list[dict[str, Any]]) -> list[str]:
    return [str(item["id"]) for item in evidence]
