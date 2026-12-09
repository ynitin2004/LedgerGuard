"""``/v1/admin``: API clients and model activation (JWT: admin only). Every change is audited."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.api.deps import require_roles
from apps.api.problems import URN, Problem, ProblemError
from ledgerguard.application.analyst import (
    activate_model,
    list_clients,
    list_models,
    set_client_status,
)
from ledgerguard.application.api_clients import register_api_client
from ledgerguard.application.ports import ApiClient, ModelNotServableError, Principal

router = APIRouter(prefix="/v1/admin", tags=["admin"])
admin_only = require_roles("admin")


class ClientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    tenant_id: UUID | None = None


def client_view(c: ApiClient) -> dict[str, str]:
    return {"id": str(c.id), "tenant_id": str(c.tenant_id), "name": c.name, "status": c.status}


@router.post("/api-clients", status_code=201)
async def create_client(
    request: Request, body: ClientCreate, principal: Annotated[Principal, Depends(admin_only)]
) -> JSONResponse:
    """Returns the ``api_key`` once; only its hash is stored."""
    issued = await register_api_client(
        request.app.state.uow_factory, name=body.name, tenant_id=body.tenant_id
    )
    return JSONResponse(client_view(issued.client) | {"api_key": issued.raw_key}, status_code=201)


@router.get("/api-clients")
async def get_clients(
    request: Request, principal: Annotated[Principal, Depends(admin_only)]
) -> JSONResponse:
    clients = await list_clients(request.app.state.uow_factory)
    return JSONResponse({"items": [client_view(c) for c in clients]})


@router.post("/api-clients/{client_id}/revoke", responses={404: {"model": Problem}})
async def revoke_client(
    request: Request, client_id: UUID, principal: Annotated[Principal, Depends(admin_only)]
) -> JSONResponse:
    """Takes effect within the API-key cache TTL (default 10 s, ADR-024)."""
    found = await set_client_status(
        request.app.state.uow_factory,
        principal,
        client_id,
        "revoked",
        getattr(request.state, "correlation_id", None),
    )
    if not found:
        raise ProblemError(404, URN + "not-found", "API client not found")
    return JSONResponse({"id": str(client_id), "status": "revoked"})


@router.get("/models")
async def get_models(
    request: Request, principal: Annotated[Principal, Depends(admin_only)]
) -> JSONResponse:
    models = await list_models(request.app.state.uow_factory)
    return JSONResponse(
        {
            "items": [
                {
                    "model_version": m.model_version,
                    "algo": m.algo,
                    "trained_at": m.trained_at.isoformat(),
                    "active": m.active,
                    "shadow": m.shadow,
                    "activated_at": m.activated_at.isoformat() if m.activated_at else None,
                    "pr_auc": (m.metrics.get("model") or {}).get("pr_auc"),
                }
                for m in models
            ]
        }
    )


@router.post(
    "/models/{version}/activate",
    responses={
        404: {"model": Problem},
        409: {"model": Problem, "description": "A tree model cannot decide (shadow only)"},
    },
)
async def activate(
    request: Request, version: str, principal: Annotated[Principal, Depends(admin_only)]
) -> JSONResponse:
    """New decisions use it after API processes restart (one policy per process, ADR-020)."""
    try:
        ok = await activate_model(
            request.app.state.uow_factory,
            principal,
            version,
            getattr(request.state, "correlation_id", None),
        )
    except ModelNotServableError as exc:
        raise ProblemError(
            409, URN + "model-not-servable", "Model cannot decide payments", str(exc)
        ) from exc
    if not ok:
        raise ProblemError(404, URN + "not-found", "Model version not registered")
    return JSONResponse(
        {"model_version": version, "active": True, "takes_effect": "on API restart"}
    )
