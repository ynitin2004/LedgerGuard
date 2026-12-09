"""Load a training set as it was known at a cut-off time (M13, ADR-051).

Reads one client's payments and labels in one read-only transaction and hands them to the
pure ``build_dataset``. Payments from ``HISTORY_WINDOW`` before ``since`` are read too,
so the first rows have the same feature history the hot path had.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from ledgerguard.application.ports import UnitOfWorkFactory
from ledgerguard.risk.dataset import MATURITY, DatasetCut, build_dataset
from ledgerguard.risk.features import HISTORY_WINDOW


async def load_dataset(
    uow_factory: UnitOfWorkFactory,
    client_id: UUID,
    *,
    cutoff: datetime,
    since: datetime | None = None,
    maturity: timedelta = MATURITY,
    include_analyst: bool = False,
) -> DatasetCut:
    async with uow_factory() as uow:
        payments = await uow.transactions.payments_between(
            client_id=client_id,
            since=None if since is None else since - HISTORY_WINDOW,
            until=cutoff,
        )
        labels = await uow.labels.events_for_client(client_id, available_by=cutoff)
    return build_dataset(
        payments,
        labels,
        cutoff=cutoff,
        maturity=maturity,
        since=since,
        include_analyst=include_analyst,
    )
