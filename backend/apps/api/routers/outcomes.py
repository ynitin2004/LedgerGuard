"""``/v1/outcomes``: HTTP <-> use case translation only (docs/API_SPEC.md, M13)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from apps.api.deps import get_record_outcome, rate_limited_client
from apps.api.problems import Problem
from ledgerguard.application.outcomes import OUTCOME_KEY_PREFIX, RecordOutcome
from ledgerguard.application.ports import ApiClient
from ledgerguard.domain.labels import OutcomeKind

router = APIRouter(prefix="/v1/outcomes", tags=["outcomes"])

# Stored with a prefix in the same 255-character column as payment keys.
_KEY_PATTERN = rf"^[\x21-\x7E]{{1,{255 - len(OUTCOME_KEY_PREFIX)}}}$"


class RecordOutcomeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: UUID
    kind: Literal["chargeback", "confirmed_fraud", "confirmed_legit", "refund", "dispute_opened"]
    occurred_at: AwareDatetime = Field(
        description="When it happened (with a time zone); not before the payment, not future"
    )
    reference: str = Field(
        pattern=r"^[\x21-\x7E]{1,128}$",
        description="The merchant's own ID for this outcome (e.g. the chargeback ID); "
        "unique per merchant",
    )


class OutcomeResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    kind: str
    label: Literal["fraud", "legit"] | None = Field(
        description="Implied by the kind; none for a refund or an open dispute"
    )
    reference: str
    occurred_at: datetime
    available_at: datetime = Field(description="When the platform learned it (server time)")


_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": Problem, "description": "Missing or invalid API key"},
    404: {"model": Problem, "description": "Transaction not found for this client"},
    409: {
        "model": Problem,
        "description": "Idempotency-Key reused with a different body, or the reference "
        "was already reported",
    },
    422: {"model": Problem, "description": "Validation failed (e.g. occurred_at in the future)"},
    429: {"model": Problem, "description": "Per-client rate limit exceeded"},
}


@router.post("", status_code=201, response_model=OutcomeResponse, responses=_ERRORS)
async def record_outcome(
    body: RecordOutcomeRequest,
    request: Request,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            pattern=_KEY_PATTERN,
            description="Retries with the same key and body return the original response",
        ),
    ],
    client: Annotated[ApiClient, Depends(rate_limited_client)],
    record: Annotated[RecordOutcome, Depends(get_record_outcome)],
) -> JSONResponse:
    """Report a chargeback, a confirmed fraud or legitimate payment, a refund or a dispute."""
    result = await record(
        client=client,
        idempotency_key=idempotency_key,
        transaction_id=body.transaction_id,
        kind=OutcomeKind(body.kind),
        occurred_at=body.occurred_at,
        reference=body.reference,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    headers = {"Idempotent-Replayed": "true"} if result.replayed else None
    return JSONResponse(result.body, status_code=result.status_code, headers=headers)
