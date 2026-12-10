"""Repository and Unit of Work protocols, plus the plain records they exchange.

Infrastructure (``infrastructure/db``) implements these; use cases depend only on them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from types import TracebackType
from typing import Any, Protocol, Self
from uuid import UUID

from ledgerguard.domain.labels import Label, LabelEvent, LabelSource, OutcomeKind
from ledgerguard.domain.transactions import NewTransaction, Transaction
from ledgerguard.events.schemas import Envelope
from ledgerguard.investigation.evidence import (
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
from ledgerguard.risk.engine import RiskEngine, RiskOutcome
from ledgerguard.risk.features import (
    DeviceHistoryItem,
    FeatureSnapshot,
    HistoryItem,
    VelocityCounts,
)
from ledgerguard.risk.model import LogisticModel
from ledgerguard.risk.monitoring import WeekMetrics
from ledgerguard.risk.tree_model import ScoringModel


@dataclass(frozen=True, slots=True)
class ApiClient:
    id: UUID
    tenant_id: UUID
    name: str
    status: str


@dataclass(frozen=True, slots=True)
class IdempotencyRecord:
    """A completed (committed) idempotent request."""

    request_hash: str
    response_status: int
    response_body: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ClaimResult:
    """Outcome of claiming an idempotency key.

    Exactly one is set: ``now`` (this request owns the key; the transaction's database
    timestamp, returned by the claim itself to save a round trip) or ``existing``.
    """

    now: datetime | None
    existing: IdempotencyRecord | None


@dataclass(frozen=True, slots=True)
class AuditEvent:
    actor: str
    action: str
    resource_type: str
    resource_id: str
    correlation_id: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


class ApiClientRepository(Protocol):
    async def get_active_by_key_hash(self, key_hash: str) -> ApiClient | None: ...

    async def add(self, *, tenant_id: UUID, name: str, key_hash: str) -> ApiClient: ...

    async def list_all(self) -> list[ApiClient]: ...

    async def set_status(self, client_id: UUID, status: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class CustomerHistory:
    """A customer's recent transactions plus the database clock they were read at.

    ``now`` is the transaction timestamp (Postgres ``now()``), so feature windows, the
    new row's ``created_at`` and Redis window bounds all use one clock.
    """

    now: datetime
    items: list[HistoryItem]


@dataclass(frozen=True, slots=True)
class RiskDecisionRecord:
    id: UUID
    transaction_id: UUID
    outcome: RiskOutcome
    feature_snapshot: FeatureSnapshot
    evidence_refs: list[str]


@dataclass(frozen=True, slots=True)
class StoredRiskDecision:
    id: UUID
    transaction_id: UUID
    decision: str
    score: Decimal
    model_score: Decimal
    reason_codes: list[str]
    rules_version: str
    model_version: str
    thresholds_version: str
    policy_version: str
    feature_snapshot: dict[str, Any]
    evidence_refs: list[str]
    created_at: datetime


class TransactionRepository(Protocol):
    async def add(
        self,
        *,
        client_id: UUID,
        new: NewTransaction,
        correlation_id: str | None,
        outcome: RiskOutcome,
    ) -> Transaction: ...

    async def get_for_client(self, transaction_id: UUID, client_id: UUID) -> Transaction | None: ...

    async def recent_history(
        self, *, client_id: UUID, customer_token: str, now: datetime, limit: int
    ) -> CustomerHistory: ...

    async def device_history(
        self, *, client_id: UUID, device_id: str, now: datetime, limit: int
    ) -> list[DeviceHistoryItem]:
        """The device's transactions in this tenant (any customer), newest window only."""
        ...

    async def payments_between(
        self, *, client_id: UUID, since: datetime | None, until: datetime
    ) -> list[PaymentRecord]:
        """The client's payments with ``since <= created_at <= until`` (dataset builder)."""
        ...


class RiskDecisionRepository(Protocol):
    async def add(self, record: RiskDecisionRecord) -> None: ...

    async def list_for_transaction(self, transaction_id: UUID) -> list[StoredRiskDecision]: ...

    async def transaction_ids(self, limit: int | None) -> list[UUID]: ...

    async def feature_snapshot(self, risk_decision_id: UUID) -> dict[str, Any] | None:
        """The stored features of one decision (shadow scoring, M12)."""
        ...

    async def add_override(
        self, original: StoredRiskDecision, decision: str, actor_id: str
    ) -> UUID:
        """New decision row copying the original's versions and snapshot (never an update)."""
        ...


class ShadowScoreRepository(Protocol):
    async def add(self, risk_decision_id: UUID, model_version: str, score: float) -> bool:
        """Append a shadow score; False if this decision already has one from this model."""
        ...


@dataclass(frozen=True, slots=True)
class NewLabel:
    """An outcome to append (M13, ADR-051). ``label`` must match ``kind`` (domain rule)."""

    client_id: UUID
    transaction_id: UUID
    kind: OutcomeKind
    label: Label | None
    source: LabelSource
    external_id: str
    # None: now, by the database clock (also what ``available_at`` gets).
    occurred_at: datetime | None
    actor: str | None = None


@dataclass(frozen=True, slots=True)
class StoredLabel:
    id: UUID
    client_id: UUID
    transaction_id: UUID
    kind: OutcomeKind
    label: Label | None
    source: LabelSource
    external_id: str
    occurred_at: datetime
    available_at: datetime
    recorded_at: datetime
    actor: str | None


class LabelRepository(Protocol):
    """Append-only outcomes. ``available_at`` is the database time of the insert."""

    async def add(self, new: NewLabel) -> StoredLabel | None:
        """Append; None if this client already has ``external_id`` from this source."""
        ...

    async def events_for_client(
        self, client_id: UUID, *, available_by: datetime
    ) -> dict[str, list[LabelEvent]]:
        """Labels known by ``available_by``, per transaction id, in the order recorded."""
        ...


@dataclass(frozen=True, slots=True)
class MetricSnapshot:
    """One model's metrics for one week, from one run (M13, ADR-051)."""

    run_id: UUID
    client_id: UUID
    model_version: str
    role: str  # active | shadow
    rules_version: str
    thresholds_version: str
    cutoff: datetime
    maturity_days: int
    week: WeekMetrics
    computed_at: datetime | None = None  # set by the database


class MetricSnapshotRepository(Protocol):
    """Append-only metric history."""

    async def add_many(self, snapshots: list[MetricSnapshot]) -> None: ...

    async def latest_runs(self, client_id: UUID, *, runs: int) -> list[MetricSnapshot]:
        """Every row of the client's newest ``runs`` runs, newest run first, then by model
        and week."""
        ...

    async def clients_with_runs(self, tenant_id: UUID | None) -> list[tuple[UUID, str, datetime]]:
        """(client id, client name, newest computed_at) for clients with snapshots, newest
        first; ``tenant_id`` None = every tenant (M14 Models page)."""
        ...


class ModelRegistryRepository(Protocol):
    """Only logistic models decide or replay (``get_active``/``get``); any registered
    algorithm may be the shadow model (M12, ADR-048)."""

    async def get_active(self) -> LogisticModel | None: ...

    async def active_version(self) -> str | None:
        """The active version only (cheap: hot activation polls it)."""
        ...

    async def shadow_version(self) -> str | None: ...

    async def lock_roles(self) -> None:
        """Serialise changes to the active/shadow roles until the transaction ends, so
        concurrent activations or rollbacks run one after the other (M12)."""
        ...

    async def get(self, model_version: str) -> LogisticModel | None: ...

    async def get_any(self, model_version: str) -> ScoringModel | None: ...

    async def get_shadow(self) -> ScoringModel | None: ...

    async def register(
        self,
        model: ScoringModel,
        *,
        artifact_path: str,
        trained_at: datetime,
        activate: bool,
        shadow: bool = False,
    ) -> None: ...

    async def activate(self, model_version: str) -> None:
        """Raises UnknownModelError, or ModelNotServableError for a tree model."""
        ...

    async def set_shadow(self, model_version: str | None) -> None:
        """Make ``model_version`` the only shadow model (``None``: no shadow model).

        Raises UnknownModelError, or ModelRoleError for the active model; either way the
        current shadow is kept.
        """
        ...

    async def previously_active(self) -> str | None:
        """The most recently activated version other than the active one (rollback)."""
        ...

    async def list_models(self) -> list[ModelSummary]: ...


class VelocityStore(Protocol):
    """Per-customer payment-time windows (Redis). Every method may raise on outage."""

    async def counts(
        self, client_id: UUID, customer_token: str, now: datetime
    ) -> VelocityCounts | None:
        """Window counts, or None when the window is not known to be complete."""
        ...

    async def rebuild(
        self,
        client_id: UUID,
        customer_token: str,
        entries: list[tuple[str, datetime]],
    ) -> None: ...

    async def record(
        self, client_id: UUID, customer_token: str, transaction_id: str, at: datetime
    ) -> None: ...

    async def invalidate(self, client_id: UUID, customer_token: str) -> None: ...


@dataclass(frozen=True, slots=True)
class OutboxMessage:
    envelope: Envelope
    attempt_count: int


@dataclass(frozen=True, slots=True)
class OutboxBacklog:
    unpublished: int
    oldest_age_s: float | None


class OutboxRepository(Protocol):
    async def add(self, envelope: Envelope, *, aggregate_type: str) -> None: ...

    async def claim_batch(self, limit: int) -> list[OutboxMessage]:
        """Oldest unpublished rows, locked FOR UPDATE SKIP LOCKED (parallel publishers)."""
        ...

    async def mark_published(self, event_ids: list[UUID]) -> None: ...

    async def mark_failed(self, event_id: UUID, error: str) -> None: ...

    async def backlog(self) -> OutboxBacklog: ...

    async def delete_published_before(self, cutoff: datetime, *, limit: int) -> int:
        """Retention (M6): delete up to ``limit`` rows published before ``cutoff``."""
        ...


class InboxRepository(Protocol):
    async def record(self, consumer_name: str, event_id: UUID) -> bool:
        """True the first time this consumer sees the event; False for a duplicate."""
        ...

    async def record_many(self, consumer_name: str, event_ids: list[UUID]) -> set[UUID]:
        """Record a batch in one statement; returns the ids seen for the first time."""
        ...

    async def delete_processed_before(self, cutoff: datetime, *, limit: int) -> int:
        """Retention (M6): forget dedup rows older than any redelivery can be."""
        ...


# --- M4: AI investigation ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class LLMTimeoutError(Exception):
    """The provider did not answer in time (it may still bill for the request)."""


class LLMError(Exception):
    """The provider refused or failed. The message never contains credentials.

    ``input_tokens``/``output_tokens`` are set when the provider billed the request
    (e.g. HTTP 200 with truncated or empty content), so the budget ledger stays exact.
    """

    def __init__(self, message: str, *, input_tokens: int = 0, output_tokens: int = 0) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class LLMClient(Protocol):
    @property
    def provider(self) -> str: ...

    @property
    def model(self) -> str: ...

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any], max_output_tokens: int
    ) -> LLMResponse: ...


@dataclass(frozen=True, slots=True)
class EvidenceFacts:
    payment: PaymentFacts
    decision: DecisionFacts
    prior: list[PriorPayment]
    merchant: MerchantStats
    device: DeviceLink | None = None


@dataclass(frozen=True, slots=True)
class RelatedLink:
    """One customer seen on one device (an edge of the related-entities graph)."""

    device_id: str
    customer_token: str
    payments: int
    failed: int
    last_seen: datetime


@dataclass(frozen=True, slots=True)
class RelatedGraph:
    customer_token: str
    device_id: str | None
    as_of: datetime
    links: list[RelatedLink]
    truncated: bool


@dataclass(frozen=True, slots=True)
class LeasedCase:
    id: UUID
    evidence: list[dict[str, Any]]
    attempts: int


class CaseRepository(Protocol):
    async def gather_evidence(
        self, transaction_id: UUID, risk_decision_id: UUID
    ) -> EvidenceFacts | None: ...

    async def related(
        self, transaction_id: UUID, *, max_devices: int, max_customers: int
    ) -> RelatedGraph | None:
        """The payer's devices and every customer on them: one API client, 30 days."""
        ...

    async def open_case(
        self,
        *,
        transaction_id: UUID,
        client_id: UUID,
        decision: str,
        priority: int,
        evidence: list[dict[str, Any]],
    ) -> bool:
        """Create the case; False if the transaction already has one (idempotent)."""
        ...

    async def lease(self, *, limit: int, lease_s: float) -> list[LeasedCase]:
        """Claim open (or abandoned) cases for summarising: FOR UPDATE SKIP LOCKED."""
        ...

    async def list_for_tenant(
        self,
        tenant_id: UUID | None,
        filters: CaseFilters,
        after: tuple[int, datetime, UUID] | None,
        limit: int,
    ) -> list[CaseRecord]:
        """Queue order (priority, created_at, id); tenant None = all tenants (admin)."""
        ...

    async def get_for_tenant(
        self, case_id: UUID, tenant_id: UUID | None, *, for_update: bool = False
    ) -> CaseRecord | None: ...

    async def set_status(
        self,
        case_id: UUID,
        status: str,
        assigned_to: str | None,
        resolution: str | None = None,
        *,
        unassign: bool = False,
    ) -> None:
        """``resolution``: the override decision when approve/decline closes the case;
        ``unassign`` clears the assignee (escalation, M14)."""
        ...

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
        """Store the summary outcome; returns the case status afterwards. The status only
        changes while the case is still `summarizing` (an analyst's action wins)."""
        ...


class LlmUsageRepository(Protocol):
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
        """Serialised budget check: record a reservation of ``max_cost_usd`` if both the
        all-time total stays within ``budget_usd`` and today's (UTC) spend within
        ``daily_budget_usd``; None (and no row) if either would not."""
        ...

    async def settle(
        self,
        usage_id: UUID,
        *,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        outcome: str,
    ) -> None: ...

    async def total_spend(self) -> Decimal: ...


# --- M5: analyst API, webhooks, admin -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Principal:
    """An authenticated analyst or admin (from a verified JWT). tenant_id None = all tenants."""

    user_id: str
    role: str
    tenant_id: UUID | None
    email: str | None = None  # display only (assignee picker); never used to authorise


@dataclass(frozen=True, slots=True)
class AnalystRecord:
    """A console user seen with a verified token (M14, ADR-052)."""

    user_id: str
    role: str
    tenant_id: UUID | None
    email: str | None
    last_seen_at: datetime


class AnalystRepository(Protocol):
    async def record(self, principal: Principal) -> None:
        """Insert or refresh the caller's row (role, tenant, email, last seen)."""
        ...

    async def list_for_tenant(self, tenant_id: UUID | None) -> list[AnalystRecord]:
        """Analysts (role analyst) of one tenant; None = of every tenant (admin view)."""
        ...

    async def get(self, user_id: str) -> AnalystRecord | None: ...


@dataclass(frozen=True, slots=True)
class CaseRecord:
    id: UUID
    transaction_id: UUID
    client_id: UUID
    decision: str
    priority: int
    status: str
    summary: dict[str, Any] | None
    evidence_refs: list[str]
    evidence: list[dict[str, Any]]
    llm_model: str | None
    prompt_version: str | None
    attempts: int
    last_error: str | None
    assigned_to: str | None
    created_at: datetime
    updated_at: datetime
    # M14 (ADR-052)
    due_at: datetime | None = None
    current_decision: str | None = None  # the analyst's override if any, else the engine's
    customer_token: str | None = None
    payment_at: datetime | None = None
    tenant_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class CaseFilters:
    status: str | None = None
    priority: int | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
    current_decision: str | None = None  # M14: e.g. "approve" = approved after review


@dataclass(frozen=True, slots=True)
class CaseActionRecord:
    case_id: UUID
    actor_id: str
    actor_role: str
    action: str
    note: str | None
    from_status: str
    to_status: str
    correlation_id: str | None
    created_at: datetime | None = None


class CaseActionRepository(Protocol):
    async def add(self, record: CaseActionRecord) -> None: ...

    async def list_for_case(self, case_id: UUID) -> list[CaseActionRecord]: ...


@dataclass(frozen=True, slots=True)
class WebhookEndpoint:
    id: UUID
    client_id: UUID
    url: str
    events: list[str]
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class DueDelivery:
    id: UUID
    endpoint_id: UUID
    url: str
    event_id: UUID
    event_type: str
    attempt: int
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    """One delivery attempt as the merchant sees it (no payload: the event id is enough)."""

    id: UUID
    endpoint_id: UUID
    event_id: UUID
    event_type: str
    attempt: int
    status: str
    http_status: int | None
    last_error: str | None
    next_retry_at: datetime
    created_at: datetime


@dataclass(frozen=True, slots=True)
class DeliveryState:
    record: DeliveryRecord
    endpoint_status: str
    latest: bool  # no later attempt of the same event exists


class WebhookRepository(Protocol):
    async def create_endpoint(
        self, *, client_id: UUID, url: str, events: list[str]
    ) -> WebhookEndpoint: ...

    async def list_endpoints(self, client_id: UUID) -> list[WebhookEndpoint]: ...

    async def disable_endpoint(self, endpoint_id: UUID, client_id: UUID) -> bool: ...

    async def active_endpoints_for(
        self, client_id: UUID, event_type: str
    ) -> list[WebhookEndpoint]: ...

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
        """Schedule an attempt; False if it already exists (idempotent)."""
        ...

    async def lease_due(self, *, limit: int, lease_s: float) -> list[DueDelivery]: ...

    async def record_result(
        self, delivery_id: UUID, *, status: str, http_status: int | None, error: str | None
    ) -> None: ...

    async def redeliver_dead(
        self, delivery_id: UUID | None, *, client_id: UUID | None = None
    ) -> list[tuple[UUID, UUID, int]]:
        """Schedule one more attempt, due now, for a dead delivery (None = every dead one).
        Only the latest attempt of an event, only for active endpoints (of ``client_id``
        when given); idempotent. Returns (new delivery id, event id, attempt) per
        scheduled attempt."""
        ...

    async def endpoint_exists(self, endpoint_id: UUID, client_id: UUID) -> bool: ...

    async def list_deliveries(
        self,
        endpoint_id: UUID,
        *,
        status: str | None,
        after: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[DeliveryRecord]:
        """Newest first; ``after`` is the (created_at, id) of the last row already seen."""
        ...

    async def delivery_state(
        self, endpoint_id: UUID, delivery_id: UUID, client_id: UUID
    ) -> DeliveryState | None:
        """None if the delivery is not on this client's endpoint."""
        ...


@dataclass(frozen=True, slots=True)
class ModelSummary:
    model_version: str
    algo: str
    trained_at: datetime
    active: bool
    metrics: dict[str, Any]
    shadow: bool = False
    activated_at: datetime | None = None


class ModelNotServableError(Exception):
    """The model may not decide payments: only logistic models are served (ADR-048)."""


class UnknownModelError(LookupError):
    """No registered model has this version."""


class ModelRoleError(Exception):
    """The requested role conflicts with the model's current one (e.g. shadow the active)."""


class RiskEngineSource(Protocol):
    async def current(self) -> RiskEngine:
        """The engine for new decisions; raises RiskEngineUnavailableError if none."""
        ...


class DependencyUnavailableError(Exception):
    """A shared dependency (e.g. Redis) is down for every message, not just this one.

    Consumers pause and retry the same batch instead of spending its retry attempts, so
    an outage never dead-letters healthy events (M6 chaos finding, ADR-039).
    """


class RiskEngineUnavailableError(Exception):
    """No usable rules/model/policy triple (e.g. no active model registered)."""


class IdempotencyRepository(Protocol):
    async def claim(
        self, *, client_id: UUID, key: str, request_hash: str, ttl: timedelta
    ) -> ClaimResult:
        """Reserve ``key`` for this request.

        ``now`` is set when this caller owns the key (new, or the previous record had
        expired); otherwise ``existing`` holds the live record. A concurrent uncommitted claim for
        the same key blocks until that transaction ends: the primary key, not an
        application lock, serialises duplicates (plan A2).
        """
        ...

    async def complete(
        self, *, client_id: UUID, key: str, response_status: int, response_body: dict[str, Any]
    ) -> None: ...

    async def delete_expired(self, *, limit: int) -> int: ...


class AuditRepository(Protocol):
    async def add(self, event: AuditEvent) -> None: ...


class DocumentRepository(Protocol):
    """The retrieval corpus (M7). Writes are owner-only; searches run as the app role."""

    async def content_hashes(self) -> dict[str, str]:
        """source_key -> content_sha256 for every stored document."""
        ...

    async def insert(self, docs: list[SourceDocument], *, corpus_version: str) -> None: ...

    async def update(self, docs: list[SourceDocument], *, corpus_version: str) -> None: ...

    async def delete(self, source_keys: list[str]) -> None: ...

    async def search(self, query: str, *, mode: SearchMode, k: int) -> list[SearchHit]: ...

    async def term_overlap(self, query: str, source_keys: list[str]) -> float:
        """Best share of the query's stemmed terms found in one of these documents (evals)."""
        ...


class ChunkRepository(Protocol):
    """Retrieval chunks per chunker (M8). Writes are owner-only; reads run as the app role."""

    async def content_hashes(self, chunker: str) -> dict[str, str]:
        """chunk_id -> content_sha256 for one chunker."""
        ...

    async def upsert(
        self,
        chunker: str,
        chunks: list[Chunk],
        embeddings: list[list[float]] | None,
        embedding_model: str | None,
    ) -> None: ...

    async def delete(self, chunker: str, chunk_ids: list[str]) -> None: ...

    async def search(
        self, query: str, *, chunker: str, k: int, kind: str | None = None
    ) -> list[ChunkHit]:
        """Lexical: the M7 ``or`` tsquery over chunk text, ranked by ts_rank_cd; ``kind``
        restricts to one document kind (e.g. ``handbook``)."""
        ...

    async def load_index(self, chunker: str, embedding_model: str) -> list[IndexedChunk]:
        """Every chunk of ``chunker`` embedded with ``embedding_model``."""
        ...


class Embedder(Protocol):
    @property
    def model(self) -> str: ...

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    @property
    def model(self) -> str: ...

    def score(self, query: str, texts: list[str]) -> list[float]: ...


@dataclass(frozen=True, slots=True)
class OverviewStats:
    """Aggregates for the dashboard overview (M9). Engine decisions only: overrides are
    counted from case actions, so a payment is never counted twice."""

    decisions: dict[str, int]
    hourly: list[tuple[datetime, str, int]]
    top_reasons: list[tuple[str, int]]
    cases_by_status: dict[str, int]
    actions: dict[str, int]


class OverviewRepository(Protocol):
    async def stats(self, tenant_id: UUID | None, since: datetime) -> OverviewStats:
        """``tenant_id`` None = all tenants (admin)."""
        ...

    async def decision_counts(
        self, tenant_id: UUID | None, since: datetime, until: datetime
    ) -> dict[str, int]:
        """Engine decisions in ``[since, until)``: the previous window's figures (M14)."""
        ...


class UnitOfWork(Protocol):
    """One database transaction. Nothing is committed unless ``commit()`` is called."""

    @property
    def api_clients(self) -> ApiClientRepository: ...

    @property
    def transactions(self) -> TransactionRepository: ...

    @property
    def idempotency(self) -> IdempotencyRepository: ...

    @property
    def audit(self) -> AuditRepository: ...

    @property
    def risk_decisions(self) -> RiskDecisionRepository: ...

    @property
    def models(self) -> ModelRegistryRepository: ...

    @property
    def shadow_scores(self) -> ShadowScoreRepository: ...

    @property
    def labels(self) -> LabelRepository: ...

    @property
    def metric_snapshots(self) -> MetricSnapshotRepository: ...

    @property
    def outbox(self) -> OutboxRepository: ...

    @property
    def inbox(self) -> InboxRepository: ...

    @property
    def cases(self) -> CaseRepository: ...

    @property
    def llm_usage(self) -> LlmUsageRepository: ...

    @property
    def case_actions(self) -> CaseActionRepository: ...

    @property
    def webhooks(self) -> WebhookRepository: ...

    @property
    def documents(self) -> DocumentRepository: ...

    @property
    def chunks(self) -> ChunkRepository: ...

    @property
    def overview(self) -> OverviewRepository: ...

    @property
    def analysts(self) -> AnalystRepository: ...

    async def commit(self) -> None: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> UnitOfWork: ...
