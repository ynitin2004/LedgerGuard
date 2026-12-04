"""Mint a development analyst/admin JWT (HS256 with LG_JWT_SECRET). Local use only.

    uv run python scripts/mint_dev_jwt.py --role analyst --tenant-id <uuid>
    uv run python scripts/mint_dev_jwt.py --role admin
    uv run python scripts/mint_dev_jwt.py --role analyst --api-key <merchant key>  # its tenant

The token has the same shape as a Supabase access token (iss, aud "authenticated",
sub, exp, app_metadata.role / tenant_id), so the API code path is identical to
production; production verifies Supabase's own signing keys (LG_SUPABASE_JWKS_URL).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
import uuid

import jwt

from ledgerguard.application.api_clients import authenticate
from ledgerguard.config import Settings, get_settings
from ledgerguard.infrastructure.db.engine import create_engine, create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory


async def tenant_of(settings: Settings, raw_key: str) -> uuid.UUID:
    """Tenant of an API client, so a load test's analyst sees that client's cases."""
    engine = create_engine(settings)
    try:
        client = await authenticate(
            SqlAlchemyUnitOfWorkFactory(create_session_factory(engine)), raw_key
        )
    finally:
        await engine.dispose()
    if client is None:
        raise SystemExit("unknown or revoked API key")
    return client.tenant_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Mint a dev analyst/admin JWT")
    parser.add_argument("--role", choices=["analyst", "admin"], required=True)
    parser.add_argument("--tenant-id", type=uuid.UUID, default=None)
    parser.add_argument("--api-key", default=None, help="use the tenant of this API client")
    parser.add_argument("--sub", default=None, help="user id (default: random)")
    parser.add_argument("--minutes", type=int, default=60)
    args = parser.parse_args()
    settings = get_settings()
    if settings.jwt_secret is None:
        raise SystemExit("set LG_JWT_SECRET in .env first (dev only)")
    if settings.env not in ("local", "test", "ci"):
        raise SystemExit("refusing to mint dev tokens outside local/test/ci")
    now = int(time.time())
    if args.api_key and not args.tenant_id:
        args.tenant_id = asyncio.run(tenant_of(settings, args.api_key))
    meta: dict[str, str] = {"role": args.role}
    if args.tenant_id:
        meta["tenant_id"] = str(args.tenant_id)
    token = jwt.encode(
        {
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "sub": args.sub or f"dev-{uuid.uuid4().hex[:8]}",
            "iat": now,
            "exp": now + args.minutes * 60,
            "app_metadata": meta,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    sys.stdout.write(token + "\n")


if __name__ == "__main__":
    main()
