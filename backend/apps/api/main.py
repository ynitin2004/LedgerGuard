"""FastAPI application factory and composition root.

Run locally:  uv run python -m uvicorn --factory apps.api.main:create_app --reload

There is deliberately no module-level ``app``: importing this module must not read
settings or open connections (tests and tooling import it freely).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from functools import partial

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.api.middleware import BodySizeLimitMiddleware
from apps.api.problems import install_problem_handlers
from apps.api.routers import (
    admin,
    demo,
    health,
    investigations,
    outcomes,
    overview,
    transactions,
    webhooks,
)
from ledgerguard import __version__
from ledgerguard.application.analyst import (
    ApplyCaseAction,
    GetCase,
    GetRelated,
    ListCases,
    RecordAnalyst,
)
from ledgerguard.application.api_clients import CachingAuthenticator
from ledgerguard.application.outcomes import RecordOutcome
from ledgerguard.application.overview import GetOverview, GetRiskConfig
from ledgerguard.application.transactions import (
    CreateTransaction,
    GetTransaction,
    ListDecisions,
)
from ledgerguard.application.webhooks import RegisterWebhookEndpoint
from ledgerguard.config import Settings, get_settings
from ledgerguard.infrastructure.db.engine import create_engine, create_session_factory
from ledgerguard.infrastructure.db.migrations import expected_head
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.demo import RedisDemoControl
from ledgerguard.infrastructure.health import (
    Probe,
    kafka_probe,
    postgres_probe,
    redis_probe,
    risk_engine_probe,
)
from ledgerguard.infrastructure.jwt_auth import JwtVerifier
from ledgerguard.infrastructure.redis import (
    RedisBreaker,
    RedisRateLimiter,
    RedisVelocityStore,
    create_redis,
)
from ledgerguard.infrastructure.risk_engine_provider import RiskEngineProvider
from ledgerguard.infrastructure.url_safety import check_webhook_url
from ledgerguard.observability.correlation import CorrelationIdMiddleware
from ledgerguard.observability.logging import configure_logging, get_logger
from ledgerguard.observability.tracing import configure_telemetry

log = get_logger(__name__)


def make_jwt_verifier(settings: Settings) -> JwtVerifier | None:
    if not settings.jwt_secret and not settings.supabase_jwks_url:
        return None  # analyst endpoints answer 401 until auth is configured
    return JwtVerifier(
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        secret=settings.jwt_secret.get_secret_value() if settings.jwt_secret else None,
        jwks_url=settings.supabase_jwks_url,
    )


def webhook_url_checker(settings: Settings) -> Callable[[str], str]:
    insecure = settings.webhook_allow_insecure
    return partial(check_webhook_url, allow_insecure=insecure, allow_private=insecure)


def create_app(settings: Settings | None = None, probes: list[Probe] | None = None) -> FastAPI:
    """Build the app.

    ``probes`` lets tests inject readiness probes; when given, the lifespan opens no
    real connections.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        if probes is not None:
            app.state.probes = probes
            yield
            return

        engine = create_engine(settings)
        uow_factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        # Two Redis clients: the hot path fails fast (no retries, tight timeout); the
        # readiness probe tolerates a slower answer.
        hot_redis = create_redis(settings.redis_url, settings.redis_timeout_s)
        probe_redis = create_redis(settings.redis_url, settings.readiness_timeout_s)
        engines = RiskEngineProvider(
            uow_factory, settings.risk_assets_dir, settings.rules_version, settings.policy_version
        )
        app.state.uow_factory = uow_factory
        app.state.authenticator = CachingAuthenticator(uow_factory, settings.api_key_cache_ttl_s)
        # One breaker for both hot-path users of Redis: an outage seen by either makes
        # both skip Redis for the cooldown (velocity -> Postgres, rate limit -> open).
        breaker = RedisBreaker(
            settings.redis_breaker_cooldown_s,
            # Whole-call deadline (DNS included): two socket timeouts' worth.
            call_timeout_s=2 * settings.redis_timeout_s,
        )
        app.state.rate_limiter = RedisRateLimiter(
            hot_redis, settings.rate_limit_per_second, breaker
        )
        app.state.create_transaction = CreateTransaction(
            uow_factory,
            timedelta(seconds=settings.idempotency_ttl_s),
            engines,
            RedisVelocityStore(hot_redis, breaker),
        )
        app.state.get_transaction = GetTransaction(uow_factory)
        app.state.list_decisions = ListDecisions(uow_factory)
        # M13: outcomes reported by merchants (ADR-051)
        app.state.record_outcome = RecordOutcome(
            uow_factory, timedelta(seconds=settings.idempotency_ttl_s)
        )
        # M5: analyst API, webhooks, admin
        app.state.list_cases = ListCases(uow_factory)
        app.state.record_analyst = RecordAnalyst(uow_factory)
        app.state.get_overview = GetOverview(uow_factory, settings.llm_budget_usd)
        app.state.get_risk_config = GetRiskConfig(engines)
        app.state.get_case = GetCase(uow_factory)
        app.state.get_related = GetRelated(uow_factory)
        app.state.apply_case_action = ApplyCaseAction(uow_factory)
        app.state.register_webhook = (
            RegisterWebhookEndpoint(
                uow_factory,
                settings.webhook_master_key.get_secret_value(),
                webhook_url_checker(settings),
            )
            if settings.webhook_master_key
            else None
        )
        # ADR-055: demo merchant control, only when a demo tenant is configured.
        demo_redis = (
            create_redis(settings.redis_url, settings.readiness_timeout_s)
            if settings.demo_tenant_id is not None
            else None
        )
        if demo_redis is not None:
            app.state.demo_control = RedisDemoControl(demo_redis)
        app.state.engine = engine
        app.state.probes = [
            postgres_probe(engine, expected_head(settings.alembic_ini_path)),
            risk_engine_probe(engines),
            redis_probe(probe_redis),
            kafka_probe(settings.kafka_bootstrap_servers, settings.readiness_timeout_s),
        ]
        stop_watching = asyncio.Event()
        watcher = (
            asyncio.create_task(engines.watch(settings.model_refresh_s, stop_watching))
            if settings.model_refresh_s > 0
            else None
        )
        log.info("api.startup", env=settings.env, version=__version__)
        try:
            yield
        finally:
            stop_watching.set()
            if watcher is not None:
                # A refresh stuck on a hung database must not hold shutdown.
                try:
                    await asyncio.wait_for(watcher, timeout=2)
                except TimeoutError:
                    log.warning("risk_engine.watch_cancelled")
            await hot_redis.aclose()
            await probe_redis.aclose()
            if demo_redis is not None:
                await demo_redis.aclose()
            await engine.dispose()
            log.info("api.shutdown")

    app = FastAPI(title="LedgerGuard AI", version=__version__, lifespan=lifespan)
    # Starlette runs the LAST added middleware first: CORS, then correlation IDs, then the
    # body size limit (which can therefore report the correlation ID).
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(CorrelationIdMiddleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Correlation-ID"],
            expose_headers=["X-Correlation-ID"],
        )
    app.state.jwt_verifier = make_jwt_verifier(settings)
    install_problem_handlers(app)
    app.include_router(health.router)
    app.include_router(transactions.router)
    app.include_router(outcomes.router)
    app.include_router(investigations.router)
    app.include_router(webhooks.router)
    app.include_router(admin.router)
    app.include_router(overview.router)
    app.include_router(demo.router)
    configure_telemetry(app, settings)
    return app
