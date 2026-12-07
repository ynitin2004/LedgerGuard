"""M5 pure parts: case state machine, webhook signatures and retry schedule, cursors,
SSRF URL guard, JWT verification edge cases, request size limit."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from ledgerguard.domain.cases import InvalidTransitionError, next_status, override_decision
from ledgerguard.domain.pagination import InvalidCursorError, decode_cursor, encode_cursor
from ledgerguard.domain.webhooks import (
    MAX_ATTEMPTS,
    derive_secret,
    retry_delay_s,
    sign,
    verify,
)
from ledgerguard.infrastructure.jwt_auth import AuthenticationError, JwtVerifier
from ledgerguard.infrastructure.url_safety import UnsafeUrlError, check_webhook_url
from tests.helpers import make_settings

SECRET = "unit-test-secret-0123456789abcdef0123456789"


# ---------------------------------------------------------------- state machine
@pytest.mark.parametrize(
    ("status", "action", "expected"),
    [
        ("open", "assign", "open"),
        ("summarized", "escalate", "escalated"),
        ("needs_review", "approve", "closed"),
        ("escalated", "decline", "closed"),
        ("closed", "note", "closed"),
    ],
)
def test_allowed_transitions(status: str, action: str, expected: str) -> None:
    assert next_status(status, action) == expected


@pytest.mark.parametrize(
    ("status", "action"),
    [("closed", "approve"), ("closed", "assign"), ("escalated", "escalate"), ("open", "refund")],
)
def test_rejected_transitions(status: str, action: str) -> None:
    with pytest.raises(InvalidTransitionError):
        next_status(status, action)


def test_only_approve_and_decline_override() -> None:
    assert (override_decision("approve"), override_decision("decline")) == ("approve", "decline")
    assert override_decision("escalate") is None


# ---------------------------------------------------------------- webhooks
def test_signature_verifies_and_rejects_tampering_and_replay() -> None:
    secret = derive_secret("master", "endpoint-1")
    body, now = b'{"id":"e1"}', int(time.time())
    header = sign(secret, now, body)
    assert verify(secret, header, body, now)
    assert not verify(secret, header, b'{"id":"e2"}', now)  # body changed
    assert not verify(derive_secret("master", "endpoint-2"), header, body, now)  # other secret
    assert not verify(secret, header, body, now + 301)  # outside the replay window
    assert not verify(secret, "garbage", body, now)


def test_secrets_are_derived_per_endpoint_and_stable() -> None:
    assert derive_secret("m", "a") == derive_secret("m", "a")
    assert derive_secret("m", "a") != derive_secret("m", "b") != derive_secret("n", "a")
    assert derive_secret("m", "a").startswith("whsec_")


def test_retry_schedule_is_fixed_and_bounded() -> None:
    assert [retry_delay_s(a) for a in range(1, MAX_ATTEMPTS + 1)] == [10, 60, 300, 1800, None]


# ---------------------------------------------------------------- cursors
def test_cursor_round_trip_and_garbage() -> None:
    values = {"p": 1, "t": "2026-12-03T10:00:00+00:00", "i": str(uuid4())}
    assert decode_cursor(encode_cursor(values)) == values
    for bad in ("%%%", "bm90LWpzb24", encode_cursor({"x": 1})[:-3] + "!!!"):
        with pytest.raises(InvalidCursorError):
            decode_cursor(bad)


# ---------------------------------------------------------------- SSRF guard
@pytest.mark.parametrize(
    "url",
    [
        "http://8.8.8.8/hook",  # not https
        "https://user:pass@8.8.8.8/hook",  # credentials
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://169.254.169.254/latest/meta-data",  # cloud metadata endpoint
        "https://[::1]/hook",
        "https://0.0.0.0/hook",
        "https:///nohost",
    ],
)
def test_unsafe_webhook_urls_are_rejected(url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        check_webhook_url(url)


def test_public_https_url_is_accepted_and_dev_mode_allows_local() -> None:
    assert check_webhook_url("https://8.8.8.8/hook") == "https://8.8.8.8/hook"
    local = "http://127.0.0.1:9009/hook"
    assert check_webhook_url(local, allow_insecure=True, allow_private=True) == local


# ---------------------------------------------------------------- JWT
def token(**overrides: Any) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": "user-1",
        "exp": now + 600,
        "app_metadata": {"role": "analyst", "tenant_id": str(uuid4())},
    }
    key = overrides.pop("_key", SECRET)
    alg = overrides.pop("_alg", "HS256")
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm=alg)


def unsigned_token() -> str:
    """What an attacker sends to a verifier that trusts the token's own "alg" header."""

    def b64(obj: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": "x",
        "exp": 9999999999,
        "app_metadata": {"role": "admin"},
    }
    return f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims)}."


VERIFIER = JwtVerifier(issuer="ledgerguard-dev", audience="authenticated", secret=SECRET)


def test_valid_analyst_token() -> None:
    principal = VERIFIER.verify(token())
    assert (principal.user_id, principal.role) == ("user-1", "analyst")
    assert principal.tenant_id is not None


@pytest.mark.parametrize(
    "bad",
    [
        token(exp=int(time.time()) - 120),  # expired (beyond leeway)
        token(aud="someone-else"),
        token(iss="https://evil.example"),
        token(_key="a-different-secret-0123456789abcdef01234"),  # forged signature
        token(app_metadata={}),  # no role
        token(app_metadata={"role": "superuser"}),
        token(app_metadata={"role": "analyst"}),  # analyst without tenant
        token(app_metadata={}, user_metadata={"role": "admin"}),  # user-editable: ignored
        unsigned_token(),  # alg=none: no signature at all
    ],
)
def test_invalid_tokens_are_rejected(bad: str) -> None:
    with pytest.raises(AuthenticationError):
        VERIFIER.verify(bad)


def test_admin_may_have_no_tenant() -> None:
    principal = VERIFIER.verify(token(app_metadata={"role": "admin"}))
    assert (principal.role, principal.tenant_id) == ("admin", None)


# ---------------------------------------------------------------- body size limit
def test_oversized_body_is_413_problem_before_parsing() -> None:
    app = create_app(make_settings(max_body_bytes=1024), probes=[])
    with TestClient(app) as client:
        resp = client.post(
            "/v1/transactions",
            content=b"x" * 5000,
            headers={"Content-Type": "application/json", "X-Correlation-ID": "big-1"},
        )
    assert resp.status_code == 413
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["type"] == "urn:ledgerguard:problem:payload-too-large"
    assert resp.headers["x-correlation-id"] == "big-1"


def test_analyst_endpoints_need_a_token() -> None:
    app = create_app(make_settings(jwt_secret=SECRET), probes=[])
    with TestClient(app) as client:
        no_token = client.get("/v1/investigations")
        api_key_only = client.get("/v1/investigations", headers={"X-API-Key": "lg_anything"})
    for resp in (no_token, api_key_only):
        assert resp.status_code == 401
        assert resp.headers["www-authenticate"] == "Bearer"


def test_blank_jwt_secret_means_unset_and_short_secrets_are_refused() -> None:
    from pydantic import ValidationError

    from tests.helpers import make_settings

    assert make_settings(jwt_secret="").jwt_secret is None
    with pytest.raises(ValidationError):
        make_settings(jwt_secret="too-short")


class _SlowJwks:
    """A JWKS client whose key fetch blocks, like PyJWKClient on a cache miss."""

    def get_signing_key_from_jwt(self, token: str) -> Any:
        time.sleep(0.3)
        raise jwt.PyJWKClientError("keys unavailable")


def test_a_slow_jwks_fetch_does_not_block_the_event_loop() -> None:
    """M9.1: JwtVerifier.verify blocked the event loop on a JWKS cache miss."""
    verifier = JwtVerifier(
        issuer="ledgerguard-dev", audience="authenticated", jwks_url="https://127.0.0.1:1/jwks"
    )
    verifier._jwks = _SlowJwks()  # type: ignore[assignment]

    async def scenario() -> float:
        worst = 0.0

        async def ticker() -> None:
            nonlocal worst
            loop = asyncio.get_running_loop()
            for _ in range(20):
                start = loop.time()
                await asyncio.sleep(0.01)
                worst = max(worst, loop.time() - start - 0.01)

        async def check() -> None:
            with pytest.raises(AuthenticationError):
                await verifier.verify_async(token())

        await asyncio.gather(ticker(), check())
        return worst

    assert asyncio.run(scenario()) < 0.15  # a blocked loop would stall ~0.3 s
