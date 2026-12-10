"""Analyst authentication: verify Supabase Auth JWTs (plan A7, ADR-014).

Two key sources, one code path:
- **JWKS** (``LG_SUPABASE_JWKS_URL``): Supabase's asymmetric signing keys (ES256/RS256),
  fetched and cached. Used against a real Supabase project.
- **Shared secret** (``LG_JWT_SECRET``, HS256): local development and tests, with
  tokens minted by ``scripts/mint_dev_jwt.py``.

Checked every time: signature, algorithm allowlist (never ``none``), expiry, issuer,
audience. Role and tenant come only from ``app_metadata``, which only a Supabase admin
can set; ``user_metadata`` is user-editable and is ignored.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import jwt
from jwt import PyJWKClient

from ledgerguard.application.ports import Principal

ROLES = ("analyst", "admin")


class AuthenticationError(Exception):
    """The token is missing, invalid, expired, or lacks a valid role."""


class JwtVerifier:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        secret: str | None = None,
        jwks_url: str | None = None,
        leeway_s: int = 30,
    ) -> None:
        if not secret and not jwks_url:
            raise ValueError("JwtVerifier needs LG_JWT_SECRET or LG_SUPABASE_JWKS_URL")
        self._issuer = issuer
        self._audience = audience
        self._secret = secret
        self._jwks = PyJWKClient(jwks_url, cache_keys=True, lifespan=600) if jwks_url else None
        self._leeway = leeway_s

    async def verify_async(self, token: str) -> Principal:
        """For the event loop. A JWKS cache miss fetches keys over HTTP (blocking), so with
        JWKS the whole check runs in a worker thread; HS256 has no I/O and runs inline."""
        if self._jwks is not None:
            return await asyncio.to_thread(self.verify, token)
        return self.verify(token)

    def verify(self, token: str) -> Principal:
        try:
            if self._jwks is not None:
                key: Any = self._jwks.get_signing_key_from_jwt(token).key
                algorithms = ["ES256", "RS256"]
            else:
                key, algorithms = self._secret, ["HS256"]
            claims = jwt.decode(
                token,
                key,
                algorithms=algorithms,
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": ["exp", "sub", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise AuthenticationError(type(exc).__name__) from exc
        meta = claims.get("app_metadata") or {}
        role = meta.get("role")
        if role not in ROLES:
            raise AuthenticationError("token has no analyst/admin role in app_metadata")
        tenant = meta.get("tenant_id")
        try:
            tenant_id = UUID(str(tenant)) if tenant else None
        except ValueError as exc:
            raise AuthenticationError("invalid tenant_id in app_metadata") from exc
        if role == "analyst" and tenant_id is None:
            raise AuthenticationError("analyst token has no tenant_id")
        email = claims.get("email")
        return Principal(
            user_id=str(claims["sub"]),
            role=role,
            tenant_id=tenant_id,
            email=email if isinstance(email, str) and email else None,
        )
