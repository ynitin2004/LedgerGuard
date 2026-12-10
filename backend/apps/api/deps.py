"""FastAPI dependency providers.

Resources are created once in the app lifespan and stored on ``app.state``;
dependencies only hand them out. This is the composition root's seam: tests
replace what is on ``app.state`` instead of patching modules.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from apps.api.problems import URN, ProblemError
from ledgerguard.application.analyst import RecordAnalyst
from ledgerguard.application.api_clients import CachingAuthenticator
from ledgerguard.application.outcomes import RecordOutcome
from ledgerguard.application.ports import ApiClient, Principal, UnitOfWorkFactory
from ledgerguard.application.transactions import (
    CreateTransaction,
    GetTransaction,
    ListDecisions,
)
from ledgerguard.config import Settings
from ledgerguard.infrastructure.health import Probe
from ledgerguard.infrastructure.jwt_auth import AuthenticationError, JwtVerifier
from ledgerguard.infrastructure.redis import RedisRateLimiter
from ledgerguard.observability.logging import get_logger
from ledgerguard.observability.metrics import redis_fallback_total

log = get_logger(__name__)

# auto_error=False: a missing key becomes our own problem+json 401, not FastAPI's 403.
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_probes(request: Request) -> list[Probe]:
    probes: list[Probe] = request.app.state.probes
    return probes


def get_uow_factory(request: Request) -> UnitOfWorkFactory:
    factory: UnitOfWorkFactory = request.app.state.uow_factory
    return factory


async def get_current_client(
    request: Request,
    raw_key: Annotated[str | None, Security(api_key_header)],
) -> ApiClient:
    client = None
    if raw_key:  # no lookup at all when the header is absent
        authenticator: CachingAuthenticator = request.app.state.authenticator
        client = await authenticator(raw_key)
    if client is None:
        # Same answer for missing, unknown and revoked keys.
        raise ProblemError(
            401,
            URN + "unauthenticated",
            "Missing or invalid API key",
            detail="Send a valid key in the X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return client


async def rate_limited_client(
    request: Request, client: Annotated[ApiClient, Depends(get_current_client)]
) -> ApiClient:
    """The authenticated client, after its per-second quota (fails open, plan A8)."""
    limiter: RedisRateLimiter = request.app.state.rate_limiter
    try:
        allowed = await limiter.allow(client.id)
    except Exception as exc:  # Redis down: never block traffic on the limiter
        log.warning("rate_limit.unavailable", error=type(exc).__name__)
        redis_fallback_total.add(1, {"feature": "rate_limit"})
        return client
    if not allowed:
        raise ProblemError(
            429,
            URN + "rate-limited",
            "Too many requests",
            detail=f"Limit is {limiter.limit} requests per second per API client.",
            headers={"Retry-After": "1"},
        )
    return client


def get_create_transaction(request: Request) -> CreateTransaction:
    use_case: CreateTransaction = request.app.state.create_transaction
    return use_case


def get_record_outcome(request: Request) -> RecordOutcome:
    use_case: RecordOutcome = request.app.state.record_outcome
    return use_case


def get_get_transaction(request: Request) -> GetTransaction:
    use_case: GetTransaction = request.app.state.get_transaction
    return use_case


def get_list_decisions(request: Request) -> ListDecisions:
    use_case: ListDecisions = request.app.state.list_decisions
    return use_case


# --- Analysts (M5): Supabase JWT -----------------------------------------------------------
bearer = HTTPBearer(auto_error=False)


async def get_principal(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]
) -> Principal:
    verifier: JwtVerifier | None = getattr(request.app.state, "jwt_verifier", None)
    if credentials is None or verifier is None:
        raise ProblemError(
            401,
            URN + "unauthenticated",
            "Missing or invalid analyst token",
            detail="Send a Supabase access token as 'Authorization: Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        principal = await verifier.verify_async(credentials.credentials)
    except AuthenticationError as exc:
        raise ProblemError(
            401,
            URN + "unauthenticated",
            "Missing or invalid analyst token",
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    record: RecordAnalyst | None = getattr(request.app.state, "record_analyst", None)
    if record is not None:
        await record(principal)  # M14: the assignee directory (ADR-052)
    return principal


def require_roles(*roles: str) -> Callable[..., Awaitable[Principal]]:
    async def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if principal.role not in roles:
            raise ProblemError(403, URN + "forbidden", "Your role cannot do this")
        return principal

    return dependency
