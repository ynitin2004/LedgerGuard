"""Housekeeping use cases run by the ``janitor`` worker role."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from ledgerguard.application.ports import UnitOfWork, UnitOfWorkFactory


async def purge_expired_idempotency_records(
    uow_factory: UnitOfWorkFactory, *, batch_size: int = 1000
) -> int:
    """Delete expired idempotency records in short batches; return how many were deleted.

    Each batch is its own transaction so locks stay short and the hot path is never
    blocked for long. Correctness does not depend on this job: an expired record is
    already treated as new by the claim (plan A3); purging only bounds table size.
    """
    total = 0
    while True:
        async with uow_factory() as uow:
            deleted = await uow.idempotency.delete_expired(limit=batch_size)
            await uow.commit()
        total += deleted
        if deleted < batch_size:
            return total


async def _purge_in_batches(
    uow_factory: UnitOfWorkFactory,
    delete: Callable[[UnitOfWork], Awaitable[int]],
    batch_size: int,
) -> int:
    total = 0
    while True:
        async with uow_factory() as uow:
            deleted = await delete(uow)
            await uow.commit()
        total += deleted
        if deleted < batch_size:
            return total


async def purge_event_bookkeeping(
    uow_factory: UnitOfWorkFactory,
    *,
    outbox_retention: timedelta,
    inbox_retention: timedelta,
    batch_size: int = 1000,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Retention for the event pipeline's bookkeeping (M6, ADR-027 outcome).

    - Outbox rows are only needed until published (plus a window for audits/replays);
      unpublished rows are never touched.
    - Inbox rows only need to outlive any redelivery: keep them longer than the topic
      retention (7 days), so a replayed event is still recognised as a duplicate.
      Handlers are idempotent anyway, so an ancient replay is harmless.
    Returns (outbox rows deleted, inbox rows deleted).
    """
    now = now or datetime.now(UTC)
    outbox_cutoff, inbox_cutoff = now - outbox_retention, now - inbox_retention
    outbox = await _purge_in_batches(
        uow_factory,
        lambda uow: uow.outbox.delete_published_before(outbox_cutoff, limit=batch_size),
        batch_size,
    )
    inbox = await _purge_in_batches(
        uow_factory,
        lambda uow: uow.inbox.delete_processed_before(inbox_cutoff, limit=batch_size),
        batch_size,
    )
    return outbox, inbox
