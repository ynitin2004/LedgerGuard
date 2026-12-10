"""ORM table definitions (SQLAlchemy 2.x, ``Mapped[]``).

Schema rules (docs/DATA_MODEL.md): UUID keys from ``gen_random_uuid()``,
``created_at timestamptz DEFAULT now()``, money as ``amount_minor BIGINT`` +
``currency CHAR(3)``, enumerations as text + CHECK (cheaper to evolve than PG enums).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from typing import Any
from uuid import UUID

from sqlalchemy import (
    REAL,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CHAR, INET, JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from ledgerguard.infrastructure.db.base import Base


def _uuid_pk() -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ApiClientRow(Base):
    __tablename__ = "api_clients"
    __table_args__ = (CheckConstraint("status IN ('active', 'revoked')", name="status"),)

    id: Mapped[UUID] = _uuid_pk()
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    key_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    created_at: Mapped[datetime] = _created_at()


class TransactionRow(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="amount_minor_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso4217"),
        CheckConstraint(
            "status IN ('created', 'evaluated', 'settled_sim', 'failed_sim')", name="status"
        ),
        CheckConstraint(
            "decision IS NULL OR decision IN ('approve', 'decline', 'review')", name="decision"
        ),
        Index("ix_transactions_client_id_created_at", "client_id", text("created_at DESC")),
        # Feature history lookup is always tenant-scoped (M2): client first.
        Index(
            "ix_transactions_client_id_customer_token_created_at",
            "client_id",
            "customer_token",
            text("created_at DESC"),
        ),
        # Investigator merchant baseline (count, median, customer count over 30 days):
        # covering, so it is an index-only scan instead of ~3.7k heap pages per case (ADR-050).
        Index(
            "ix_transactions_client_merchant_created_at",
            "client_id",
            "merchant_id",
            text("created_at DESC"),
            postgresql_include=["amount_minor", "customer_token"],
        ),
        # Device links (M11, ADR-047): tenant first, only payments that carry a device.
        Index(
            "ix_transactions_client_device_created_at",
            "client_id",
            "device_id",
            text("created_at DESC"),
            postgresql_include=["customer_token", "status"],
            postgresql_where=text("device_id IS NOT NULL"),
        ),
        CheckConstraint(
            "email_sha256 IS NULL OR email_sha256 ~ '^[0-9a-f]{64}$'", name="email_sha256_hex"
        ),
    )

    id: Mapped[UUID] = _uuid_pk()
    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("api_clients.id"), nullable=False
    )
    merchant_id: Mapped[str] = mapped_column(Text, nullable=False)
    merchant_category: Mapped[str] = mapped_column(CHAR(4), nullable=False)
    customer_token: Mapped[str] = mapped_column(Text, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    # Risk outcome and the versions that produced it: NULL until M2 evaluates.
    decision: Mapped[str | None] = mapped_column(Text)
    risk_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 5))
    policy_version: Mapped[str | None] = mapped_column(Text)
    rules_version: Mapped[str | None] = mapped_column(Text)
    model_version: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(String(128))
    # Optional synthetic identifiers (M11, ADR-047); opaque tokens, no raw personal data.
    device_id: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    email_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    card_fingerprint: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class IdempotencyRecordRow(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        PrimaryKeyConstraint("client_id", "key"),
        Index("ix_idempotency_records_expires_at", "expires_at"),
    )

    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("api_clients.id"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    # NULL only inside the claiming transaction; set before it commits.
    response_status: Mapped[int | None] = mapped_column(SmallInteger)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEventRow(Base):
    """Append-only: the app role has INSERT/SELECT only (migration 0002)."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_resource_type_resource_id", "resource_type", "resource_id"),
    )

    id: Mapped[UUID] = _uuid_pk()
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    resource_type: Mapped[str] = mapped_column(Text, nullable=False)
    resource_id: Mapped[str] = mapped_column(Text, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128))
    # "metadata" is reserved on declarative classes, hence the attribute name.
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _created_at()


class RiskDecisionRow(Base):
    """One evaluation of a transaction. Never updated: overrides add a new row (plan A6).

    ``feature_snapshot`` + the three versions are enough to recompute ``decision``,
    ``score`` and ``model_score`` exactly (replay test).
    """

    __tablename__ = "risk_decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('approve', 'decline', 'review')", name="decision"),
        CheckConstraint("score >= 0 AND score <= 1", name="score_range"),
        CheckConstraint("model_score >= 0 AND model_score <= 1", name="model_score_range"),
        Index("ix_risk_decisions_transaction_id", "transaction_id"),
    )

    id: Mapped[UUID] = _uuid_pk()
    transaction_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("transactions.id"), nullable=False
    )
    rules_version: Mapped[str] = mapped_column(Text, nullable=False)
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    thresholds_version: Mapped[str] = mapped_column(Text, nullable=False)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    model_score: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    feature_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class ModelRegistryRow(Base):
    """Registered model artifacts. One may be active and one shadow (partial unique indexes).

    The shadow model (M12, ADR-048) scores decisions after the fact in the shadow-scorer
    worker; it is never an input to a decision.
    """

    __tablename__ = "model_registry"
    __table_args__ = (
        Index(
            "uq_model_registry_single_active",
            "active",
            unique=True,
            postgresql_where=text("active"),
        ),
        Index(
            "uq_model_registry_single_shadow",
            "shadow",
            unique=True,
            postgresql_where=text("shadow"),
        ),
        CheckConstraint("NOT (active AND shadow)", name="not_active_and_shadow"),
    )

    model_version: Mapped[str] = mapped_column(Text, primary_key=True)
    algo: Mapped[str] = mapped_column(Text, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    artifact_path: Mapped[str] = mapped_column(Text, nullable=False)
    # The full artifact lives in the database, so serving and replay never depend on
    # files on the API host; the hash ties it to the file in models/.
    artifact: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    active: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    shadow: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    # When the row last became active; rollback returns to the latest earlier one.
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class ShadowScoreRow(Base):
    """A shadow model's score for one decision (M12). Append-only; never read to decide."""

    __tablename__ = "shadow_scores"
    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 1", name="score_range"),
        Index("ix_shadow_scores_model_version_created_at", "model_version", "created_at"),
    )

    risk_decision_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("risk_decisions.id"), primary_key=True
    )
    model_version: Mapped[str] = mapped_column(
        Text, ForeignKey("model_registry.model_version"), primary_key=True
    )
    score: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    created_at: Mapped[datetime] = _created_at()


class OutboxEventRow(Base):
    """Transactional outbox (plan s.6): written in the same transaction as the business row.

    The publisher sends unpublished rows in creation order and stamps ``published_at``
    after the broker acknowledges them. A crash between the two re-sends the row: that
    duplicate is expected, and consumers deduplicate it by ``event_id``.
    """

    __tablename__ = "outbox_events"
    __table_args__ = (
        Index(
            "ix_outbox_events_unpublished",
            "created_at",
            postgresql_where=text("published_at IS NULL"),
        ),
        # Retention scans (M6): oldest published rows first.
        Index(
            "ix_outbox_events_published_at",
            "published_at",
            postgresql_where=text("published_at IS NOT NULL"),
        ),
    )

    event_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    aggregate_type: Mapped[str] = mapped_column(Text, nullable=False)
    aggregate_id: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    schema_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = _created_at()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)


class ConsumerInboxRow(Base):
    """Per-consumer dedup record, inserted in the consumer's transaction with its effects."""

    __tablename__ = "consumer_inbox"
    __table_args__ = (
        PrimaryKeyConstraint("consumer_name", "event_id"),
        Index("ix_consumer_inbox_processed_at", "processed_at"),  # retention scans (M6)
    )

    consumer_name: Mapped[str] = mapped_column(Text, nullable=False)
    event_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InvestigationCaseRow(Base):
    """One case per review/decline transaction. The AI summary is advisory data only."""

    __tablename__ = "investigation_cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'summarizing', 'summarized', 'needs_review', 'escalated', "
            "'closed')",
            name="status",
        ),
        CheckConstraint("decision IN ('review', 'decline')", name="decision"),
        Index(
            "ix_investigation_cases_status_priority_created_at", "status", "priority", "created_at"
        ),
        # The worker's lease query (open, or summarizing with an expired lease) in queue
        # order; the index above cannot serve its OR, which meant a full scan per poll.
        Index(
            "ix_investigation_cases_claimable",
            "priority",
            "created_at",
            postgresql_where=text("status IN ('open', 'summarizing')"),
        ),
        CheckConstraint(
            "resolution IS NULL OR resolution IN ('approve', 'decline')", name="resolution"
        ),
        # M14: the queue's "approved/declined after review" tabs; few rows, queue order.
        Index(
            "ix_investigation_cases_resolution",
            "resolution",
            "priority",
            "created_at",
            postgresql_where=text("resolution IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = _uuid_pk()
    transaction_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("transactions.id"), nullable=False, unique=True
    )
    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("api_clients.id"), nullable=False
    )
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    evidence_refs: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    llm_model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_to: Mapped[str | None] = mapped_column(Text)
    # M14 (ADR-052): set when the case opens (created_at + SLA by priority); nullable
    # only so the column could be added and backfilled without a table rewrite.
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # M14: the analyst's override when approve/decline closed the case. Overrides are only
    # made through these actions, so COALESCE(resolution, decision) is the transaction's
    # current decision without reading risk_decisions per row.
    resolution: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _created_at()


class AnalystRow(Base):
    """Console users seen with a verified token (M14, ADR-052): the assignee directory.

    Recorded from the token's claims on a user's first request (and when role, tenant or
    email change), so the API never needs a Supabase admin key. Admins have no tenant.
    """

    __tablename__ = "analysts"
    __table_args__ = (
        CheckConstraint("role IN ('analyst', 'admin')", name="role"),
        CheckConstraint("role = 'admin' OR tenant_id IS NOT NULL", name="analyst_has_tenant"),
        Index("ix_analysts_tenant_id", "tenant_id"),
    )

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    role: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = _created_at()
    last_seen_at: Mapped[datetime] = _created_at()


class LlmUsageRow(Base):
    """Every LLM call (and reservation): the budget ledger (ADR-035)."""

    __tablename__ = "llm_usage"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('reserved', 'ok', 'invalid', 'timeout', 'error')", name="outcome"
        ),
        CheckConstraint("cost_usd >= 0", name="cost_non_negative"),
        # Budget sums read only rows that cost money (mock calls are $0), ADR-050.
        Index(
            "ix_llm_usage_paid",
            "created_at",
            postgresql_include=["cost_usd"],
            postgresql_where=text("cost_usd > 0"),
        ),
    )

    id: Mapped[UUID] = _uuid_pk()
    case_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("investigation_cases.id")
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    input_tokens: Mapped[int] = mapped_column(nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 8), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False, server_default="reserved")
    created_at: Mapped[datetime] = _created_at()


class CaseActionRow(Base):
    """Analyst actions on a case. Append-only for the app role (M5)."""

    __tablename__ = "case_actions"
    __table_args__ = (
        CheckConstraint(
            "action IN ('assign', 'approve', 'decline', 'escalate', 'note')", name="action"
        ),
        Index("ix_case_actions_case_id_created_at", "case_id", "created_at"),
    )

    id: Mapped[UUID] = _uuid_pk()
    case_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("investigation_cases.id"), nullable=False
    )
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_role: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    from_status: Mapped[str] = mapped_column(Text, nullable=False)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = _created_at()


class LabelRow(Base):
    """An outcome of a payment, possibly carrying a fraud/legit label (M13, ADR-051).

    Append-only for the app role: a correction is a new row. ``available_at`` is when the
    platform learned it, set by the server for live outcomes.
    """

    __tablename__ = "labels"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('chargeback', 'confirmed_fraud', 'confirmed_legit', 'refund', "
            "'dispute_opened', 'analyst_disposition')",
            name="kind",
        ),
        CheckConstraint("source IN ('merchant', 'analyst', 'generator')", name="source"),
        # The label follows from the kind; only an analyst disposition carries its own.
        CheckConstraint(
            "(kind IN ('chargeback', 'confirmed_fraud') AND label IS NOT DISTINCT FROM 'fraud') "
            "OR (kind = 'confirmed_legit' AND label IS NOT DISTINCT FROM 'legit') "
            "OR (kind IN ('refund', 'dispute_opened') AND label IS NULL) "
            "OR (kind = 'analyst_disposition' AND label IS NOT NULL "
            "AND label IN ('fraud', 'legit'))",
            name="label_matches_kind",
        ),
        CheckConstraint("available_at >= occurred_at", name="available_after_occurred"),
        # Analyst rows only from case actions, and case actions only as analyst rows.
        CheckConstraint(
            "(source = 'analyst') = (kind = 'analyst_disposition')", name="analyst_source"
        ),
        UniqueConstraint("client_id", "source", "external_id"),
        Index("ix_labels_client_id_available_at", "client_id", "available_at"),
        Index("ix_labels_transaction_id", "transaction_id"),
    )

    id: Mapped[UUID] = _uuid_pk()
    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("api_clients.id"), nullable=False
    )
    transaction_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("transactions.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    recorded_at: Mapped[datetime] = _created_at()


_METRICS = ("precision_flag", "recall_flag", "precision_decline", "recall_decline", "pr_auc")


class ModelMetricSnapshotRow(Base):
    """One model's metrics for one week of payments, as computed in one run (M13, ADR-051).

    Append-only: a week's numbers change as labels arrive, so every run adds rows and the
    history of what was known when is kept. ``run_id`` groups one run's rows.
    """

    __tablename__ = "model_metric_snapshots"
    __table_args__ = (
        CheckConstraint("role IN ('active', 'shadow')", name="role"),
        CheckConstraint(
            "frauds >= 0 AND declined >= 0 AND frauds <= payments "
            "AND declined <= flagged AND flagged <= payments",
            name="counts",
        ),
        CheckConstraint(
            " AND ".join(f"({m} IS NULL OR ({m} >= 0 AND {m} <= 1))" for m in _METRICS),
            name="metric_range",
        ),
        CheckConstraint("maturity_days >= 0", name="maturity_days"),
        UniqueConstraint("run_id", "model_version", "week_start"),
        Index("ix_model_metric_snapshots_client_id_computed_at", "client_id", "computed_at"),
    )

    id: Mapped[UUID] = _uuid_pk()
    run_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("api_clients.id"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(
        Text, ForeignKey("model_registry.model_version"), nullable=False
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    rules_version: Mapped[str] = mapped_column(Text, nullable=False)
    thresholds_version: Mapped[str] = mapped_column(Text, nullable=False)
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    maturity_days: Mapped[int] = mapped_column(Integer, nullable=False)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    payments: Mapped[int] = mapped_column(Integer, nullable=False)
    frauds: Mapped[int] = mapped_column(Integer, nullable=False)
    flagged: Mapped[int] = mapped_column(Integer, nullable=False)
    declined: Mapped[int] = mapped_column(Integer, nullable=False)
    precision_flag: Mapped[float | None] = mapped_column(Double)
    recall_flag: Mapped[float | None] = mapped_column(Double)
    precision_decline: Mapped[float | None] = mapped_column(Double)
    recall_decline: Mapped[float | None] = mapped_column(Double)
    pr_auc: Mapped[float | None] = mapped_column(Double)
    degraded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    computed_at: Mapped[datetime] = _created_at()


class WebhookEndpointRow(Base):
    """A merchant's webhook URL. The signing secret is derived, never stored (ADR-037)."""

    __tablename__ = "webhook_endpoints"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled')", name="status"),
        Index("ix_webhook_endpoints_client_id", "client_id"),
    )

    id: Mapped[UUID] = _uuid_pk()
    client_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("api_clients.id"), nullable=False
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    events: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    created_at: Mapped[datetime] = _created_at()


class WebhookDeliveryRow(Base):
    """One row per delivery attempt; the history is the delivery log (plan s.6)."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        UniqueConstraint("endpoint_id", "event_id", "attempt"),
        CheckConstraint(
            "status IN ('pending', 'sending', 'succeeded', 'failed', 'dead')", name="status"
        ),
        Index("ix_webhook_deliveries_status_next_retry_at", "status", "next_retry_at"),
        # Merchant delivery log (M15): newest first per endpoint, keyset-paged; the
        # partial one serves the common "what is dead?" filter without a long scan.
        Index("ix_webhook_deliveries_endpoint_created_at", "endpoint_id", "created_at", "id"),
        Index(
            "ix_webhook_deliveries_endpoint_dead",
            "endpoint_id",
            "created_at",
            "id",
            postgresql_where=text("status = 'dead'"),
        ),
    )

    id: Mapped[UUID] = _uuid_pk()
    endpoint_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("webhook_endpoints.id"), nullable=False
    )
    event_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    attempt: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    last_error: Mapped[str | None] = mapped_column(Text)
    next_retry_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class DocumentRow(Base):
    """Retrieval corpus (M7): one handbook section, glossary entry or case note per row.

    ``tsv`` is generated by Postgres (title weighted A, body B), so it can never drift from
    the text; the GIN index serves the ``tsvector`` baseline (ADR-040). Written only by the
    owner (``scripts/ingest_corpus.py``); the app role reads.
    """

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("kind IN ('handbook', 'glossary', 'case_note')", name="kind"),
        Index("ix_documents_tsv", "tsv", postgresql_using="gin"),
    )

    id: Mapped[UUID] = _uuid_pk()
    source_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    corpus_version: Mapped[str] = mapped_column(Text, nullable=False)
    tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english'::regconfig, title), 'A') || "
            "setweight(to_tsvector('english'::regconfig, body), 'B')",
            persisted=True,
        ),
    )
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _created_at()


class ChunkRow(Base):
    """Retrieval chunks (M8): one row per chunk per chunker, so chunkers can be compared
    side by side. ``tsv`` serves lexical search; ``embedding`` (a plain ``real[]``, no
    pgvector: ADR-040) is loaded into memory for dense search. Owner writes, app reads.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        PrimaryKeyConstraint("chunker", "chunk_id"),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index("ix_chunks_source_key", "source_key"),
    )

    chunker: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_key: Mapped[str] = mapped_column(
        Text, ForeignKey("documents.source_key", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    # Title weighted A, text B, as for documents in M7 (ADR-044 step 2).
    tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english'::regconfig, title), 'A') || "
            "setweight(to_tsvector('english'::regconfig, text), 'B')",
            persisted=True,
        ),
    )
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(REAL))
    embedding_model: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
