"""Webhooks (M5): endpoint registration, fan-out from events, signed delivery with retries.

Flow: ``transaction.*`` event -> ``WebhookFanout`` (inbox consumer) creates attempt 1 for
every active endpoint of that client subscribed to the event type -> ``WebhookSender``
leases due attempts, re-checks the URL (SSRF), POSTs the signed body without following
redirects, and records the result. A failure schedules the next attempt per
``RETRY_SCHEDULE_S`` (10 s, 1 min, 5 min, 30 min); after attempt 5 the delivery is
``dead``. Receivers deduplicate by the ``LedgerGuard-Event-Id`` header.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel

from ledgerguard.application.ports import (
    ApiClient,
    AuditEvent,
    DueDelivery,
    UnitOfWork,
    UnitOfWorkFactory,
    WebhookEndpoint,
)
from ledgerguard.domain.webhooks import SIGNATURE_HEADER, derive_secret, retry_delay_s, sign
from ledgerguard.events.schemas import Envelope
from ledgerguard.observability.logging import get_logger
from ledgerguard.observability.metrics import webhook_attempts_total

log = get_logger(__name__)

EVENT_TYPES = ("transaction.evaluated", "transaction.decision_overridden")
UrlChecker = Callable[[str], str]  # raises UnsafeUrlError


def endpoint_view(e: WebhookEndpoint) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "url": e.url,
        "events": e.events,
        "status": e.status,
        "created_at": e.created_at.isoformat(),
    }


class WebhookEndpointNotFoundError(Exception):
    """No such endpoint for this client."""


class RegisterWebhookEndpoint:
    def __init__(
        self, uow_factory: UnitOfWorkFactory, master_key: str, check_url: UrlChecker
    ) -> None:
        self._uow_factory = uow_factory
        self._master_key = master_key
        self._check_url = check_url

    async def __call__(
        self, client: ApiClient, url: str, events: list[str], correlation_id: str | None
    ) -> dict[str, Any]:
        self._check_url(url)
        async with self._uow_factory() as uow:
            endpoint = await uow.webhooks.create_endpoint(
                client_id=client.id, url=url, events=events
            )
            await uow.audit.add(
                AuditEvent(
                    f"api_client:{client.id}",
                    "webhook_endpoint.create",
                    "webhook_endpoint",
                    str(endpoint.id),
                    correlation_id,
                    {"url": url, "events": events},
                )
            )
            await uow.commit()
        # Shown once: derived from the master key, never stored.
        return endpoint_view(endpoint) | {
            "secret": derive_secret(self._master_key, str(endpoint.id))
        }


async def list_endpoints(uow_factory: UnitOfWorkFactory, client: ApiClient) -> list[dict[str, Any]]:
    async with uow_factory() as uow:
        return [endpoint_view(e) for e in await uow.webhooks.list_endpoints(client.id)]


async def disable_endpoint(
    uow_factory: UnitOfWorkFactory, client: ApiClient, endpoint_id: UUID, correlation_id: str | None
) -> None:
    async with uow_factory() as uow:
        if not await uow.webhooks.disable_endpoint(endpoint_id, client.id):
            raise WebhookEndpointNotFoundError(str(endpoint_id))
        await uow.audit.add(
            AuditEvent(
                f"api_client:{client.id}",
                "webhook_endpoint.disable",
                "webhook_endpoint",
                str(endpoint_id),
                correlation_id,
            )
        )
        await uow.commit()


async def redeliver_dead(
    uow_factory: UnitOfWorkFactory, delivery_id: UUID | None, operator: str
) -> list[tuple[UUID, UUID, int]]:
    """Operator command (FAILURE_MATRIX F11): one more attempt for dead deliveries, after the
    merchant fixed their endpoint. If it fails too, the sender marks it dead again."""
    async with uow_factory() as uow:
        scheduled = await uow.webhooks.redeliver_dead(delivery_id)
        for new_id, _event_id, attempt in scheduled:
            await uow.audit.add(
                AuditEvent(
                    f"operator:{operator}",
                    "webhook_delivery.redeliver",
                    "webhook_delivery",
                    str(new_id),
                    None,
                    {"attempt": attempt},
                )
            )
        await uow.commit()
    log.info("webhook.redelivery_scheduled", count=len(scheduled), delivery_id=str(delivery_id))
    return scheduled


class WebhookFanout:
    """Consumer handler: schedule attempt 1 for each subscribed endpoint (idempotent)."""

    name = "webhook-sender"

    async def __call__(self, event: BaseModel, envelope: Envelope, uow: UnitOfWork) -> None:
        if envelope.event_type not in EVENT_TYPES:
            return
        client_id = UUID(str(envelope.payload["client_id"]))
        payload = {
            "id": str(envelope.event_id),
            "type": envelope.event_type,
            "data": envelope.payload,
        }
        for endpoint in await uow.webhooks.active_endpoints_for(client_id, envelope.event_type):
            await uow.webhooks.create_delivery(
                endpoint_id=endpoint.id,
                event_id=envelope.event_id,
                event_type=envelope.event_type,
                attempt=1,
                payload=payload,
                delay_s=0,
            )


class WebhookSender:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        http: httpx.AsyncClient,
        master_key: str,
        check_url: UrlChecker,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._uow_factory = uow_factory
        self._http = http
        self._master_key = master_key
        self._check_url = check_url
        self._clock = clock

    async def run_once(self, limit: int = 20) -> int:
        async with self._uow_factory() as uow:
            due = await uow.webhooks.lease_due(limit=limit, lease_s=60)
            await uow.commit()
        for delivery in due:
            await self._deliver(delivery)
        return len(due)

    async def _deliver(self, d: DueDelivery) -> None:
        body = json.dumps(d.payload, separators=(",", ":"), sort_keys=True).encode()
        timestamp = int(self._clock())
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "LedgerGuard-Webhooks/1",
            "LedgerGuard-Event-Id": str(d.event_id),
            "LedgerGuard-Event-Type": d.event_type,
            "LedgerGuard-Attempt": str(d.attempt),
            SIGNATURE_HEADER: sign(
                derive_secret(self._master_key, str(d.endpoint_id)), timestamp, body
            ),
        }
        status, error = None, None
        try:
            self._check_url(d.url)  # again at send time: DNS may have changed (SSRF)
            response = await self._http.post(d.url, content=body, headers=headers)
            status = response.status_code
            if not 200 <= status < 300:
                error = f"HTTP {status}"
        except httpx.HTTPError as exc:
            error = f"transport: {type(exc).__name__}"
        except ValueError as exc:  # UnsafeUrlError
            error = f"blocked: {exc}"
        if error is None:
            outcome = "succeeded"
        else:
            outcome = "failed" if retry_delay_s(d.attempt) is not None else "dead"
        webhook_attempts_total.add(1, {"outcome": outcome})
        async with self._uow_factory() as uow:
            if error is None:
                await uow.webhooks.record_result(
                    d.id, status="succeeded", http_status=status, error=None
                )
            else:
                delay = retry_delay_s(d.attempt)
                final = "dead" if delay is None else "failed"
                await uow.webhooks.record_result(
                    d.id, status=final, http_status=status, error=error
                )
                if delay is not None:
                    await uow.webhooks.create_delivery(
                        endpoint_id=d.endpoint_id,
                        event_id=d.event_id,
                        event_type=d.event_type,
                        attempt=d.attempt + 1,
                        payload=d.payload,
                        delay_s=delay,
                    )
                log.warning(
                    "webhook.delivery_failed", attempt=d.attempt, next_in_s=delay, error=error
                )
            await uow.commit()
