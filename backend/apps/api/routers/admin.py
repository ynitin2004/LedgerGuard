"""``/v1/admin``: API clients, model activation and model metrics (JWT: admin only).

Every change is audited."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.api.deps import require_roles
from apps.api.problems import URN, Problem, ProblemError
from ledgerguard.application.analyst import (
    activate_model,
    list_clients,
    list_models,
    rollback_model,
    set_client_status,
)
from ledgerguard.application.api_clients import register_api_client
from ledgerguard.application.model_metrics import metrics_history, runs_view
from ledgerguard.application.ports import (
    ApiClient,
    ModelNotServableError,
    Principal,
)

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


@router.get("/model-metrics")
async def get_model_metrics(
    request: Request,
    principal: Annotated[Principal, Depends(admin_only)],
    client_id: UUID,
    runs: Annotated[int, Query(ge=1, le=50)] = 5,
) -> JSONResponse:
    """Weekly metrics of the active and shadow models from the newest ``runs`` runs of
    ``scripts/model_metrics.py`` for one client, newest run first (M13, ADR-051)."""
    rows = await metrics_history(request.app.state.uow_factory, client_id, runs=runs)
    return JSONResponse({"items": runs_view(rows)})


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
    """Every API process decides with it within ``model_refresh_s`` (M12, no restart)."""
    try:
        ok = await activate_model(
            request.app.state.uow_factory,
            f"user:{principal.user_id}",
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
        {"model_version": version, "active": True, "takes_effect": _takes_effect(request)}
    )


@router.post(
    "/models/rollback",
    responses={404: {"model": Problem, "description": "No earlier active version"}},
)
async def rollback(
    request: Request, principal: Annotated[Principal, Depends(admin_only)]
) -> JSONResponse:
    """Reactivate the most recently active other version (M12). Audited."""
    target = await rollback_model(
        request.app.state.uow_factory,
        f"user:{principal.user_id}",
        getattr(request.state, "correlation_id", None),
    )
    if target is None:
        raise ProblemError(404, URN + "not-found", "No earlier active model version")
    return JSONResponse(
        {"model_version": target, "active": True, "takes_effect": _takes_effect(request)}
    )


def _takes_effect(request: Request) -> str:
    interval: float = request.app.state.settings.model_refresh_s
    return f"within {interval:g} s" if interval > 0 else "on API restart"
