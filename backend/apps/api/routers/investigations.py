"""``/v1/investigations``: the analyst case queue (JWT: analyst or admin, tenant-scoped)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.api.deps import require_roles
from apps.api.problems import Problem
from ledgerguard.application.analyst import ApplyCaseAction, GetCase, GetRelated, ListCases
from ledgerguard.application.ports import CaseFilters, Principal

router = APIRouter(prefix="/v1/investigations", tags=["investigations"])
analyst_or_admin = require_roles("analyst", "admin")

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": Problem, "description": "Missing or invalid analyst token"},
    403: {"model": Problem, "description": "Role not allowed"},
}


class CaseActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["assign", "approve", "decline", "escalate", "note"]
    note: str | None = Field(default=None, max_length=2000)
    assignee: str | None = Field(
        default=None, max_length=128, description="assign only; default: you"
    )


@router.get("", responses={**_ERRORS, 400: {"model": Problem, "description": "Bad cursor"}})
async def list_cases(
    request: Request,
    principal: Annotated[Principal, Depends(analyst_or_admin)],
    status: Annotated[
        Literal["open", "summarizing", "summarized", "needs_review", "escalated", "closed"] | None,
        Query(),
    ] = None,
    priority: Annotated[int | None, Query(ge=1, le=2)] = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    current_decision: Annotated[
        Literal["approve", "review", "decline"] | None,
        Query(description="latest decision, overrides included (M14)"),
    ] = None,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> JSONResponse:
    """Queue order: priority (1 = declines) then oldest first. Pass ``next_cursor`` back to page."""
    use_case: ListCases = request.app.state.list_cases
    items, next_cursor = await use_case(
        principal,
        CaseFilters(status, priority, created_from, created_to, current_decision),
        cursor,
        limit,
    )
    return JSONResponse({"items": items, "next_cursor": next_cursor})


@router.get("/{case_id}", responses={**_ERRORS, 404: {"model": Problem}})
async def get_case(
    request: Request, case_id: UUID, principal: Annotated[Principal, Depends(analyst_or_admin)]
) -> JSONResponse:
    use_case: GetCase = request.app.state.get_case
    return JSONResponse(await use_case(principal, case_id))


@router.get("/{case_id}/related", responses={**_ERRORS, 404: {"model": Problem}})
async def get_related(
    request: Request, case_id: UUID, principal: Annotated[Principal, Depends(analyst_or_admin)]
) -> JSONResponse:
    """Customers linked to the case through shared devices: two hops, one API client, 30 days."""
    use_case: GetRelated = request.app.state.get_related
    return JSONResponse(await use_case(principal, case_id))


@router.post(
    "/{case_id}/actions",
    responses={
        **_ERRORS,
        404: {"model": Problem},
        403: {"model": Problem, "description": "Escalated case: not the assignee or admin"},
        409: {"model": Problem, "description": "Not allowed in this state"},
        422: {"model": Problem, "description": "Assignee is not an analyst of this tenant"},
    },
)
async def act_on_case(
    request: Request,
    case_id: UUID,
    body: CaseActionRequest,
    principal: Annotated[Principal, Depends(analyst_or_admin)],
) -> JSONResponse:
    """Every action is audited. approve/decline close the case and record an override decision."""
    use_case: ApplyCaseAction = request.app.state.apply_case_action
    view = await use_case(
        principal,
        case_id,
        action=body.action,
        note=body.note,
        assignee=body.assignee,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    return JSONResponse(view)
