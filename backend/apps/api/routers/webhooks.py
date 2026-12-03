"""``/v1/webhook-endpoints``: merchants register where to receive signed events (X-API-Key)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.api.deps import rate_limited_client
from apps.api.problems import URN, Problem, ProblemError
from ledgerguard.application.ports import ApiClient
from ledgerguard.application.webhooks import (
    RegisterWebhookEndpoint,
    disable_endpoint,
    list_endpoints,
)

router = APIRouter(prefix="/v1/webhook-endpoints", tags=["webhooks"])

EventType = Literal["transaction.evaluated", "transaction.decision_overridden"]


class WebhookEndpointCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=2048, description="https only; must resolve to a public address")
    events: list[EventType] = Field(min_length=1, max_length=2)


@router.post(
    "",
    status_code=201,
    responses={422: {"model": Problem, "description": "Invalid or unsafe URL"}},
)
async def create_endpoint(
    request: Request,
    body: WebhookEndpointCreate,
    client: Annotated[ApiClient, Depends(rate_limited_client)],
) -> JSONResponse:
    """The response contains the signing ``secret`` **once**. It is never shown again."""
    use_case: RegisterWebhookEndpoint | None = request.app.state.register_webhook
    if use_case is None:
        raise ProblemError(503, URN + "webhooks-not-configured", "Webhooks are not configured")
    view = await use_case(
        client,
        body.url,
        sorted(set(body.events)),
        getattr(request.state, "correlation_id", None),
    )
    return JSONResponse(view, status_code=201)


@router.get("")
async def get_endpoints(
    request: Request, client: Annotated[ApiClient, Depends(rate_limited_client)]
) -> JSONResponse:
    return JSONResponse({"items": await list_endpoints(request.app.state.uow_factory, client)})


@router.delete("/{endpoint_id}", status_code=204, responses={404: {"model": Problem}})
async def delete_endpoint(
    request: Request,
    endpoint_id: UUID,
    client: Annotated[ApiClient, Depends(rate_limited_client)],
) -> Response:
    """Disables the endpoint (kept for the delivery log); pending retries stop."""
    await disable_endpoint(
        request.app.state.uow_factory,
        client,
        endpoint_id,
        getattr(request.state, "correlation_id", None),
    )
    return Response(status_code=204)
