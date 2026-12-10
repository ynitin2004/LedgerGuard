"""Read-only console views (JWT: analyst or admin): ``/v1/overview``, ``/v1/risk/config``,
and since M14 ``/v1/analysts`` (assignee picker) and ``/v1/models`` (Models page)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from apps.api.deps import require_roles
from apps.api.problems import Problem
from ledgerguard.application.analyst import analyst_view, list_analysts
from ledgerguard.application.model_metrics import models_page
from ledgerguard.application.overview import GetOverview, GetRiskConfig
from ledgerguard.application.ports import Principal

router = APIRouter(tags=["overview"])
analyst_or_admin = require_roles("analyst", "admin")

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": Problem, "description": "Missing or invalid analyst token"},
    403: {"model": Problem, "description": "Role not allowed"},
}


@router.get("/v1/overview", responses=_ERRORS)
async def overview(
    request: Request,
    principal: Annotated[Principal, Depends(analyst_or_admin)],
    hours: Annotated[int, Query(ge=1, le=168, description="window, 1 h to 7 days")] = 24,
) -> JSONResponse:
    """Decision mix, hourly series, top reasons, case backlog and analyst actions for the
    caller's tenant (admin: all tenants, plus LLM spend vs budget)."""
    use_case: GetOverview = request.app.state.get_overview
    return JSONResponse(await use_case(principal, hours))


@router.get("/v1/risk/config", responses={**_ERRORS, 503: {"model": Problem}})
async def risk_config(
    request: Request, principal: Annotated[Principal, Depends(analyst_or_admin)]
) -> JSONResponse:
    """The rules, thresholds and model the engine serves right now (read-only)."""
    use_case: GetRiskConfig = request.app.state.get_risk_config
    return JSONResponse(await use_case())


@router.get("/v1/analysts", responses=_ERRORS)
async def analysts(
    request: Request, principal: Annotated[Principal, Depends(analyst_or_admin)]
) -> JSONResponse:
    """Analysts of the caller's tenant who have signed in to the console (admin: every
    tenant's, each with ``tenant_id``). An assignment to anyone else is refused (M14)."""
    rows = await list_analysts(request.app.state.uow_factory, principal)
    return JSONResponse({"items": [analyst_view(a) for a in rows]})


@router.get("/v1/models", responses={**_ERRORS, 404: {"model": Problem}})
async def models(
    request: Request,
    principal: Annotated[Principal, Depends(analyst_or_admin)],
    client_id: UUID | None = None,
    runs: Annotated[int, Query(ge=1, le=50)] = 5,
) -> JSONResponse:
    """Registered models with their training-time metrics, and the weekly metrics runs
    (M13) of one API client of the caller's tenant, newest run first (M14)."""
    page = await models_page(
        request.app.state.uow_factory, principal, client_id=client_id, runs=runs
    )
    return JSONResponse(page)
