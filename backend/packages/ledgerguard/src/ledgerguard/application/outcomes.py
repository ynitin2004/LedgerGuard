"""Merchants report what happened to a payment after its decision (M13, ADR-051).

``POST /v1/outcomes``: one append-only ``labels`` row per outcome, in one transaction
with its audit event. Idempotent twice over: the ``Idempotency-Key`` replays the stored
response (namespaced apart from payment keys), and the merchant's own ``reference`` is
unique per client, so the same chargeback is never recorded twice under two keys.
``occurred_at`` within ``CLOCK_SKEW`` of the payment or of now is clamped, not refused.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from ledgerguard.application.ports import (
    ApiClient,
    AuditEvent,
    NewLabel,
    StoredLabel,
    UnitOfWorkFactory,
)
from ledgerguard.application.transactions import (
    IdempotencyKeyReusedError,
    IdempotentResponse,
    TransactionNotFoundError,
    actor_for,
)
from ledgerguard.domain.idempotency import request_hash
from ledgerguard.domain.labels import (
    MERCHANT_KINDS,
    InvalidOutcomeError,
    LabelSource,
    OutcomeKind,
    check_occurred_at,
    label_for,
)

# Payment and outcome keys share the idempotency table. The prefix ends in a space, which
# no client key may contain, so no payment key can equal a prefixed outcome key.
OUTCOME_KEY_PREFIX = "outcome "


class OutcomeReferenceExistsError(Exception):
    """This client already reported an outcome with this reference."""


def outcome_view(label: StoredLabel) -> dict[str, Any]:
    return {
        "id": str(label.id),
        "transaction_id": str(label.transaction_id),
        "kind": label.kind.value,
        "label": None if label.label is None else label.label.value,
        "reference": label.external_id,
        "occurred_at": label.occurred_at.isoformat(),
        "available_at": label.available_at.isoformat(),
    }


class RecordOutcome:
    def __init__(self, uow_factory: UnitOfWorkFactory, idempotency_ttl: timedelta) -> None:
        self._uow_factory = uow_factory
        self._ttl = idempotency_ttl

    async def __call__(
        self,
        *,
        client: ApiClient,
        idempotency_key: str,
        transaction_id: UUID,
        kind: OutcomeKind,
        occurred_at: datetime,
        reference: str,
        correlation_id: str | None,
    ) -> IdempotentResponse:
        if kind not in MERCHANT_KINDS:
            raise InvalidOutcomeError(f"{kind.value} cannot be reported by a merchant")
        req_hash = request_hash(
            {
                "transaction_id": str(transaction_id),
                "kind": kind.value,
                "occurred_at": occurred_at.astimezone(UTC).isoformat(),
                "reference": reference,
            }
        )
        key = OUTCOME_KEY_PREFIX + idempotency_key
        async with self._uow_factory() as uow:
            claim = await uow.idempotency.claim(
                client_id=client.id, key=key, request_hash=req_hash, ttl=self._ttl
            )
            if claim.existing is not None:
                if claim.existing.request_hash != req_hash:
                    raise IdempotencyKeyReusedError(idempotency_key)
                return IdempotentResponse(
                    claim.existing.response_status, claim.existing.response_body, replayed=True
                )
            assert claim.now is not None  # noqa: S101 - set whenever existing is None
            txn = await uow.transactions.get_for_client(transaction_id, client.id)
            if txn is None:
                raise TransactionNotFoundError(str(transaction_id))
            occurred_at = check_occurred_at(occurred_at, txn.created_at, claim.now)
            stored = await uow.labels.add(
                NewLabel(
                    client_id=client.id,
                    transaction_id=transaction_id,
                    kind=kind,
                    label=label_for(kind),
                    source=LabelSource.MERCHANT,
                    external_id=reference,
                    occurred_at=occurred_at,
                )
            )
            if stored is None:
                raise OutcomeReferenceExistsError(reference)
            await uow.audit.add(
                AuditEvent(
                    actor=actor_for(client),
                    action="outcome.recorded",
                    resource_type="transaction",
                    resource_id=str(transaction_id),
                    correlation_id=correlation_id,
                    metadata={
                        "label_id": str(stored.id),
                        "kind": kind.value,
                        "reference": reference,
                        "idempotency_key": idempotency_key,
                    },
                )
            )
            body = outcome_view(stored)
            await uow.idempotency.complete(
                client_id=client.id, key=key, response_status=201, response_body=body
            )
            await uow.commit()
        return IdempotentResponse(201, body, replayed=False)
