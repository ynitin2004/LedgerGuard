"""SQLAlchemy Unit of Work: one session = one database transaction."""

from __future__ import annotations

from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ledgerguard.infrastructure.db.repositories import (
    SqlAnalystRepository,
    SqlApiClientRepository,
    SqlAuditRepository,
    SqlCaseActionRepository,
    SqlCaseRepository,
    SqlChunkRepository,
    SqlDocumentRepository,
    SqlIdempotencyRepository,
    SqlInboxRepository,
    SqlLabelRepository,
    SqlLlmUsageRepository,
    SqlMetricSnapshotRepository,
    SqlModelRegistryRepository,
    SqlOutboxRepository,
    SqlOverviewRepository,
    SqlRiskDecisionRepository,
    SqlShadowScoreRepository,
    SqlTransactionRepository,
    SqlWebhookRepository,
)


class SqlAlchemyUnitOfWork:
    """Single use. Rolls back on exit unless ``commit()`` was called (never autocommits)."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session = session_factory()
        self._committed = False
        self.api_clients = SqlApiClientRepository(self._session)
        self.transactions = SqlTransactionRepository(self._session)
        self.idempotency = SqlIdempotencyRepository(self._session)
        self.audit = SqlAuditRepository(self._session)
        self.risk_decisions = SqlRiskDecisionRepository(self._session)
        self.models = SqlModelRegistryRepository(self._session)
        self.shadow_scores = SqlShadowScoreRepository(self._session)
        self.labels = SqlLabelRepository(self._session)
        self.metric_snapshots = SqlMetricSnapshotRepository(self._session)
        self.outbox = SqlOutboxRepository(self._session)
        self.inbox = SqlInboxRepository(self._session)
        self.cases = SqlCaseRepository(self._session)
        self.llm_usage = SqlLlmUsageRepository(self._session)
        self.case_actions = SqlCaseActionRepository(self._session)
        self.webhooks = SqlWebhookRepository(self._session)
        self.documents = SqlDocumentRepository(self._session)
        self.chunks = SqlChunkRepository(self._session)
        self.overview = SqlOverviewRepository(self._session)
        self.analysts = SqlAnalystRepository(self._session)

    async def commit(self) -> None:
        await self._session.commit()
        self._committed = True

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if not self._committed:
                await self._session.rollback()
        finally:
            await self._session.close()


class SqlAlchemyUnitOfWorkFactory:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    def __call__(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self._session_factory)
