"""``/v1/demo``: the console's switch for the demo merchant (ADR-055).

Only for the demo tenant's analysts and for admins; everyone else gets 404, as if the
endpoint did not exist. Starting, stopping or attacking changes no financial state: the
demo merchant sends its payments through ``POST /v1/transactions`` like any merchant.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from apps.api.deps import require_roles
from apps.api.problems import URN, Problem, ProblemError
from ledgerguard.application.demo import (
    ATTACK_COOLDOWN_S,
    MAX_RUN_MINUTES,
    AttackCoolingDownError,
    AttackKind,
    DemoControl,
    DemoStatus,
)
from ledgerguard.application.ports import Principal

log = structlog.get_logger()
router = APIRouter(prefix="/v1/demo", tags=["demo"])
analyst_or_admin = require_roles("analyst", "admin")

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": Problem, "description": "Missing or invalid analyst token"},
    404: {"model": Problem, "description": "No demo merchant for this user"},
}


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minutes: int = Field(default=15, ge=1, le=MAX_RUN_MINUTES)


class AttackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: AttackKind


def _control(request: Request, principal: Principal) -> DemoControl:
    control: DemoControl | None = getattr(request.app.state, "demo_control", None)
    demo_tenant = request.app.state.settings.demo_tenant_id
    allowed = principal.role == "admin" or (
        demo_tenant is not None and principal.tenant_id == demo_tenant
    )
    if control is None or not allowed:
        raise ProblemError(404, URN + "not-found", "No demo merchant for this user")
    return control


def _view(status: DemoStatus) -> dict[str, Any]:
    return asdict(status)


@router.get("", responses=_ERRORS)
async def demo_status(
    request: Request, principal: Annotated[Principal, Depends(analyst_or_admin)]
) -> dict[str, Any]:
    return _view(await _control(request, principal).status())


@router.post("/start", responses=_ERRORS)
async def demo_start(
    request: Request,
    body: StartRequest,
    principal: Annotated[Principal, Depends(analyst_or_admin)],
) -> dict[str, Any]:
    status = await _control(request, principal).start(body.minutes, principal.user_id)
    log.info("demo.start", minutes=body.minutes, user_id=principal.user_id)
    return _view(status)


@router.post("/stop", responses=_ERRORS)
async def demo_stop(
    request: Request, principal: Annotated[Principal, Depends(analyst_or_admin)]
) -> dict[str, Any]:
    status = await _control(request, principal).stop(principal.user_id)
    log.info("demo.stop", user_id=principal.user_id)
    return _view(status)


@router.post(
    "/attacks",
    status_code=202,
    responses={
        **_ERRORS,
        409: {"model": Problem, "description": f"Attacks are {ATTACK_COOLDOWN_S} s apart"},
        503: {"model": Problem, "description": "The demo merchant is not running"},
    },
)
async def demo_attack(
    request: Request,
    body: AttackRequest,
    principal: Annotated[Principal, Depends(analyst_or_admin)],
) -> dict[str, Any]:
    control = _control(request, principal)
    if not (await control.status()).simulator_online:
        raise ProblemError(
            503,
            URN + "demo-offline",
            "The demo merchant is not running",
            detail="Start it with ./scripts/dev.ps1 demo-merchant.",
        )
    try:
        status = await control.request_attack(body.kind, principal.user_id)
    except AttackCoolingDownError as exc:
        raise ProblemError(
            409,
            URN + "demo-cooldown",
            "Wait before the next attack",
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_s)},
        ) from exc
    log.info("demo.attack", kind=body.kind, user_id=principal.user_id)
    return _view(status)
