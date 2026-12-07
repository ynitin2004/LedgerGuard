"""``/v1/overview`` and ``/v1/risk/config``: read-only dashboard views (JWT: analyst or admin)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from apps.api.deps import require_roles
from apps.api.problems import Problem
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
