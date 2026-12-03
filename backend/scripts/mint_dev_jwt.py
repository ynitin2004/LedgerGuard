"""Mint a development analyst/admin JWT (HS256 with LG_JWT_SECRET). Local use only.

    uv run python scripts/mint_dev_jwt.py --role analyst --tenant-id <uuid>
    uv run python scripts/mint_dev_jwt.py --role admin

The token has the same shape as a Supabase access token (iss, aud "authenticated",
sub, exp, app_metadata.role / tenant_id), so the API code path is identical to
production; production verifies Supabase's own signing keys (LG_SUPABASE_JWKS_URL).
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid

import jwt

from ledgerguard.config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Mint a dev analyst/admin JWT")
    parser.add_argument("--role", choices=["analyst", "admin"], required=True)
    parser.add_argument("--tenant-id", type=uuid.UUID, default=None)
    parser.add_argument("--sub", default=None, help="user id (default: random)")
    parser.add_argument("--minutes", type=int, default=60)
    args = parser.parse_args()
    settings = get_settings()
    if settings.jwt_secret is None:
        raise SystemExit("set LG_JWT_SECRET in .env first (dev only)")
    if settings.env not in ("local", "test", "ci"):
        raise SystemExit("refusing to mint dev tokens outside local/test/ci")
    now = int(time.time())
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
