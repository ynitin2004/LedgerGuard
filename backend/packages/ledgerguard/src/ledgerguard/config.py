"""Typed application settings, loaded from environment variables (prefix ``LG_``) and ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Markers of the throwaway values in .env.example (M9.1): never valid in production.
DEV_SECRET_MARKERS = ("dev-only", "change-me")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LG_",
        populate_by_name=True,  # field names work in code/tests; env uses LG_ or aliases
        # Commands run inside backend/; the shared .env sits at the repo root (compose reads
        # it too). A backend/.env, if present, overrides it.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["local", "test", "ci", "staging", "production"] = "local"
    service_name: str = "ledgerguard-api"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    # No default: the database location must always be explicit.
    # Runtime connections use the least-privilege role (ledgerguard_app).
    database_url: str = Field(min_length=1)
    # Schema owner, for migrations and admin scripts. Falls back to database_url.
    migration_database_url: str | None = None
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    # Upper bounds so a stalled query or an exhausted pool fails fast (retryable via the
    # Idempotency-Key) instead of hanging the request.
    db_command_timeout_s: float = Field(default=5.0, gt=0)
    db_pool_timeout_s: float = Field(default=5.0, gt=0)

    # Idempotency-Key retention (plan A3). After expiry a reused key is a new request.
    idempotency_ttl_s: int = Field(default=24 * 3600, gt=0)
    # Janitor retention (M6): published outbox rows and inbox dedup rows.
    outbox_retention_days: float = Field(default=7.0, gt=0)
    inbox_retention_days: float = Field(default=14.0, gt=0)

    # Risk assets (M2): rules/v<rules_version>.yaml and policy/v<policy_version>.yaml under
    # risk_assets_dir; the model is the active row in model_registry.
    risk_assets_dir: Path = Path(".")
    rules_version: str = "1.1"  # M11: 1.0 plus the device rules (ADR-047)
    policy_version: str = "1.1"  # M12: thresholds chosen by the ADR-048 search
    # Hot activation (M12): each API process checks the active model this often and
    # swaps it in without a restart; 0 disables (then a restart is needed).
    model_refresh_s: float = Field(default=5.0, ge=0)

    # Hot-path Redis (velocity windows, rate limit): tight timeout, no retries; any
    # failure degrades instead of waiting (plan A8).
    redis_timeout_s: float = Field(default=0.05, gt=0)
    # After a Redis failure the API skips Redis for this long (circuit breaker, ADR-039).
    redis_breaker_cooldown_s: float = Field(default=2.0, ge=0)
    # Successful API-key lookups are cached per process this long; 0 disables. A revoked
    # key keeps working for at most this many seconds (SECURITY.md).
    api_key_cache_ttl_s: float = Field(default=10.0, ge=0)
    # Requests per second per API client; 0 disables. Fails open when Redis is down.
    rate_limit_per_second: int = Field(default=1000, ge=0)

    # --- AI investigation (M4). Default provider "mock" costs $0 (tests, CI, local).
    llm_provider: Literal["mock", "openai"] = "mock"
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices("LG_LLM_BASE_URL", "OPENAI_BASE_URL"),
    )
    llm_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("LG_LLM_API_KEY", "OPENAI_API_KEY")
    )
    llm_model: str = "gpt-5.4-nano"
    # USD per 1M tokens for llm_model (verify on the provider's pricing page).
    llm_price_input_per_mtok: float = Field(default=0.20, ge=0)
    llm_price_output_per_mtok: float = Field(default=1.25, ge=0)
    # Hard cap on cumulative LLM spend for the whole project (user decision, ADR-035).
    llm_budget_usd: float = Field(default=2.00, ge=0)
    # Per-UTC-day cap (plan A12): a runaway (e.g. a backlog of old events) burns at most this.
    llm_daily_budget_usd: float = Field(default=0.25, ge=0)
    llm_max_output_tokens: int = Field(default=500, gt=0)
    llm_max_attempts: int = Field(default=2, ge=1, le=3)
    llm_timeout_s: float = Field(default=30.0, gt=0)
    # M16 (ADR-054): most cases the investigator opens per second; it pauses after each
    # batch of events to stay under it, and a backlog builds while the load is higher.
    # 0 = no cap (the default, as before).
    investigator_max_cases_per_s: float = Field(default=0.0, ge=0)
    llm_reasoning_effort: str | None = "low"

    # --- Retrieval (M8, ADR-041). Local fastembed models; the API never loads them.
    rag_embedding_model: str = "BAAI/bge-small-en-v1.5"
    # int8 MiniLM-L-6 (same model, quantised): passes the ADR-044 quality guard on v1.
    rag_reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2-int8"
    rag_model_cache_dir: Path | None = None
    # ONNX Runtime threads per model; 2 measured best on 4 CPUs. None = one per visible CPU,
    # which oversubscribes a CPU-limited container (os.cpu_count() ignores the quota) and
    # gets throttled (ADR-044).
    rag_model_threads: int | None = Field(default=2, ge=1)
    rag_rerank_candidates: int = Field(default=15, ge=1, le=100)  # fused chunks the reranker scores
    # The shipped pipeline (chosen on the dev split of the golden set, ADR-041).
    # Soft routing by document kind (ADR-044 step 3). Tuned on golden v1 only: the centre of
    # the grid region where no category lost recall or MRR (evals/results/m81-routing-grid).
    rag_routing: bool = True
    rag_routing_temperature: float = Field(default=0.02, gt=0)
    rag_routing_threshold: float = Field(default=0.8, ge=0, le=1)
    rag_routing_boost: float = Field(default=2.0, ge=0)
    rag_service_concurrency: int = Field(default=1, ge=1, le=16)  # searches in parallel
    rag_chunker: Literal["none", "fixed", "recursive", "semantic"] = "recursive"
    rag_retriever: Literal["lexical", "dense", "hybrid", "hybrid_rerank"] = "hybrid_rerank"

    # --- Analyst auth (M5): Supabase JWTs. JWKS for a real project, shared secret for dev.
    jwt_issuer: str = "ledgerguard-dev"
    jwt_audience: str = "authenticated"
    jwt_secret: SecretStr | None = None

    @field_validator("model_refresh_s")
    @classmethod
    def _refresh_not_a_tight_loop(cls, value: float) -> float:
        if 0 < value < 0.1:
            raise ValueError("model_refresh_s must be 0 (off) or at least 0.1 s")
        return value

    @field_validator("jwt_secret", mode="before")
    @classmethod
    def _blank_secret_is_unset(cls, value: object) -> object:
        # Compose passes unset variables as "": that means "no HS256 secret", never
        # "accept tokens signed with an empty key". Short secrets are brute-forceable.
        if value is None or (isinstance(value, str) and not value):
            return None
        if isinstance(value, str) and len(value) < 32:
            raise ValueError("LG_JWT_SECRET must be at least 32 characters")
        return value

    supabase_jwks_url: str | None = None

    # --- HTTP edge (M5)
    # Browser origins allowed to call the API (the analyst dashboard, M9). Empty = none.
    cors_origins: list[str] = Field(default_factory=list)
    # Request bodies above this are rejected with 413 before parsing.
    max_body_bytes: int = Field(default=64 * 1024, gt=0)

    # --- Webhooks (M5). Per-endpoint signing secrets are derived from this key, never stored.
    webhook_master_key: SecretStr | None = None
    webhook_timeout_s: float = Field(default=5.0, gt=0)
    # Local only: allow http:// and private/loopback hosts (the receiver stub). Never in prod.
    webhook_allow_insecure: bool = False

    @model_validator(mode="after")
    def _no_dev_secrets_in_production(self) -> Settings:
        if self.env != "production":
            return self
        for name, secret in (
            ("LG_JWT_SECRET", self.jwt_secret),
            ("LG_WEBHOOK_MASTER_KEY", self.webhook_master_key),
        ):
            value = secret.get_secret_value().lower() if secret is not None else ""
            if any(marker in value for marker in DEV_SECRET_MARKERS):
                raise ValueError(f"{name} is the development value from .env.example")
        if self.webhook_allow_insecure:
            raise ValueError("LG_WEBHOOK_ALLOW_INSECURE must be false in production")
        return self

    @property
    def owner_database_url(self) -> str:
        return self.migration_database_url or self.database_url

    redis_url: str = "redis://127.0.0.1:6379/0"
    # ADR-055: the tenant of the demo merchant (scripts/demo_merchant.py). When set, analysts
    # of this tenant (and admins) can start, stop and attack the demo traffic from the
    # console via /v1/demo. Unset = /v1/demo answers 404 and no Redis client is opened.
    demo_tenant_id: UUID | None = None
    kafka_bootstrap_servers: str = "127.0.0.1:19092"

    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = "http://127.0.0.1:4318"
    # Share of requests traced (parent-based: a sampled caller keeps its trace). Metrics
    # cover every request regardless. Exporting every span cost ~15 ms of hot-path p99 at
    # 200 RPS in M6 (BENCHMARK.md); 1.0 is handy locally when reading single traces.
    otel_traces_sample_ratio: float = Field(default=0.1, ge=0, le=1)

    # Per-dependency timeout for /readyz checks, in seconds.
    readiness_timeout_s: float = Field(default=2.0, gt=0)

    # Used by /readyz to compare the DB schema revision against the code's head.
    alembic_ini_path: Path = Path("migrations/alembic.ini")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # required values come from the environment / .env
