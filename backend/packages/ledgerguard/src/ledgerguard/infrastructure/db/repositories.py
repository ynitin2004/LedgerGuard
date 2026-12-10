"""SQLAlchemy implementations of the repository protocols in ``application.ports``."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from ipaddress import ip_address
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Interval,
    case,
    delete,
    func,
    insert,
    literal,
    literal_column,
    select,
    text,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnClause

from ledgerguard.application.ports import (
    AnalystRecord,
    ApiClient,
    AuditEvent,
    CaseActionRecord,
    CaseFilters,
    CaseRecord,
    ClaimResult,
    CustomerHistory,
    DeliveryRecord,
    DeliveryState,
    DueDelivery,
    EvidenceFacts,
    IdempotencyRecord,
    LeasedCase,
    MetricSnapshot,
    ModelNotServableError,
    ModelRoleError,
    ModelSummary,
    NewLabel,
    OutboxBacklog,
    OutboxMessage,
    OverviewStats,
    Principal,
    RelatedGraph,
    RelatedLink,
    RiskDecisionRecord,
    StoredLabel,
    StoredRiskDecision,
    UnknownModelError,
    WebhookEndpoint,
)
from ledgerguard.domain.cases import sla_for
from ledgerguard.domain.labels import Label, LabelEvent, LabelSource, OutcomeKind
from ledgerguard.domain.transactions import (
    Decision,
    NewTransaction,
    Transaction,
    TransactionStatus,
)
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.models import (
    AnalystRow,
    ApiClientRow,
    AuditEventRow,
    CaseActionRow,
    ChunkRow,
    ConsumerInboxRow,
    DocumentRow,
    IdempotencyRecordRow,
    InvestigationCaseRow,
    LabelRow,
    LlmUsageRow,
    ModelMetricSnapshotRow,
    ModelRegistryRow,
    OutboxEventRow,
    RiskDecisionRow,
    ShadowScoreRow,
    TransactionRow,
    WebhookDeliveryRow,
    WebhookEndpointRow,
)
from ledgerguard.investigation.evidence import (
    MAX_LINKED_CUSTOMERS,
    DecisionFacts,
    DeviceLink,
    MerchantStats,
    PaymentFacts,
    PriorPayment,
)
from ledgerguard.rag.chunking import Chunk
from ledgerguard.rag.corpus import SourceDocument
from ledgerguard.rag.search import ChunkHit, IndexedChunk, SearchHit, SearchMode
from ledgerguard.risk.dataset import PaymentRecord
from ledgerguard.risk.engine import RiskOutcome
from ledgerguard.risk.features import HISTORY_WINDOW, DeviceHistoryItem, HistoryItem
from ledgerguard.risk.model import LogisticModel
from ledgerguard.risk.monitoring import WeekMetrics
from ledgerguard.risk.tree_model import ScoringModel, parse_model


def _to_client(row: ApiClientRow) -> ApiClient:
    return ApiClient(id=row.id, tenant_id=row.tenant_id, name=row.name, status=row.status)


def _to_transaction(row: TransactionRow) -> Transaction:
    return Transaction(
        id=row.id,
        client_id=row.client_id,
        merchant_id=row.merchant_id,
        merchant_category=row.merchant_category,
        customer_token=row.customer_token,
        amount_minor=row.amount_minor,
        currency=row.currency,
        status=TransactionStatus(row.status),
        created_at=row.created_at,
        correlation_id=row.correlation_id,
        decision=Decision(row.decision) if row.decision else None,
        risk_score=row.risk_score,
        policy_version=row.policy_version,
        rules_version=row.rules_version,
        model_version=row.model_version,
        device_id=row.device_id,
        ip_address=str(row.ip_address) if row.ip_address is not None else None,
        email_sha256=row.email_sha256,
        card_fingerprint=row.card_fingerprint,
    )


# Earlier payments read for a case's device_link evidence (same cap as the hot path).
DEVICE_EVIDENCE_ROWS = 500


class SqlApiClientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active_by_key_hash(self, key_hash: str) -> ApiClient | None:
        row = await self._session.scalar(
            select(ApiClientRow).where(
                ApiClientRow.key_hash == key_hash, ApiClientRow.status == "active"
            )
        )
        return _to_client(row) if row else None

    async def list_all(self) -> list[ApiClient]:
        rows = await self._session.scalars(select(ApiClientRow).order_by(ApiClientRow.created_at))
        return [_to_client(r) for r in rows]

    async def set_status(self, client_id: UUID, status: str) -> bool:
        result = await self._session.execute(
            update(ApiClientRow)
            .where(ApiClientRow.id == client_id)
            .values(status=status)
            .returning(ApiClientRow.id)
            .execution_options(synchronize_session=False)
        )
        return result.first() is not None

    async def add(self, *, tenant_id: UUID, name: str, key_hash: str) -> ApiClient:
        row = await self._session.scalar(
            pg_insert(ApiClientRow)
            .values(tenant_id=tenant_id, name=name, key_hash=key_hash)
            .returning(ApiClientRow)
        )
        assert row is not None  # noqa: S101 - INSERT ... RETURNING always yields a row
        return _to_client(row)


class SqlTransactionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        client_id: UUID,
        new: NewTransaction,
        correlation_id: str | None,
        outcome: RiskOutcome,
    ) -> Transaction:
        row = await self._session.scalar(
            pg_insert(TransactionRow)
            .values(
                client_id=client_id,
                merchant_id=new.merchant_id,
                merchant_category=new.merchant_category,
                customer_token=new.customer_token,
                amount_minor=new.amount_minor,
                currency=new.currency,
                # Evaluated in the same transaction, so the row is born with its decision.
                status=TransactionStatus.EVALUATED.value,
                decision=outcome.decision.value,
                risk_score=Decimal(str(outcome.score)),
                policy_version=outcome.policy_version,
                rules_version=outcome.rules_version,
                model_version=outcome.model_version,
                correlation_id=correlation_id,
                device_id=new.device_id,
                ip_address=ip_address(new.ip_address) if new.ip_address else None,
                email_sha256=new.email_sha256,
                card_fingerprint=new.card_fingerprint,
            )
            .returning(TransactionRow)
        )
        assert row is not None  # noqa: S101 - INSERT ... RETURNING always yields a row
        return _to_transaction(row)

    async def recent_history(
        self, *, client_id: UUID, customer_token: str, now: datetime, limit: int
    ) -> CustomerHistory:
        t = TransactionRow
        rows = await self._session.execute(
            select(
                t.id,
                t.created_at,
                t.amount_minor,
                t.currency,
                t.merchant_id,
                t.merchant_category,
                t.status,
                t.device_id,
            )
            .where(
                t.client_id == client_id,
                t.customer_token == customer_token,
                t.created_at > now - HISTORY_WINDOW,
                t.created_at <= now,
            )
            .order_by(t.created_at.desc())
            .limit(limit)
        )
        items = [
            HistoryItem(
                created_at=r.created_at,
                amount_minor=r.amount_minor,
                currency=r.currency,
                merchant_id=r.merchant_id,
                merchant_category=r.merchant_category,
                status=r.status,
                transaction_id=str(r.id),
                device_id=r.device_id,
            )
            for r in rows
        ]
        items.reverse()  # chronological
        return CustomerHistory(now=now, items=items)

    async def device_history(
        self, *, client_id: UUID, device_id: str, now: datetime, limit: int
    ) -> list[DeviceHistoryItem]:
        # Index-only scan of ix_transactions_client_device_created_at (M11); the tenant
        # filter comes first, so one tenant's device never links to another's.
        t = TransactionRow
        rows = await self._session.execute(
            select(t.created_at, t.customer_token, t.status)
            .where(
                t.client_id == client_id,
                t.device_id == device_id,
                t.created_at > now - HISTORY_WINDOW,
                t.created_at <= now,
            )
            .order_by(t.created_at.desc())
            .limit(limit)
        )
        return [DeviceHistoryItem(r.created_at, r.customer_token, r.status) for r in rows]

    async def payments_between(
        self, *, client_id: UUID, since: datetime | None, until: datetime
    ) -> list[PaymentRecord]:
        t = TransactionRow
        query = select(
            t.id,
            t.customer_token,
            t.merchant_id,
            t.merchant_category,
            t.amount_minor,
            t.currency,
            t.created_at,
            t.status,
            t.device_id,
        ).where(t.client_id == client_id, t.created_at <= until)
        if since is not None:
            query = query.where(t.created_at >= since)
        rows = await self._session.execute(query.order_by(t.created_at, t.id))
        return [
            PaymentRecord(
                transaction_id=str(r.id),
                customer_token=r.customer_token,
                merchant_id=r.merchant_id,
                merchant_category=r.merchant_category,
                amount_minor=r.amount_minor,
                currency=r.currency,
                created_at=r.created_at,
                status=r.status,
                device_id=r.device_id,
            )
            for r in rows
        ]

    async def get_for_client(self, transaction_id: UUID, client_id: UUID) -> Transaction | None:
        row = await self._session.scalar(
            select(TransactionRow).where(
                TransactionRow.id == transaction_id, TransactionRow.client_id == client_id
            )
        )
        return _to_transaction(row) if row else None


class SqlIdempotencyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def claim(
        self, *, client_id: UUID, key: str, request_hash: str, ttl: timedelta
    ) -> ClaimResult:
        table = IdempotencyRecordRow
        insert_stmt = pg_insert(table).values(
            client_id=client_id,
            key=key,
            request_hash=request_hash,
            expires_at=func.now() + literal(ttl, Interval()),
        )
        # One statement covers all three cases:
        #  - no row: insert, we own the key;
        #  - expired row: take it over (plan A3: an expired key is treated as new);
        #  - live row, possibly uncommitted by a concurrent request: Postgres waits for
        #    that transaction, then the WHERE fails and nothing is returned.
        stmt = insert_stmt.on_conflict_do_update(
            index_elements=[table.client_id, table.key],
            set_={
                "request_hash": insert_stmt.excluded.request_hash,
                "response_status": None,
                "response_body": None,
                "created_at": func.now(),
                "expires_at": insert_stmt.excluded.expires_at,
            },
            where=table.expires_at <= func.now(),
        ).returning(table.key, func.now())
        claimed = (await self._session.execute(stmt)).first()
        if claimed is not None:
            return ClaimResult(now=claimed[1], existing=None)

        # READ COMMITTED: this new statement sees the row the other request committed.
        row = await self._session.scalar(
            select(table).where(table.client_id == client_id, table.key == key)
        )
        if row is None or row.response_status is None or row.response_body is None:
            # Unreachable in practice: completion is committed with the claim.
            raise RuntimeError(f"idempotency record {key!r} vanished or is incomplete")
        return ClaimResult(
            now=None,
            existing=IdempotencyRecord(
                request_hash=row.request_hash,
                response_status=row.response_status,
                response_body=row.response_body,
            ),
        )

    async def complete(
        self, *, client_id: UUID, key: str, response_status: int, response_body: dict[str, Any]
    ) -> None:
        await self._session.execute(
            update(IdempotencyRecordRow)
            .where(IdempotencyRecordRow.client_id == client_id, IdempotencyRecordRow.key == key)
            .values(response_status=response_status, response_body=response_body)
            .execution_options(synchronize_session=False)
        )

    async def delete_expired(self, *, limit: int) -> int:
        table = IdempotencyRecordRow
        batch = (
            select(table.client_id, table.key)
            .where(table.expires_at <= func.now())
            .order_by(table.expires_at)
            .limit(limit)
            # Rows being taken over by a concurrent claim are skipped, not waited on.
            .with_for_update(skip_locked=True)
        )
        result = await self._session.execute(
            delete(table)
            .where(tuple_(table.client_id, table.key).in_(batch))
            .returning(table.key)
            .execution_options(synchronize_session=False)
        )
        return len(result.all())


class SqlRiskDecisionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def feature_snapshot(self, risk_decision_id: UUID) -> dict[str, Any] | None:
        snapshot: dict[str, Any] | None = await self._session.scalar(
            select(RiskDecisionRow.feature_snapshot).where(RiskDecisionRow.id == risk_decision_id)
        )
        return snapshot

    async def add(self, record: RiskDecisionRecord) -> None:
        o = record.outcome
        await self._session.execute(
            pg_insert(RiskDecisionRow).values(
                id=record.id,
                transaction_id=record.transaction_id,
                rules_version=o.rules_version,
                model_version=o.model_version,
                thresholds_version=o.thresholds_version,
                policy_version=o.policy_version,
                decision=o.decision.value,
                score=Decimal(str(o.score)),
                model_score=Decimal(str(o.model_score)),
                reason_codes=o.reason_codes,
                feature_snapshot=record.feature_snapshot,
                evidence_refs=record.evidence_refs,
            )
        )

    async def list_for_transaction(self, transaction_id: UUID) -> list[StoredRiskDecision]:
        rows = await self._session.scalars(
            select(RiskDecisionRow)
            .where(RiskDecisionRow.transaction_id == transaction_id)
            .order_by(RiskDecisionRow.created_at, RiskDecisionRow.id)
        )
        return [
            StoredRiskDecision(
                id=r.id,
                transaction_id=r.transaction_id,
                decision=r.decision,
                score=r.score,
                model_score=r.model_score,
                reason_codes=r.reason_codes,
                rules_version=r.rules_version,
                model_version=r.model_version,
                thresholds_version=r.thresholds_version,
                policy_version=r.policy_version,
                feature_snapshot=r.feature_snapshot,
                evidence_refs=r.evidence_refs,
                created_at=r.created_at,
            )
            for r in rows
        ]

    async def transaction_ids(self, limit: int | None) -> list[UUID]:
        stmt = (
            select(RiskDecisionRow.transaction_id)
            .distinct()
            .order_by(RiskDecisionRow.transaction_id)
        )
        if limit:
            stmt = stmt.limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def add_override(
        self, original: StoredRiskDecision, decision: str, actor_id: str
    ) -> UUID:
        new_id = await self._session.scalar(
            pg_insert(RiskDecisionRow)
            .values(
                transaction_id=original.transaction_id,
                rules_version=original.rules_version,
                model_version=original.model_version,
                thresholds_version=original.thresholds_version,
                policy_version=f"{original.policy_version}+analyst_override",
                decision=decision,
                score=original.score,
                model_score=original.model_score,
                reason_codes=[*original.reason_codes, "ANALYST_OVERRIDE"],
                feature_snapshot=original.feature_snapshot,
                evidence_refs=[f"override:{original.id}:{actor_id}"],
            )
            .returning(RiskDecisionRow.id)
        )
        assert new_id is not None  # noqa: S101 - INSERT ... RETURNING
        decision_id: UUID = new_id
        return decision_id


class SqlShadowScoreRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, risk_decision_id: UUID, model_version: str, score: float) -> bool:
        inserted = await self._session.scalar(
            pg_insert(ShadowScoreRow)
            .values(
                risk_decision_id=risk_decision_id,
                model_version=model_version,
                score=Decimal(str(score)),
            )
            .on_conflict_do_nothing()
            .returning(ShadowScoreRow.risk_decision_id)
        )
        return inserted is not None


class SqlLabelRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, new: NewLabel) -> StoredLabel | None:
        row = (
            await self._session.execute(
                pg_insert(LabelRow)
                .values(
                    client_id=new.client_id,
                    transaction_id=new.transaction_id,
                    kind=new.kind.value,
                    label=None if new.label is None else new.label.value,
                    source=new.source.value,
                    external_id=new.external_id,
                    actor=new.actor,
                    occurred_at=func.now() if new.occurred_at is None else new.occurred_at,
                )
                .on_conflict_do_nothing(
                    index_elements=[LabelRow.client_id, LabelRow.source, LabelRow.external_id]
                )
                .returning(LabelRow)
            )
        ).scalar_one_or_none()
        return None if row is None else _stored_label(row)

    async def events_for_client(
        self, client_id: UUID, *, available_by: datetime
    ) -> dict[str, list[LabelEvent]]:
        lr = LabelRow
        rows = await self._session.execute(
            select(lr.transaction_id, lr.kind, lr.label, lr.source, lr.available_at)
            .where(lr.client_id == client_id, lr.available_at <= available_by)
            .order_by(lr.recorded_at, lr.id)
        )
        events: dict[str, list[LabelEvent]] = {}
        for r in rows:
            events.setdefault(str(r.transaction_id), []).append(
                LabelEvent(
                    OutcomeKind(r.kind),
                    None if r.label is None else Label(r.label),
                    LabelSource(r.source),
                    r.available_at,
                )
            )
        return events


def _stored_label(row: LabelRow) -> StoredLabel:
    return StoredLabel(
        id=row.id,
        client_id=row.client_id,
        transaction_id=row.transaction_id,
        kind=OutcomeKind(row.kind),
        label=None if row.label is None else Label(row.label),
        source=LabelSource(row.source),
        external_id=row.external_id,
        occurred_at=row.occurred_at,
        available_at=row.available_at,
        recorded_at=row.recorded_at,
        actor=row.actor,
    )


class SqlMetricSnapshotRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_many(self, snapshots: list[MetricSnapshot]) -> None:
        if not snapshots:
            return
        await self._session.execute(
            insert(ModelMetricSnapshotRow),
            [
                {
                    "run_id": s.run_id,
                    "client_id": s.client_id,
                    "model_version": s.model_version,
                    "role": s.role,
                    "rules_version": s.rules_version,
                    "thresholds_version": s.thresholds_version,
                    "cutoff": s.cutoff,
                    "maturity_days": s.maturity_days,
                    "week_start": s.week.week_start,
                    "payments": s.week.payments,
                    "frauds": s.week.frauds,
                    "flagged": s.week.flagged,
                    "declined": s.week.declined,
                    "precision_flag": s.week.precision_flag,
                    "recall_flag": s.week.recall_flag,
                    "precision_decline": s.week.precision_decline,
                    "recall_decline": s.week.recall_decline,
                    "pr_auc": s.week.pr_auc,
                    "degraded": s.week.degraded,
                }
                for s in snapshots
            ],
        )

    async def latest_runs(self, client_id: UUID, *, runs: int) -> list[MetricSnapshot]:
        m = ModelMetricSnapshotRow
        newest = (
            select(m.run_id, func.max(m.computed_at).label("at"))
            .where(m.client_id == client_id)
            .group_by(m.run_id)
            .order_by(func.max(m.computed_at).desc(), m.run_id)
            .limit(runs)
            .subquery()
        )
        rows = await self._session.scalars(
            select(m)
            .join(newest, newest.c.run_id == m.run_id)
            .order_by(newest.c.at.desc(), m.run_id, m.role, m.model_version, m.week_start)
        )
        return [
            MetricSnapshot(
                run_id=r.run_id,
                client_id=r.client_id,
                model_version=r.model_version,
                role=r.role,
                rules_version=r.rules_version,
                thresholds_version=r.thresholds_version,
                cutoff=r.cutoff,
                maturity_days=r.maturity_days,
                week=WeekMetrics(
                    week_start=r.week_start,
                    payments=r.payments,
                    frauds=r.frauds,
                    flagged=r.flagged,
                    declined=r.declined,
                    precision_flag=r.precision_flag,
                    recall_flag=r.recall_flag,
                    precision_decline=r.precision_decline,
                    recall_decline=r.recall_decline,
                    pr_auc=r.pr_auc,
                    degraded=r.degraded,
                ),
                computed_at=r.computed_at,
            )
            for r in rows
        ]

    async def clients_with_runs(self, tenant_id: UUID | None) -> list[tuple[UUID, str, datetime]]:
        m, k = ModelMetricSnapshotRow, ApiClientRow
        stmt = (
            select(k.id, k.name, func.max(m.computed_at).label("at"))
            .join(m, m.client_id == k.id)
            .group_by(k.id, k.name)
            .order_by(func.max(m.computed_at).desc(), k.id)
        )
        if tenant_id is not None:
            stmt = stmt.where(k.tenant_id == tenant_id)
        return [(r.id, r.name, r.at) for r in await self._session.execute(stmt)]


# Advisory lock key for model role changes (arbitrary, fixed; "LGMODEL" as bytes).
MODEL_ROLE_LOCK = 0x4C474D4F44454C


class SqlModelRegistryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active(self) -> LogisticModel | None:
        row = await self._session.scalar(
            select(ModelRegistryRow).where(ModelRegistryRow.active.is_(True))
        )
        return _to_logistic(row) if row else None

    async def shadow_version(self) -> str | None:
        version: str | None = await self._session.scalar(
            select(ModelRegistryRow.model_version).where(ModelRegistryRow.shadow.is_(True))
        )
        return version

    async def lock_roles(self) -> None:
        # Transaction-scoped and re-entrant: released at commit or rollback.
        await self._session.execute(select(func.pg_advisory_xact_lock(MODEL_ROLE_LOCK)))

    async def active_version(self) -> str | None:
        version: str | None = await self._session.scalar(
            select(ModelRegistryRow.model_version).where(ModelRegistryRow.active.is_(True))
        )
        return version

    async def get(self, model_version: str) -> LogisticModel | None:
        row = await self._session.get(ModelRegistryRow, model_version)
        return _to_logistic(row) if row else None

    async def get_any(self, model_version: str) -> ScoringModel | None:
        row = await self._session.get(ModelRegistryRow, model_version)
        return _to_model(row) if row else None

    async def get_shadow(self) -> ScoringModel | None:
        row = await self._session.scalar(
            select(ModelRegistryRow).where(ModelRegistryRow.shadow.is_(True))
        )
        return _to_model(row) if row else None

    async def register(
        self,
        model: ScoringModel,
        *,
        artifact_path: str,
        trained_at: datetime,
        activate: bool,
        shadow: bool = False,
    ) -> None:
        """Insert a new version (versions are immutable), optionally active or shadow."""
        if activate and not isinstance(model, LogisticModel):
            raise ModelNotServableError(f"model {model.version} ({model.algo}) cannot decide")
        if activate and shadow:
            raise ValueError("a model is either active or shadow")
        if activate or shadow:
            await self.lock_roles()
        if activate:
            await self._clear("active")
        if shadow:
            await self._clear("shadow")
        await self._session.execute(
            pg_insert(ModelRegistryRow).values(
                model_version=model.version,
                algo=model.algo,
                trained_at=trained_at,
                metrics=model.metrics,
                artifact_path=artifact_path,
                artifact=model.model_dump(mode="json"),
                artifact_sha256=model.sha256(),
                active=activate,
                shadow=shadow,
                activated_at=func.now() if activate else None,
            )
        )

    async def activate(self, model_version: str) -> None:
        await self.lock_roles()
        row = await self._row(model_version)
        if row.algo != "logistic_regression":
            raise ModelNotServableError(f"model {model_version} ({row.algo}) cannot decide")
        await self._clear("active")
        # A model that becomes active stops being the shadow (never both, CHECK).
        await self._session.execute(
            update(ModelRegistryRow)
            .where(ModelRegistryRow.model_version == model_version)
            .values(active=True, shadow=False, activated_at=func.now())
            .execution_options(synchronize_session=False)
        )

    async def set_shadow(self, model_version: str | None) -> None:
        await self.lock_roles()
        if model_version is not None and (await self._row(model_version)).active:
            raise ModelRoleError(f"model {model_version} is active; it cannot also be shadow")
        await self._clear("shadow")
        if model_version is not None:
            await self._session.execute(
                update(ModelRegistryRow)
                .where(ModelRegistryRow.model_version == model_version)
                .values(shadow=True)
                .execution_options(synchronize_session=False)
            )

    async def previously_active(self) -> str | None:
        version: str | None = await self._session.scalar(
            select(ModelRegistryRow.model_version)
            .where(
                ModelRegistryRow.active.is_(False),
                ModelRegistryRow.activated_at.is_not(None),
            )
            .order_by(ModelRegistryRow.activated_at.desc())
            .limit(1)
        )
        return version

    async def _row(self, model_version: str) -> ModelRegistryRow:
        row = await self._session.get(ModelRegistryRow, model_version)
        if row is None:
            raise UnknownModelError(f"model {model_version} is not registered")
        return row

    async def _clear(self, flag: str) -> None:
        # Flip the old row first: each flag has a partial unique index allowing one row.
        column = getattr(ModelRegistryRow, flag)
        await self._session.execute(
            update(ModelRegistryRow)
            .where(column.is_(True))
            .values({flag: False})
            .execution_options(synchronize_session=False)
        )

    async def list_models(self) -> list[ModelSummary]:
        rows = await self._session.scalars(
            select(ModelRegistryRow).order_by(ModelRegistryRow.created_at)
        )
        return [
            ModelSummary(
                r.model_version,
                r.algo,
                r.trained_at,
                r.active,
                r.metrics,
                shadow=r.shadow,
                activated_at=r.activated_at,
            )
            for r in rows
        ]


def _to_model(row: ModelRegistryRow) -> ScoringModel:
    model = parse_model(row.artifact)
    if model.sha256() != row.artifact_sha256:
        raise ValueError(f"model {row.model_version}: artifact does not match its sha256")
    return model


def _to_logistic(row: ModelRegistryRow) -> LogisticModel:
    model = _to_model(row)
    if not isinstance(model, LogisticModel):
        raise ModelNotServableError(f"model {row.model_version} ({row.algo}) cannot decide")
    return model


class SqlAuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, event: AuditEvent) -> None:
        await self._session.execute(
            pg_insert(AuditEventRow).values(
                actor=event.actor,
                action=event.action,
                resource_type=event.resource_type,
                resource_id=event.resource_id,
                correlation_id=event.correlation_id,
                metadata_=event.metadata,
            )
        )


async def _delete_batch(
    session: AsyncSession,
    table: Any,
    column: Any,
    cutoff: datetime,
    limit: int,
    keys: tuple[Any, ...],
) -> int:
    """DELETE the oldest ``limit`` rows with ``column < cutoff`` (index range scan)."""
    batch = select(*keys).where(column < cutoff).order_by(column).limit(limit)
    result = await session.execute(
        delete(table)
        .where(tuple_(*keys).in_(batch))
        .returning(keys[0])
        .execution_options(synchronize_session=False)
    )
    return len(result.all())


class SqlOutboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, envelope: Envelope, *, aggregate_type: str) -> None:
        await self._session.execute(
            pg_insert(OutboxEventRow).values(
                event_id=envelope.event_id,
                aggregate_type=aggregate_type,
                aggregate_id=envelope.aggregate_id,
                event_type=envelope.event_type,
                schema_version=envelope.schema_version,
                payload=envelope.payload,
                correlation_id=envelope.correlation_id,
            )
        )

    async def claim_batch(self, limit: int) -> list[OutboxMessage]:
        t = OutboxEventRow
        rows = await self._session.scalars(
            select(t)
            .where(t.published_at.is_(None))
            .order_by(t.created_at, t.event_id)
            .limit(limit)
            # Several publishers can run: each claims a disjoint set of rows.
            .with_for_update(skip_locked=True)
        )
        return [
            OutboxMessage(
                envelope=Envelope(
                    event_id=r.event_id,
                    event_type=r.event_type,
                    schema_version=r.schema_version,
                    aggregate_id=r.aggregate_id,
                    payload=r.payload,
                    correlation_id=r.correlation_id,
                ),
                attempt_count=r.attempt_count,
            )
            for r in rows
        ]

    async def mark_published(self, event_ids: list[UUID]) -> None:
        if not event_ids:
            return
        await self._session.execute(
            update(OutboxEventRow)
            .where(OutboxEventRow.event_id.in_(event_ids))
            .values(published_at=func.now(), attempt_count=OutboxEventRow.attempt_count + 1)
            .execution_options(synchronize_session=False)
        )

    async def mark_failed(self, event_id: UUID, error: str) -> None:
        await self._session.execute(
            update(OutboxEventRow)
            .where(OutboxEventRow.event_id == event_id)
            .values(attempt_count=OutboxEventRow.attempt_count + 1, last_error=error[:1000])
            .execution_options(synchronize_session=False)
        )

    async def backlog(self) -> OutboxBacklog:
        t = OutboxEventRow
        row = (
            await self._session.execute(
                select(
                    func.count(),
                    func.extract("epoch", func.now() - func.min(t.created_at)),
                ).where(t.published_at.is_(None))
            )
        ).one()
        oldest = float(row[1]) if row[1] is not None else None
        return OutboxBacklog(unpublished=int(row[0]), oldest_age_s=oldest)

    async def delete_published_before(self, cutoff: datetime, *, limit: int) -> int:
        row = OutboxEventRow
        # Unpublished rows have published_at NULL, so they can never match.
        return await _delete_batch(
            self._session, row, row.published_at, cutoff, limit, (row.event_id,)
        )


class SqlInboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, consumer_name: str, event_id: UUID) -> bool:
        inserted = await self._session.scalar(
            pg_insert(ConsumerInboxRow)
            .values(consumer_name=consumer_name, event_id=event_id)
            .on_conflict_do_nothing(index_elements=["consumer_name", "event_id"])
            .returning(ConsumerInboxRow.event_id)
        )
        return inserted is not None

    async def record_many(self, consumer_name: str, event_ids: list[UUID]) -> set[UUID]:
        if not event_ids:
            return set()
        rows = await self._session.scalars(
            pg_insert(ConsumerInboxRow)
            .values([{"consumer_name": consumer_name, "event_id": e} for e in event_ids])
            .on_conflict_do_nothing(index_elements=["consumer_name", "event_id"])
            .returning(ConsumerInboxRow.event_id)
        )
        return set(rows.all())

    async def delete_processed_before(self, cutoff: datetime, *, limit: int) -> int:
        row = ConsumerInboxRow
        return await _delete_batch(
            self._session, row, row.processed_at, cutoff, limit, (row.consumer_name, row.event_id)
        )


# Serialises budget checks across all workers (pg_advisory_xact_lock key).
_LLM_BUDGET_LOCK = 72_000_404


class SqlCaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def gather_evidence(
        self, transaction_id: UUID, risk_decision_id: UUID
    ) -> EvidenceFacts | None:
        t, d = TransactionRow, RiskDecisionRow
        txn = await self._session.get(t, transaction_id)
        decision = await self._session.get(d, risk_decision_id)
        if txn is None or decision is None:
            return None
        prior_rows = await self._session.execute(
            select(
                t.id,
                t.created_at,
                t.amount_minor,
                t.currency,
                t.merchant_id,
                t.merchant_category,
                t.status,
            )
            .where(
                t.client_id == txn.client_id,
                t.customer_token == txn.customer_token,
                t.created_at < txn.created_at,
                t.created_at > txn.created_at - timedelta(hours=24),
            )
            .order_by(t.created_at.desc())
            .limit(8)
        )
        window = (t.created_at > txn.created_at - timedelta(days=30), t.created_at < txn.created_at)
        merchant_row = (
            await self._session.execute(
                select(
                    func.count(),
                    func.percentile_disc(0.5).within_group(t.amount_minor),
                    func.count().filter(t.customer_token == txn.customer_token),
                ).where(t.client_id == txn.client_id, t.merchant_id == txn.merchant_id, *window)
            )
        ).one()
        return EvidenceFacts(
            payment=PaymentFacts(
                transaction_id=str(txn.id),
                merchant_id=txn.merchant_id,
                merchant_category=txn.merchant_category,
                amount_minor=txn.amount_minor,
                currency=txn.currency,
                created_at=txn.created_at,
            ),
            decision=DecisionFacts(
                risk_decision_id=str(decision.id),
                decision=decision.decision,
                score=f"{decision.score:.5f}",
                model_score=f"{decision.model_score:.5f}",
                reason_codes=list(decision.reason_codes),
                feature_snapshot=dict(decision.feature_snapshot),
                policy_version=decision.policy_version,
            ),
            prior=[
                PriorPayment(
                    str(r.id),
                    r.created_at,
                    r.amount_minor,
                    r.currency,
                    r.merchant_id,
                    r.merchant_category,
                    r.status,
                )
                for r in prior_rows
            ],
            merchant=MerchantStats(
                merchant_id=txn.merchant_id,
                client_payments_30d=int(merchant_row[0]),
                median_amount_minor=int(merchant_row[1]) if merchant_row[1] is not None else None,
                customer_payments_30d=int(merchant_row[2]),
            ),
            device=await self._device_link(txn) if txn.device_id is not None else None,
        )

    async def _device_link(self, txn: TransactionRow) -> DeviceLink:
        """The device's earlier payments in this API client (M11), from the device index."""
        assert txn.device_id is not None  # noqa: S101 - caller checks
        t = TransactionRow
        rows = (
            await self._session.execute(
                select(t.created_at, t.customer_token, t.status)
                .where(
                    t.client_id == txn.client_id,
                    t.device_id == txn.device_id,
                    t.created_at > txn.created_at - HISTORY_WINDOW,
                    t.created_at < txn.created_at,
                )
                .order_by(t.created_at.desc())
                .limit(DEVICE_EVIDENCE_ROWS)
            )
        ).all()
        others: list[str] = []
        for r in rows:  # newest first
            if r.customer_token != txn.customer_token and r.customer_token not in others:
                others.append(r.customer_token)
        day_ago = txn.created_at - timedelta(hours=24)
        return DeviceLink(
            device_id=txn.device_id,
            customers_30d=len(others) + 1,
            payments_30d=len(rows),
            failed_24h=sum(1 for r in rows if r.status == "failed_sim" and r.created_at > day_ago),
            other_customers=others[:MAX_LINKED_CUSTOMERS],
        )

    async def related(
        self, transaction_id: UUID, *, max_devices: int, max_customers: int
    ) -> RelatedGraph | None:
        """Customer -> devices -> customers, two hops, one API client, 30 days (M11)."""
        t = TransactionRow
        txn = await self._session.get(t, transaction_id)
        if txn is None:
            return None
        window = (
            t.client_id == txn.client_id,
            t.created_at > txn.created_at - HISTORY_WINDOW,
            t.created_at <= txn.created_at,
        )
        devices = list(
            (
                await self._session.execute(
                    select(t.device_id)
                    .where(
                        *window, t.customer_token == txn.customer_token, t.device_id.is_not(None)
                    )
                    .group_by(t.device_id)
                    .order_by(func.max(t.created_at).desc())
                    .limit(max_devices + 1)
                )
            ).scalars()
        )
        truncated = len(devices) > max_devices
        devices = devices[:max_devices]
        links: list[RelatedLink] = []
        if devices:
            rows = await self._session.execute(
                select(
                    t.device_id,
                    t.customer_token,
                    func.count().label("payments"),
                    func.count().filter(t.status == "failed_sim").label("failed"),
                    func.max(t.created_at).label("last_seen"),
                )
                .where(*window, t.device_id.in_(devices))
                .group_by(t.device_id, t.customer_token)
                .order_by(t.device_id, func.max(t.created_at).desc())
            )
            per_device: dict[str, int] = {}
            for r in rows:
                assert r.device_id is not None  # noqa: S101 - filtered by IN
                # The payer's own edge is always kept: it is why the device is in the graph.
                if r.customer_token != txn.customer_token:
                    per_device[r.device_id] = per_device.get(r.device_id, 0) + 1
                    if per_device[r.device_id] > max_customers:
                        truncated = True
                        continue
                links.append(
                    RelatedLink(
                        r.device_id, r.customer_token, int(r.payments), int(r.failed), r.last_seen
                    )
                )
        return RelatedGraph(
            customer_token=txn.customer_token,
            device_id=txn.device_id,
            as_of=txn.created_at,
            links=links,
            truncated=truncated,
        )

    async def open_case(
        self,
        *,
        transaction_id: UUID,
        client_id: UUID,
        decision: str,
        priority: int,
        evidence: list[dict[str, Any]],
    ) -> bool:
        created = await self._session.scalar(
            pg_insert(InvestigationCaseRow)
            .values(
                transaction_id=transaction_id,
                client_id=client_id,
                decision=decision,
                priority=priority,
                evidence=evidence,
                due_at=func.now() + literal(sla_for(priority), Interval()),
            )
            .on_conflict_do_nothing(index_elements=["transaction_id"])
            .returning(InvestigationCaseRow.id)
        )
        return created is not None

    async def lease(self, *, limit: int, lease_s: float) -> list[LeasedCase]:
        c = InvestigationCaseRow
        claimable = (
            select(c.id)
            .where(
                # Literals, not bind parameters, so a cached generic plan can still match
                # the partial ix_investigation_cases_claimable (M15).
                (c.status == literal_column("'open'"))
                | (
                    (c.status == literal_column("'summarizing'"))
                    & (c.lease_until < func.now())  # abandoned
                )
            )
            .order_by(c.priority, c.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = await self._session.execute(
            update(c)
            .where(c.id.in_(claimable))
            .values(
                status="summarizing",
                lease_until=func.now() + literal(timedelta(seconds=lease_s), Interval()),
                updated_at=func.now(),
            )
            .returning(c.id, c.evidence, c.attempts)
            .execution_options(synchronize_session=False)
        )
        return [LeasedCase(id=r.id, evidence=r.evidence, attempts=r.attempts) for r in rows]

    async def list_for_tenant(
        self,
        tenant_id: UUID | None,
        filters: CaseFilters,
        after: tuple[int, datetime, UUID] | None,
        limit: int,
    ) -> list[CaseRecord]:
        c, k = InvestigationCaseRow, ApiClientRow
        # The page of ids first; the payment columns are joined to those rows only.
        ids = select(c.id).join(k, k.id == c.client_id)
        if tenant_id is not None:
            ids = ids.where(k.tenant_id == tenant_id)
        if filters.current_decision == "approve":
            # Cases open only for review/decline, so "approve" is always an override: the
            # equivalent form uses the partial resolution index.
            ids = ids.where(c.resolution == "approve")
        elif filters.current_decision:
            ids = ids.where(func.coalesce(c.resolution, c.decision) == filters.current_decision)
        if filters.status:
            ids = ids.where(c.status == filters.status)
        if filters.priority:
            ids = ids.where(c.priority == filters.priority)
        if filters.created_from:
            ids = ids.where(c.created_at >= filters.created_from)
        if filters.created_to:
            ids = ids.where(c.created_at < filters.created_to)
        if after is not None:
            ids = ids.where(tuple_(c.priority, c.created_at, c.id) > tuple_(*after))
        page = ids.order_by(c.priority, c.created_at, c.id).limit(limit).subquery()
        rows = await self._session.execute(
            _case_select(c).join(page, page.c.id == c.id).order_by(c.priority, c.created_at, c.id)
        )
        return [_to_case(*r) for r in rows]

    async def get_for_tenant(
        self, case_id: UUID, tenant_id: UUID | None, *, for_update: bool = False
    ) -> CaseRecord | None:
        c = InvestigationCaseRow
        stmt = _case_select(c).where(c.id == case_id)
        if tenant_id is not None:
            stmt = stmt.where(ApiClientRow.tenant_id == tenant_id)
        if for_update:
            stmt = stmt.with_for_update(of=c)
        row = (await self._session.execute(stmt)).first()
        return _to_case(*row) if row else None

    async def set_status(
        self,
        case_id: UUID,
        status: str,
        assigned_to: str | None,
        resolution: str | None = None,
        *,
        unassign: bool = False,
    ) -> None:
        values: dict[str, Any] = {"status": status, "updated_at": func.now()}
        if assigned_to is not None:
            values["assigned_to"] = assigned_to
        elif unassign:
            values["assigned_to"] = None
        if resolution is not None:
            values["resolution"] = resolution
        await self._session.execute(
            update(InvestigationCaseRow)
            .where(InvestigationCaseRow.id == case_id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )

    async def finish(
        self,
        case_id: UUID,
        *,
        status: str,
        summary: dict[str, Any] | None,
        evidence_refs: list[str],
        llm_model: str | None,
        prompt_version: str,
        attempts: int,
        last_error: str | None,
    ) -> str:
        c = InvestigationCaseRow
        stored = await self._session.scalar(
            update(c)
            .where(c.id == case_id)
            .values(
                # An analyst may act while the worker holds the lease (approve, decline,
                # escalate). Their status wins; the advisory summary is still stored.
                status=case((c.status == "summarizing", status), else_=c.status),
                summary=summary,
                evidence_refs=evidence_refs,
                llm_model=llm_model,
                prompt_version=prompt_version,
                attempts=attempts,
                last_error=last_error,
                lease_until=None,
                updated_at=func.now(),
            )
            .returning(c.status)
            .execution_options(synchronize_session=False)
        )
        return str(stored)


class SqlLlmUsageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def reserve(
        self,
        *,
        case_id: UUID | None,
        provider: str,
        model: str,
        prompt_version: str,
        max_cost_usd: float,
        budget_usd: float,
        daily_budget_usd: float,
    ) -> UUID | None:
        # One transaction-scoped lock: concurrent workers cannot both pass the check.
        await self._session.execute(select(func.pg_advisory_xact_lock(_LLM_BUDGET_LOCK)))
        cost = Decimal(str(max_cost_usd))
        if await self.total_spend() + cost > Decimal(str(budget_usd)):
            return None
        today = await self._session.scalar(
            select(func.coalesce(func.sum(LlmUsageRow.cost_usd), 0)).where(
                LlmUsageRow.cost_usd > _ZERO,  # same sum; reads only ix_llm_usage_paid
                LlmUsageRow.created_at
                >= func.date_trunc("day", func.timezone("UTC", func.now())).op("AT TIME ZONE")(
                    "UTC"
                ),
            )
        )
        if Decimal(today or 0) + cost > Decimal(str(daily_budget_usd)):
            return None
        return await self._session.scalar(
            pg_insert(LlmUsageRow)
            .values(
                case_id=case_id,
                provider=provider,
                model=model,
                prompt_version=prompt_version,
                cost_usd=Decimal(str(round(max_cost_usd, 8))),
                outcome="reserved",
            )
            .returning(LlmUsageRow.id)
        )

    async def settle(
        self,
        usage_id: UUID,
        *,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        outcome: str,
    ) -> None:
        await self._session.execute(
            update(LlmUsageRow)
            .where(LlmUsageRow.id == usage_id)
            .values(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=Decimal(str(round(cost_usd, 8))),
                outcome=outcome,
            )
            .execution_options(synchronize_session=False)
        )

    async def total_spend(self) -> Decimal:
        # $0 rows (mock calls) add nothing; the predicate lets ix_llm_usage_paid serve the sum.
        total = await self._session.scalar(
            select(func.coalesce(func.sum(LlmUsageRow.cost_usd), 0)).where(
                LlmUsageRow.cost_usd > _ZERO
            )
        )
        return Decimal(total or 0)


def _case_select(c: type[InvestigationCaseRow]) -> Any:
    t, k = TransactionRow, ApiClientRow
    return (
        select(c, t.customer_token, t.created_at, k.tenant_id)
        .join(t, t.id == c.transaction_id)
        .join(k, k.id == c.client_id)
    )


def _to_case(
    r: InvestigationCaseRow,
    customer_token: str | None = None,
    payment_at: datetime | None = None,
    tenant_id: UUID | None = None,
) -> CaseRecord:
    return CaseRecord(
        id=r.id,
        transaction_id=r.transaction_id,
        client_id=r.client_id,
        decision=r.decision,
        priority=r.priority,
        status=r.status,
        summary=r.summary,
        evidence_refs=list(r.evidence_refs),
        evidence=list(r.evidence),
        llm_model=r.llm_model,
        prompt_version=r.prompt_version,
        attempts=r.attempts,
        last_error=r.last_error,
        assigned_to=r.assigned_to,
        created_at=r.created_at,
        updated_at=r.updated_at,
        due_at=r.due_at,
        current_decision=r.resolution or r.decision,
        customer_token=customer_token,
        payment_at=payment_at,
        tenant_id=tenant_id,
    )


class SqlCaseActionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: CaseActionRecord) -> None:
        await self._session.execute(
            pg_insert(CaseActionRow).values(
                case_id=record.case_id,
                actor_id=record.actor_id,
                actor_role=record.actor_role,
                action=record.action,
                note=record.note,
                from_status=record.from_status,
                to_status=record.to_status,
                correlation_id=record.correlation_id,
            )
        )

    async def list_for_case(self, case_id: UUID) -> list[CaseActionRecord]:
        rows = await self._session.scalars(
            select(CaseActionRow)
            .where(CaseActionRow.case_id == case_id)
            .order_by(CaseActionRow.created_at, CaseActionRow.id)
        )
        return [
            CaseActionRecord(
                r.case_id,
                r.actor_id,
                r.actor_role,
                r.action,
                r.note,
                r.from_status,
                r.to_status,
                r.correlation_id,
                r.created_at,
            )
            for r in rows
        ]


def _to_endpoint(r: WebhookEndpointRow) -> WebhookEndpoint:
    return WebhookEndpoint(r.id, r.client_id, r.url, list(r.events), r.status, r.created_at)


class SqlWebhookRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_endpoint(
        self, *, client_id: UUID, url: str, events: list[str]
    ) -> WebhookEndpoint:
        row = await self._session.scalar(
            pg_insert(WebhookEndpointRow)
            .values(client_id=client_id, url=url, events=events)
            .returning(WebhookEndpointRow)
        )
        assert row is not None  # noqa: S101 - INSERT ... RETURNING
        return _to_endpoint(row)

    async def list_endpoints(self, client_id: UUID) -> list[WebhookEndpoint]:
        rows = await self._session.scalars(
            select(WebhookEndpointRow)
            .where(WebhookEndpointRow.client_id == client_id)
            .order_by(WebhookEndpointRow.created_at)
        )
        return [_to_endpoint(r) for r in rows]

    async def disable_endpoint(self, endpoint_id: UUID, client_id: UUID) -> bool:
        result = await self._session.execute(
            update(WebhookEndpointRow)
            .where(WebhookEndpointRow.id == endpoint_id, WebhookEndpointRow.client_id == client_id)
            .values(status="disabled")
            .returning(WebhookEndpointRow.id)
            .execution_options(synchronize_session=False)
        )
        return result.first() is not None

    async def active_endpoints_for(self, client_id: UUID, event_type: str) -> list[WebhookEndpoint]:
        w = WebhookEndpointRow
        rows = await self._session.scalars(
            select(w).where(
                w.client_id == client_id, w.status == "active", w.events.contains([event_type])
            )
        )
        return [_to_endpoint(r) for r in rows]

    async def create_delivery(
        self,
        *,
        endpoint_id: UUID,
        event_id: UUID,
        event_type: str,
        attempt: int,
        payload: dict[str, Any],
        delay_s: float,
    ) -> bool:
        created = await self._session.scalar(
            pg_insert(WebhookDeliveryRow)
            .values(
                endpoint_id=endpoint_id,
                event_id=event_id,
                event_type=event_type,
                attempt=attempt,
                payload=payload,
                next_retry_at=func.now() + literal(timedelta(seconds=delay_s), Interval()),
            )
            .on_conflict_do_nothing(index_elements=["endpoint_id", "event_id", "attempt"])
            .returning(WebhookDeliveryRow.id)
        )
        return created is not None

    async def lease_due(self, *, limit: int, lease_s: float) -> list[DueDelivery]:
        d, w = WebhookDeliveryRow, WebhookEndpointRow
        due = (
            select(d.id)
            .join(w, w.id == d.endpoint_id)
            .where(
                ((d.status == "pending") & (d.next_retry_at <= func.now()))
                | ((d.status == "sending") & (d.lease_until < func.now())),  # abandoned
                # A disabled endpoint gets nothing more; its deliveries stay as they are.
                w.status == "active",
            )
            .order_by(d.next_retry_at)
            .limit(limit)
            .with_for_update(of=d, skip_locked=True)
        )
        leased = await self._session.execute(
            update(d)
            .where(d.id.in_(due))
            .values(
                status="sending",
                lease_until=func.now() + literal(timedelta(seconds=lease_s), Interval()),
            )
            .returning(d.id, d.endpoint_id, d.event_id, d.event_type, d.attempt, d.payload)
            .execution_options(synchronize_session=False)
        )
        rows = leased.all()
        if not rows:
            return []
        urls = dict(
            (
                await self._session.execute(
                    select(w.id, w.url).where(w.id.in_([r.endpoint_id for r in rows]))
                )
            ).all()
        )
        return [
            DueDelivery(
                r.id,
                r.endpoint_id,
                urls[r.endpoint_id],
                r.event_id,
                r.event_type,
                r.attempt,
                r.payload,
            )
            for r in rows
        ]

    async def record_result(
        self, delivery_id: UUID, *, status: str, http_status: int | None, error: str | None
    ) -> None:
        await self._session.execute(
            update(WebhookDeliveryRow)
            .where(WebhookDeliveryRow.id == delivery_id)
            .values(
                status=status,
                http_status=http_status,
                last_error=(error or None) and error[:500],
                lease_until=None,
            )
            .execution_options(synchronize_session=False)
        )

    async def redeliver_dead(
        self, delivery_id: UUID | None, *, client_id: UUID | None = None
    ) -> list[tuple[UUID, UUID, int]]:
        d, w = WebhookDeliveryRow, WebhookEndpointRow
        later = aliased(WebhookDeliveryRow)
        dead = (
            select(d.endpoint_id, d.event_id, d.event_type, d.attempt + 1, d.payload, func.now())
            .join(w, w.id == d.endpoint_id)
            .where(
                d.status == "dead",
                w.status == "active",
                ~select(later.id)
                .where(
                    later.endpoint_id == d.endpoint_id,
                    later.event_id == d.event_id,
                    later.attempt > d.attempt,
                )
                .exists(),
            )
        )
        if delivery_id is not None:
            dead = dead.where(d.id == delivery_id)
        if client_id is not None:
            dead = dead.where(w.client_id == client_id)
        rows = await self._session.execute(
            pg_insert(d)
            .from_select(
                ["endpoint_id", "event_id", "event_type", "attempt", "payload", "next_retry_at"],
                dead,
            )
            .on_conflict_do_nothing(index_elements=["endpoint_id", "event_id", "attempt"])
            .returning(d.id, d.event_id, d.attempt)
        )
        return [(r.id, r.event_id, r.attempt) for r in rows]

    async def endpoint_exists(self, endpoint_id: UUID, client_id: UUID) -> bool:
        w = WebhookEndpointRow
        found = await self._session.scalar(
            select(w.id).where(w.id == endpoint_id, w.client_id == client_id)
        )
        return found is not None

    async def list_deliveries(
        self,
        endpoint_id: UUID,
        *,
        status: str | None,
        after: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[DeliveryRecord]:
        d = WebhookDeliveryRow
        query = select(d).where(d.endpoint_id == endpoint_id)
        if status is not None:
            if status not in DELIVERY_STATUSES:
                raise ValueError(f"unknown delivery status {status!r}")
            # A literal, not a bind parameter: under a cached generic plan Postgres cannot
            # prove "status = $1" implies the partial index's "status = 'dead'".
            query = query.where(d.status == literal_column(f"'{status}'"))
        if after is not None:
            query = query.where(tuple_(d.created_at, d.id) < tuple_(*after))
        rows = await self._session.scalars(
            query.order_by(d.created_at.desc(), d.id.desc()).limit(limit)
        )
        return [_to_delivery(r) for r in rows]

    async def delivery_state(
        self, endpoint_id: UUID, delivery_id: UUID, client_id: UUID
    ) -> DeliveryState | None:
        d, w = WebhookDeliveryRow, WebhookEndpointRow
        later = aliased(WebhookDeliveryRow)
        newer = (
            select(later.id)
            .where(
                later.endpoint_id == d.endpoint_id,
                later.event_id == d.event_id,
                later.attempt > d.attempt,
            )
            .exists()
        )
        row = (
            await self._session.execute(
                select(d, w.status, newer)
                .join(w, w.id == d.endpoint_id)
                .where(d.id == delivery_id, d.endpoint_id == endpoint_id, w.client_id == client_id)
            )
        ).first()
        if row is None:
            return None
        return DeliveryState(_to_delivery(row[0]), row[1], latest=not row[2])


# A literal 0, not a bind parameter: under a cached generic plan Postgres cannot prove
# "cost_usd > $1" implies the partial index's "cost_usd > 0" (M15).
_ZERO: ColumnClause[Any] = literal_column("0")

DELIVERY_STATUSES = frozenset({"pending", "sending", "succeeded", "failed", "dead"})


def _to_delivery(r: WebhookDeliveryRow) -> DeliveryRecord:
    return DeliveryRecord(
        r.id,
        r.endpoint_id,
        r.event_id,
        r.event_type,
        r.attempt,
        r.status,
        r.http_status,
        r.last_error,
        r.next_retry_at,
        r.created_at,
    )


# websearch_to_tsquery ANDs every term; "or" keeps the same normalised lexemes but joins them
# with | so a document matching only some of the question's words can still rank (ADR-040).
_SEARCH_SQL = (
    "SELECT source_key, kind, title, ts_rank_cd(tsv, q) AS score "
    "FROM documents, (SELECT {tsquery} AS q) AS query "
    "WHERE tsv @@ q ORDER BY score DESC, source_key LIMIT :k"
)
_SEARCH: dict[str, Any] = {
    "and": text(_SEARCH_SQL.format(tsquery="websearch_to_tsquery('english', :q)")),
    "or": text(
        _SEARCH_SQL.format(
            tsquery="replace(plainto_tsquery('english', :q)::text, ' & ', ' | ')::tsquery"
        )
    ),
}


class SqlDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def content_hashes(self) -> dict[str, str]:
        rows = await self._session.execute(
            select(DocumentRow.source_key, DocumentRow.content_sha256)
        )
        return {key: sha for key, sha in rows.all()}

    @staticmethod
    def _values(doc: SourceDocument, corpus_version: str) -> dict[str, Any]:
        return {
            "source_key": doc.source_key,
            "kind": doc.kind,
            "title": doc.title,
            "body": doc.body,
            "content_sha256": doc.content_sha256,
            "corpus_version": corpus_version,
        }

    async def insert(self, docs: list[SourceDocument], *, corpus_version: str) -> None:
        if docs:
            await self._session.execute(
                pg_insert(DocumentRow), [self._values(d, corpus_version) for d in docs]
            )

    async def update(self, docs: list[SourceDocument], *, corpus_version: str) -> None:
        for doc in docs:
            await self._session.execute(
                update(DocumentRow)
                .where(DocumentRow.source_key == doc.source_key)
                .values(**self._values(doc, corpus_version), updated_at=func.now())
            )

    async def delete(self, source_keys: list[str]) -> None:
        if source_keys:
            await self._session.execute(
                delete(DocumentRow).where(DocumentRow.source_key.in_(source_keys))
            )

    async def search(self, query: str, *, mode: SearchMode, k: int) -> list[SearchHit]:
        rows = await self._session.execute(_SEARCH[mode], {"q": query, "k": k})
        return [SearchHit(key, kind, title, float(s)) for key, kind, title, s in rows.all()]

    async def term_overlap(self, query: str, source_keys: list[str]) -> float:
        sql = text(
            "WITH q AS (SELECT DISTINCT lexeme FROM unnest(to_tsvector('english', :q))), "
            "d AS (SELECT array(SELECT lexeme FROM unnest(tsv)) AS lexemes "
            "      FROM documents WHERE source_key = ANY(:keys)) "
            "SELECT coalesce(max((SELECT count(*) FROM q WHERE q.lexeme = ANY(d.lexemes))::float "
            "                    / nullif((SELECT count(*) FROM q), 0)), 0) FROM d"
        )
        result = await self._session.execute(sql, {"q": query, "keys": source_keys})
        return float(result.scalar_one())


_CHUNK_SEARCH = text(
    "SELECT chunk_id, source_key, kind, text, ts_rank_cd(tsv, q) AS score "
    "FROM chunks, (SELECT replace(plainto_tsquery('english', :q)::text, ' & ', ' | ')::tsquery"
    " AS q) AS query WHERE chunker = :chunker AND tsv @@ q "
    "AND (CAST(:kind AS text) IS NULL OR kind = :kind) "
    "ORDER BY score DESC, chunk_id LIMIT :k"
)


class SqlChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def content_hashes(self, chunker: str) -> dict[str, str]:
        rows = await self._session.execute(
            select(ChunkRow.chunk_id, ChunkRow.content_sha256).where(ChunkRow.chunker == chunker)
        )
        return {chunk_id: sha for chunk_id, sha in rows.all()}

    async def upsert(
        self,
        chunker: str,
        chunks: list[Chunk],
        embeddings: list[list[float]] | None,
        embedding_model: str | None,
    ) -> None:
        if not chunks:
            return
        if embeddings is not None and len(embeddings) != len(chunks):
            raise ValueError("one embedding per chunk")
        values = [
            {
                "chunker": chunker,
                "chunk_id": c.chunk_id,
                "source_key": c.source_key,
                "kind": c.kind,
                "ordinal": c.ordinal,
                "text": c.text,
                "title": c.title,
                "content_sha256": c.content_sha256,
                "embedding": embeddings[i] if embeddings is not None else None,
                "embedding_model": embedding_model if embeddings is not None else None,
            }
            for i, c in enumerate(chunks)
        ]
        stmt = pg_insert(ChunkRow)
        await self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=[ChunkRow.chunker, ChunkRow.chunk_id],
                set_={
                    col: stmt.excluded[col]
                    for col in (
                        "text",
                        "title",
                        "content_sha256",
                        "embedding",
                        "embedding_model",
                        "kind",
                    )
                },
            ),
            values,
        )

    async def delete(self, chunker: str, chunk_ids: list[str]) -> None:
        if chunk_ids:
            await self._session.execute(
                delete(ChunkRow).where(
                    ChunkRow.chunker == chunker, ChunkRow.chunk_id.in_(chunk_ids)
                )
            )

    async def search(
        self, query: str, *, chunker: str, k: int, kind: str | None = None
    ) -> list[ChunkHit]:
        rows = await self._session.execute(
            _CHUNK_SEARCH, {"q": query, "chunker": chunker, "k": k, "kind": kind}
        )
        return [ChunkHit(cid, key, kind, txt, float(s)) for cid, key, kind, txt, s in rows.all()]

    async def load_index(self, chunker: str, embedding_model: str) -> list[IndexedChunk]:
        rows = await self._session.execute(
            select(
                ChunkRow.chunk_id,
                ChunkRow.source_key,
                ChunkRow.kind,
                ChunkRow.text,
                ChunkRow.embedding,
            )
            .where(ChunkRow.chunker == chunker, ChunkRow.embedding_model == embedding_model)
            .order_by(ChunkRow.chunk_id)
        )
        return [
            IndexedChunk(cid, key, kind, txt, tuple(vec))
            for cid, key, kind, txt, vec in rows.all()
            if vec is not None
        ]


class SqlOverviewRepository:
    """Dashboard aggregates (M9). Tenant-scoped through api_clients unless tenant_id is None.

    Engine decisions come from ``transactions.decision`` (one per payment); analyst work
    from ``case_actions``. 24 h over 1.3 M transactions: ~50 ms for all tenants, ~5 ms for
    one (``ix_transactions_client_id_created_at``), measured 2026-12-07.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def stats(self, tenant_id: UUID | None, since: datetime) -> OverviewStats:
        t, c, a = TransactionRow, InvestigationCaseRow, CaseActionRow

        def scoped(stmt: Any, client_col: Any) -> Any:
            if tenant_id is None:
                return stmt
            return stmt.join(ApiClientRow, ApiClientRow.id == client_col).where(
                ApiClientRow.tenant_id == tenant_id
            )

        in_window = (t.created_at >= since) & t.decision.is_not(None)
        decisions = await self._session.execute(
            scoped(select(t.decision, func.count()).where(in_window), t.client_id).group_by(
                t.decision
            )
        )
        hour = func.date_trunc("hour", t.created_at).label("hour")
        hourly = await self._session.execute(
            scoped(select(hour, t.decision, func.count()).where(in_window), t.client_id)
            .group_by(hour, t.decision)
            .order_by(hour)
        )
        code = func.jsonb_array_elements_text(RiskDecisionRow.reason_codes).label("code")
        engine_rows = scoped(
            select(code, func.count())
            .select_from(RiskDecisionRow)
            .join(t, t.id == RiskDecisionRow.transaction_id)
            .where(in_window, RiskDecisionRow.decision != "approve")
            .where(~RiskDecisionRow.policy_version.like("%analyst_override")),
            t.client_id,
        )
        reasons = await self._session.execute(
            engine_rows.group_by(code).order_by(func.count().desc(), code).limit(8)
        )
        cases = await self._session.execute(
            scoped(select(c.status, func.count()), c.client_id).group_by(c.status)
        )
        actions = await self._session.execute(
            scoped(
                select(a.action, func.count())
                .select_from(a)
                .join(c, c.id == a.case_id)
                .where(a.created_at >= since),
                c.client_id,
            ).group_by(a.action)
        )
        return OverviewStats(
            decisions={str(k): int(n) for k, n in decisions.all()},
            hourly=[(h, str(d), int(n)) for h, d, n in hourly.all()],
            top_reasons=[(str(k), int(n)) for k, n in reasons.all()],
            cases_by_status={str(k): int(n) for k, n in cases.all()},
            actions={str(k): int(n) for k, n in actions.all()},
        )

    async def decision_counts(
        self, tenant_id: UUID | None, since: datetime, until: datetime
    ) -> dict[str, int]:
        t = TransactionRow
        stmt = select(t.decision, func.count()).where(
            t.created_at >= since, t.created_at < until, t.decision.is_not(None)
        )
        if tenant_id is not None:
            stmt = stmt.join(ApiClientRow, ApiClientRow.id == t.client_id).where(
                ApiClientRow.tenant_id == tenant_id
            )
        rows = await self._session.execute(stmt.group_by(t.decision))
        return {str(k): int(n) for k, n in rows.all()}


class SqlAnalystRepository:
    """The assignee directory (M14, ADR-052). The app role may insert and update rows."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, principal: Principal) -> None:
        a = AnalystRow
        stmt = pg_insert(a).values(
            user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            role=principal.role,
            email=principal.email,
        )
        await self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=[a.user_id],
                set_={
                    "tenant_id": stmt.excluded.tenant_id,
                    "role": stmt.excluded.role,
                    "email": stmt.excluded.email,
                    "last_seen_at": func.now(),
                },
            )
        )

    async def list_for_tenant(self, tenant_id: UUID | None) -> list[AnalystRecord]:
        a = AnalystRow
        # Only analysts can be assignees; admins assign themselves without a picker.
        stmt = select(a).where(a.role == "analyst").order_by(a.email.nulls_last(), a.user_id)
        if tenant_id is not None:
            stmt = stmt.where(a.tenant_id == tenant_id)
        return [_to_analyst(r) for r in await self._session.scalars(stmt)]

    async def get(self, user_id: str) -> AnalystRecord | None:
        row = await self._session.get(AnalystRow, user_id)
        return _to_analyst(row) if row else None


def _to_analyst(r: AnalystRow) -> AnalystRecord:
    return AnalystRecord(
        user_id=r.user_id,
        role=r.role,
        tenant_id=r.tenant_id,
        email=r.email,
        last_seen_at=r.last_seen_at,
    )
