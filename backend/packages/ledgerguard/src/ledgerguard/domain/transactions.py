"""Transaction entity and its invariants."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

# Postgres BIGINT upper bound: amounts are stored as amount_minor BIGINT.
MAX_AMOUNT_MINOR = 2**63 - 1

_CURRENCY = re.compile(r"[A-Z]{3}")
_MCC = re.compile(r"[0-9]{4}")
_TOKEN = re.compile(r"[A-Za-z0-9_\-]{1,64}")
# M11 identifiers (ADR-047): opaque tokens, never raw personal data.
_IDENTIFIER = re.compile(r"[A-Za-z0-9_\-]{8,64}")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


class TransactionStatus(StrEnum):
    """Lifecycle (plan A5). ``decision`` is a separate concept, filled in M2."""

    CREATED = "created"
    EVALUATED = "evaluated"
    SETTLED_SIM = "settled_sim"
    FAILED_SIM = "failed_sim"


class Decision(StrEnum):
    APPROVE = "approve"
    DECLINE = "decline"
    REVIEW = "review"


class InvalidTransactionError(ValueError):
    """A transaction violates a domain invariant."""


def canonical_ip(value: str) -> str:
    """The canonical text of an IPv4 or IPv6 address (no zone/scope ID: INET drops it)."""
    try:
        parsed = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ValueError("ip_address must be an IPv4 or IPv6 address") from exc
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.scope_id is not None:
        raise ValueError("ip_address must not carry a zone (scope) ID")
    return str(parsed)


@dataclass(frozen=True, slots=True)
class NewTransaction:
    """A payment as submitted by an API client, already normalised (currency upper-case)."""

    merchant_id: str
    merchant_category: str
    customer_token: str
    amount_minor: int
    currency: str
    # Optional synthetic identifiers (M11, ADR-047). None = not sent by the client.
    device_id: str | None = None
    ip_address: str | None = None
    email_sha256: str | None = None
    card_fingerprint: str | None = None

    def __post_init__(self) -> None:
        # bool is an int subclass; True must not become a 1-cent payment.
        if isinstance(self.amount_minor, bool) or not isinstance(self.amount_minor, int):
            raise InvalidTransactionError("amount_minor must be an integer")
        if not 0 < self.amount_minor <= MAX_AMOUNT_MINOR:
            raise InvalidTransactionError("amount_minor must be between 1 and 2^63-1")
        if not _CURRENCY.fullmatch(self.currency):
            raise InvalidTransactionError("currency must be 3 upper-case letters (ISO 4217)")
        if not _MCC.fullmatch(self.merchant_category):
            raise InvalidTransactionError("merchant_category must be a 4-digit MCC")
        for name in ("merchant_id", "customer_token"):
            if not _TOKEN.fullmatch(getattr(self, name)):
                raise InvalidTransactionError(f"{name} must match [A-Za-z0-9_-]{{1,64}}")
        for name in ("device_id", "card_fingerprint"):
            value = getattr(self, name)
            if value is not None and not _IDENTIFIER.fullmatch(value):
                raise InvalidTransactionError(f"{name} must match [A-Za-z0-9_-]{{8,64}}")
        if self.email_sha256 is not None and not _SHA256_HEX.fullmatch(self.email_sha256):
            raise InvalidTransactionError("email_sha256 must be 64 lower-case hex characters")
        if self.ip_address is not None:
            try:
                canonical = canonical_ip(self.ip_address)
            except ValueError as exc:
                raise InvalidTransactionError(str(exc)) from exc
            if canonical != self.ip_address:
                raise InvalidTransactionError("ip_address must be in canonical form")

    def canonical_fields(self) -> dict[str, object]:
        """The fields that define request identity for idempotency hashing."""
        return {
            "merchant_id": self.merchant_id,
            "merchant_category": self.merchant_category,
            "customer_token": self.customer_token,
            "amount_minor": self.amount_minor,
            "currency": self.currency,
            # Only when sent: a pre-M11 request keeps the hash it had (idempotent retries).
            **{
                name: value
                for name, value in (
                    ("device_id", self.device_id),
                    ("ip_address", self.ip_address),
                    ("email_sha256", self.email_sha256),
                    ("card_fingerprint", self.card_fingerprint),
                )
                if value is not None
            },
        }


@dataclass(frozen=True, slots=True)
class Transaction:
    id: UUID
    client_id: UUID
    merchant_id: str
    merchant_category: str
    customer_token: str
    amount_minor: int
    currency: str
    status: TransactionStatus
    created_at: datetime
    correlation_id: str | None = None
    # Risk outcome and the versions that produced it: filled from M2.
    decision: Decision | None = None
    risk_score: Decimal | None = None
    policy_version: str | None = None
    rules_version: str | None = None
    model_version: str | None = None
    device_id: str | None = None
    ip_address: str | None = None
    email_sha256: str | None = None
    card_fingerprint: str | None = None
