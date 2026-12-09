"""M11 optional identifiers: validated at the edge and in the domain (ADR-047)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from apps.api.routers.transactions import CreateTransactionRequest
from ledgerguard.domain.transactions import InvalidTransactionError, NewTransaction

BASE: dict[str, Any] = {
    "merchant_id": "m_1",
    "merchant_category": "5411",
    "customer_token": "cus_1",
    "amount_minor": 100,
    "currency": "USD",
}
EMAIL = "a" * 64


def test_identifiers_are_optional_and_old_requests_hash_as_before() -> None:
    old = CreateTransactionRequest.model_validate(BASE).to_domain()
    assert old.device_id is old.ip_address is old.email_sha256 is old.card_fingerprint is None
    # Exactly the pre-M11 canonical fields: a retry of an old request still matches.
    assert set(old.canonical_fields()) == {
        "merchant_id",
        "merchant_category",
        "customer_token",
        "amount_minor",
        "currency",
    }


def test_identifiers_are_carried_and_part_of_the_request_identity() -> None:
    req = CreateTransactionRequest.model_validate(
        {
            **BASE,
            "device_id": "dev_00000001",
            "ip_address": "2001:0db8:0000:0000:0000:0000:0000:0001",
            "email_sha256": EMAIL,
            "card_fingerprint": "fp_12345678",
        }
    ).to_domain()
    assert req.device_id == "dev_00000001"
    assert req.ip_address == "2001:db8::1"  # canonical form
    fields = req.canonical_fields()
    assert fields["device_id"] == "dev_00000001"
    assert fields["email_sha256"] == EMAIL
    other = NewTransaction(**{**BASE, "device_id": "dev_00000002"})
    assert (
        other.canonical_fields()
        != NewTransaction(**{**BASE, "device_id": "dev_00000001"}).canonical_fields()
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("device_id", "short"),  # under 8 characters
        ("device_id", "dev 0000001"),  # space
        ("device_id", "d" * 65),
        ("card_fingerprint", "4111111111111111;"),
        ("email_sha256", "someone@example.com"),  # a raw email is refused
        ("email_sha256", "A" * 64),  # upper-case hex
        ("email_sha256", "a" * 63),
        ("ip_address", "999.1.1.1"),
        ("ip_address", "localhost"),
        ("ip_address", "fe80::1%eth0"),  # zone ID: INET would drop it silently
        ("ip_address", 3325256711),  # a JSON number is not coerced into an address
        ("ip_address", True),
    ],
)
def test_bad_identifiers_are_rejected_at_the_edge(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        CreateTransactionRequest.model_validate({**BASE, field: value})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("device_id", "short"),
        ("card_fingerprint", "x"),
        ("email_sha256", "someone@example.com"),
        ("email_sha256", "A" * 64),
        ("ip_address", "not-an-ip"),
        ("ip_address", "fe80::1%eth0"),
        ("ip_address", "2001:0db8::1"),  # valid but not canonical
    ],
)
def test_the_domain_enforces_the_same_rules(field: str, value: str) -> None:
    with pytest.raises(InvalidTransactionError):
        NewTransaction(**{**BASE, field: value})
