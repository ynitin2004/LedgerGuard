"""Create or update the dashboard users in Supabase Auth (M9, ADR-045).

    uv run python scripts/seed_dashboard_users.py --tenant-a <uuid> [--tenant-b <uuid>]
    uv run python scripts/seed_dashboard_users.py --tenant-a <uuid> --emit-sql FILE  # no secret key

Users (emails are placeholders on example.com; no email is ever sent):
- analyst-a@example.com: role ``analyst``, tenant A (the tenant whose cases you want to see)
- analyst-b@example.com: role ``analyst``, tenant B (a different tenant: proves isolation)
- admin@example.com:     role ``admin``, no tenant (sees every tenant)
- demo-analyst@example.com: role ``analyst``, the demo merchant's tenant (``--tenant-demo``)

Role and tenant go in ``app_metadata``, which only the admin API can write, never
``user_metadata``, which users can edit (ADR-038). Every run sets a fresh random password,
prints it once and writes the logins to ``apps/web/e2e/.users.json`` (git-ignored) for the
Playwright test. Re-running is safe: existing users are updated, not duplicated.

The Supabase **secret key** is read from ``.env.supabase-admin`` at the repo root
(git-ignored), not from ``.env``. Compose passes ``.env`` into every container, and
no running service needs this key::

    LG_SUPABASE_URL=https://<project-ref>.supabase.co
    LG_SUPABASE_SECRET_KEY=sb_secret_...
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO = Path(__file__).resolve().parents[2]
USERS_FILE = REPO / "backend" / "apps" / "web" / "e2e" / ".users.json"


class SupabaseAdmin(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LG_SUPABASE_",
        env_file=REPO / ".env.supabase-admin",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    url: str
    secret_key: SecretStr


def _admin_client(cfg: SupabaseAdmin) -> httpx.Client:
    # Secret keys are not JWTs: they go on the apikey header only (Supabase API keys guide).
    return httpx.Client(
        base_url=f"{cfg.url.rstrip('/')}/auth/v1/admin",
        headers={"apikey": cfg.secret_key.get_secret_value()},
        timeout=20.0,
    )


def _find_user(http: httpx.Client, email: str) -> dict[str, Any] | None:
    page = 1
    while True:
        resp = http.get("/users", params={"page": page, "per_page": 200})
        resp.raise_for_status()
        users = resp.json().get("users", [])
        for user in users:
            if str(user.get("email", "")).lower() == email:
                return dict(user)
        if len(users) < 200:
            return None
        page += 1


def _upsert(http: httpx.Client, email: str, password: str, app_metadata: dict[str, Any]) -> str:
    existing = _find_user(http, email)
    body: dict[str, Any] = {"password": password, "app_metadata": app_metadata}
    if existing is None:
        resp = http.post("/users", json={"email": email, "email_confirm": True, **body})
    else:
        resp = http.put(f"/users/{existing['id']}", json=body)
    if resp.is_error:
        sys.exit(f"{email}: Supabase returned {resp.status_code}: {resp.text[:300]}")
    return str(resp.json()["id"])


# --- SQL path: for when only SQL access is available (Supabase MCP execute_sql or the SQL
# editor). The Supabase MCP never reveals secret keys, so the admin API is unreachable from
# there. Same users, same app_metadata; passwords are hashed in the database with bcrypt
# (pgcrypto). Idempotent: existing users get a new password and metadata.
_SQL_USER = """
DO $seed$
DECLARE uid uuid;
BEGIN
  SELECT id INTO uid FROM auth.users WHERE email = '{email}';
  IF uid IS NULL THEN
    uid := gen_random_uuid();
    INSERT INTO auth.users (instance_id, id, aud, role, email, encrypted_password,
      email_confirmed_at, raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
      confirmation_token, recovery_token, email_change_token_new, email_change)
    VALUES ('00000000-0000-0000-0000-000000000000', uid, 'authenticated', 'authenticated',
      '{email}', extensions.crypt('{password}', extensions.gen_salt('bf')), now(),
      '{app_metadata}'::jsonb, '{{}}'::jsonb, now(), now(), '', '', '', '');
    INSERT INTO auth.identities (provider_id, user_id, identity_data, provider,
      last_sign_in_at, created_at, updated_at)
    VALUES (uid::text, uid, jsonb_build_object('sub', uid::text, 'email', '{email}',
      'email_verified', true), 'email', now(), now(), now());
  ELSE
    UPDATE auth.users SET
      encrypted_password = extensions.crypt('{password}', extensions.gen_salt('bf')),
      raw_app_meta_data = '{app_metadata}'::jsonb,
      email_confirmed_at = coalesce(email_confirmed_at, now()),
      updated_at = now()
    WHERE id = uid;
  END IF;
END
$seed$;
"""


def _sql(plan: list[tuple[str, dict[str, Any], str]]) -> str:
    """Emails and metadata are fixed above; passwords come from token_urlsafe
    ([A-Za-z0-9_-] only), so nothing here can break out of the SQL string literals."""
    blocks = []
    for email, meta, password in plan:
        app_metadata = json.dumps({"provider": "email", "providers": ["email"], **meta})
        blocks.append(_SQL_USER.format(email=email, password=password, app_metadata=app_metadata))
    return "\n".join(blocks)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--tenant-a", type=UUID, required=True, help="tenant with cases to triage")
    parser.add_argument("--tenant-b", type=UUID, default=None, help="default: a new empty tenant")
    parser.add_argument(
        "--tenant-demo",
        type=UUID,
        default=None,
        help="also create demo-analyst@example.com for the demo merchant's tenant (ADR-055)",
    )
    parser.add_argument(
        "--emit-sql",
        type=Path,
        metavar="FILE",
        help="write SQL for the Supabase SQL editor / MCP instead of calling the admin API",
    )
    args = parser.parse_args()
    if args.emit_sql:
        _emit_sql(args)
        return
    try:
        cfg = SupabaseAdmin()
    except ValidationError:  # say what is missing; never echo values
        sys.exit("Set LG_SUPABASE_URL and LG_SUPABASE_SECRET_KEY in .env.supabase-admin")
    tenant_b = args.tenant_b or uuid4()
    plan = _plan(args.tenant_a, tenant_b, args.tenant_demo)
    logins = []
    with _admin_client(cfg) as http:
        for email, meta in plan:
            password = secrets.token_urlsafe(18)
            user_id = _upsert(http, email, password, meta)
            logins.append({"email": email, "password": password, "user_id": user_id, **meta})
            print(f"{email:24} {meta['role']:8} tenant {meta.get('tenant_id', '(all)')}")
            print(f"{'':24} password {password}")
    _write_logins(logins)


def _plan(
    tenant_a: UUID, tenant_b: UUID, tenant_demo: UUID | None = None
) -> list[tuple[str, dict[str, Any]]]:
    plan: list[tuple[str, dict[str, Any]]] = [
        ("analyst-a@example.com", {"role": "analyst", "tenant_id": str(tenant_a)}),
        ("analyst-b@example.com", {"role": "analyst", "tenant_id": str(tenant_b)}),
        ("admin@example.com", {"role": "admin"}),
    ]
    if tenant_demo is not None:
        plan.append(
            ("demo-analyst@example.com", {"role": "analyst", "tenant_id": str(tenant_demo)})
        )
    return plan


def _write_logins(logins: list[dict[str, Any]]) -> None:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(json.dumps(logins, indent=2) + "\n", encoding="utf-8")
    print(f"logins written to {USERS_FILE.relative_to(REPO)} (git-ignored)")


def _emit_sql(args: argparse.Namespace) -> None:
    plan = [
        (email, meta, secrets.token_urlsafe(18))
        for email, meta in _plan(args.tenant_a, args.tenant_b or uuid4(), args.tenant_demo)
    ]
    args.emit_sql.write_text(_sql(plan), encoding="utf-8")
    _write_logins([{"email": e, "password": pw, **meta} for e, meta, pw in plan])
    print(f"SQL for {len(plan)} users written to {args.emit_sql}; run it as the project owner")


if __name__ == "__main__":
    main()
