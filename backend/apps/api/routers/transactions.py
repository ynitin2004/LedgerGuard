"""``/v1/transactions``: HTTP <-> use case translation only (docs/API_SPEC.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.api.deps import (
    get_create_transaction,
    get_get_transaction,
    get_list_decisions,
    rate_limited_client,
)
from apps.api.problems import Problem
from ledgerguard.application.ports import ApiClient
from ledgerguard.application.transactions import CreateTransaction, GetTransaction, ListDecisions
from ledgerguard.domain.transactions import MAX_AMOUNT_MINOR, NewTransaction, canonical_ip

router = APIRouter(prefix="/v1/transactions", tags=["transactions"])

_TOKEN = r"^[A-Za-z0-9_\-]{1,64}$"  # noqa: S105 - a regex, not a secret
_IDENTIFIER = r"^[A-Za-z0-9_\-]{8,64}$"
# Printable ASCII without spaces; long enough for UUIDs and composite client keys.
IDEMPOTENCY_KEY_PATTERN = r"^[\x21-\x7E]{1,255}$"


class CreateTransactionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merchant_id: str = Field(pattern=_TOKEN)
    merchant_category: str = Field(pattern=r"^[0-9]{4}$", description="ISO 18245 MCC")
    customer_token: str = Field(pattern=_TOKEN, description="Opaque token, never a PAN")
    # strict: money is never accepted as a float (or a numeric string).
    amount_minor: int = Field(strict=True, gt=0, le=MAX_AMOUNT_MINOR)
    currency: str = Field(min_length=3, max_length=3, description="ISO 4217, any case")
    # Optional synthetic identifiers (M11, ADR-047). Opaque tokens; never raw personal data.
    device_id: str | None = Field(
        default=None, pattern=_IDENTIFIER, description="Opaque device token"
    )
    # A JSON string only (no int/bool coercion); stored and hashed in canonical form.
    ip_address: str | None = Field(
        default=None, max_length=64, description="IPv4 or IPv6 address, no zone ID"
    )
    email_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
        description="SHA-256 of the normalised email, lower-case hex; a raw email is rejected",
    )
    card_fingerprint: str | None = Field(
        default=None, pattern=_IDENTIFIER, description="Opaque card fingerprint, never a PAN"
    )

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        if not value.isascii() or not value.isalpha():
            raise ValueError("currency must be 3 letters")
        return value.upper()

    @field_validator("ip_address")
    @classmethod
    def _canonical_ip(cls, value: str | None) -> str | None:
        return None if value is None else canonical_ip(value)

    def to_domain(self) -> NewTransaction:
        return NewTransaction(
            merchant_id=self.merchant_id,
            merchant_category=self.merchant_category,
            customer_token=self.customer_token,
            amount_minor=self.amount_minor,
            currency=self.currency,
            device_id=self.device_id,
            ip_address=self.ip_address,
            email_sha256=self.email_sha256,
            card_fingerprint=self.card_fingerprint,
        )


class TransactionResponse(BaseModel):
    id: UUID
    status: Literal["created", "evaluated", "settled_sim", "failed_sim"]
    merchant_id: str
    merchant_category: str
    customer_token: str
    amount_minor: int
    currency: str
    decision: Literal["approve", "decline", "review"] | None
    risk_score: str | None = Field(description="Combined score, exact 5-decimal string")
    reason_codes: list[str]
    policy_version: str | None
    created_at: datetime
    # Present when the client sent them (M11); absent in responses stored before M11.
    device_id: str | None = None
    ip_address: str | None = None
    email_sha256: str | None = None
    card_fingerprint: str | None = None


class DecisionResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    decision: Literal["approve", "decline", "review"]
    score: str
    model_score: str
    reason_codes: list[str]
    rules_version: str
    model_version: str
    thresholds_version: str
    policy_version: str
    feature_snapshot: dict[str, float]
    evidence_refs: list[str]
    created_at: datetime


_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": Problem, "description": "Missing or invalid API key"},
    422: {"model": Problem, "description": "Validation failed"},
    429: {"model": Problem, "description": "Per-client rate limit exceeded"},
}


@router.post(
    "",
    status_code=201,
    response_model=TransactionResponse,
    responses={
        **_ERRORS,
        409: {"model": Problem, "description": "Idempotency-Key reused with a different body"},
        503: {"model": Problem, "description": "Risk engine unavailable (e.g. no active model)"},
    },
)
async def create_transaction(
    body: CreateTransactionRequest,
    request: Request,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            pattern=IDEMPOTENCY_KEY_PATTERN,
            description="Client-chosen unique key; retries with the same key and body "
            "return the original response for 24 h.",
        ),
    ],
    client: Annotated[ApiClient, Depends(rate_limited_client)],
    create: Annotated[CreateTransaction, Depends(get_create_transaction)],
) -> JSONResponse:
    result = await create(
        client=client,
        idempotency_key=idempotency_key,
        new=body.to_domain(),
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    headers = {"Idempotent-Replayed": "true"} if result.replayed else None
    return JSONResponse(result.body, status_code=result.status_code, headers=headers)


@router.get(
    "/{transaction_id}",
    response_model=TransactionResponse,
    responses={**_ERRORS, 404: {"model": Problem, "description": "Not found for this client"}},
)
async def get_transaction(
    transaction_id: UUID,
    client: Annotated[ApiClient, Depends(rate_limited_client)],
    get: Annotated[GetTransaction, Depends(get_get_transaction)],
) -> JSONResponse:
    return JSONResponse(await get(client=client, transaction_id=transaction_id))


@router.get(
    "/{transaction_id}/decisions",
    response_model=list[DecisionResponse],
    responses={**_ERRORS, 404: {"model": Problem, "description": "Not found for this client"}},
)
async def list_decisions(
    transaction_id: UUID,
    client: Annotated[ApiClient, Depends(rate_limited_client)],
    list_for: Annotated[ListDecisions, Depends(get_list_decisions)],
) -> JSONResponse:
    """Decision history, oldest first, with versions, reason codes and feature snapshots."""
    return JSONResponse(await list_for(client=client, transaction_id=transaction_id))
