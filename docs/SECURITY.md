# Security

> **Implemented (M0):** secret hygiene, localhost-only port bindings, input validation of correlation IDs, CI without credentials.
> **Implemented (M1):** hashed API keys, tenant-scoped reads, idempotency conflict detection, append-only audit trail via a least-privilege DB role, strict input validation, problem+json without internals.
> **Implemented (M2):** rate limiting, append-only risk decisions, rules as data (no eval), model artifacts as JSON with sha256 (no pickle), tenant-scoped feature history.
> **Implemented (M4–M5):** LLM without authority (no UPDATE grants), budget caps, Supabase JWT verification, tenant isolation (404), SSRF guard, signed webhooks with derived secrets (ADR-035..038).
> **Implemented (M6):** dependency audit in CI (`pip-audit` over `uv.lock`, fails on any known vulnerability) + Dependabot; `LG_JWT_SECRET` blank = unset and < 32 characters refused; the app role's only DELETE grants are the janitor's bookkeeping tables (`idempotency_records`, `outbox_events` published rows, `consumer_inbox`), asserted by a test; financial and audit tables stay append-only.
> **Implemented (M9):** analyst login through hosted Supabase Auth (ES256); the browser talks only to the Next.js server, which forwards the access token; every page and server action verifies the session against the project's JWKS and the API verifies the token again; role and tenant come only from `app_metadata`, written by an admin-key script (ADR-045).
> Threat-model mitigations marked **Planned** arrive with the milestone shown. Open items are listed at the end.

## Secrets
- `.env` is git-ignored. `.env.example` holds **dev-only** values for the local stack, which must never be reused in hosted environments.
- Compose requires secrets from `.env` (`${VAR:?}`): no defaults are baked into images.
- CI uses no secrets (Testcontainers creates throwaway databases).
- Hosted secrets come from AWS SSM Parameter Store (M10). The LLM key (`OPENAI_API_KEY`) lives only in `.env` / SSM (M4, ADR-035).
- API keys are stored as SHA-256 hashes (M1). Webhook signing secrets are derived from `LG_WEBHOOK_MASTER_KEY` and never stored; they are shown once (M5, ADR-037).

## Network exposure (local)
All compose ports bind to `127.0.0.1`, so nothing is reachable from the LAN. Grafana sign-up is disabled.

## Threat model (STRIDE-style, MVP)
| Threat | Mitigation | Status |
|---|---|---|
| Header injection via correlation ID | Strict charset/length; otherwise replaced with a UUID | **M0, tested** |
| Stolen API key | SHA-256 hash at rest (256-bit random keys, so no KDF needed), per-client status (revoked = 401, same response as unknown); per-client rate limit (429). **Revocation applies within 10 s** because lookups are cached per process (ADR-024) | **M1/M2, tested** |
| Tampering with risk decisions | Append-only `risk_decisions` (app role INSERT/SELECT only); app role can only read `model_registry` | **M2, tested** |
| Malicious or corrupted risk assets | Rules are data (no `eval`); released rule/policy files pinned by SHA-256 in tests; model loaded from JSON (no pickle) and checked against its stored sha256 | **M2, tested** |
| Cross-tenant feature leakage | Feature history is queried and cached per `(client_id, customer_token)` | **M2, tested** (`test_history_is_tenant_scoped`) |
| Cross-tenant data access | Every query scoped by `client_id`; another client's transaction returns the same 404 as a missing one | **M1, tested** (analyst/JWT paths M5) |
| Replayed / duplicated requests | Idempotency keys scoped by client, request-hash mismatch → 409 | **M1, tested** |
| Tampering with audit trail | Append-only table; runtime role `ledgerguard_app` has INSERT/SELECT only, no DDL | **M1, tested** |
| Leaking internals in errors | problem+json; 500 bodies carry only a correlation ID; 422s echo field locations, never submitted values | **M1, tested** |
| Money precision / type confusion | `amount_minor` must be a JSON integer (floats, strings, booleans rejected); BIGINT + CHECK in the DB | **M1, tested** |
| Analyst privilege escalation / cross-tenant access | JWT verified (signature, alg allowlist, exp, iss, aud); role + tenant only from `app_metadata`; analyst must have a tenant; other tenant's case = 404; merchant API keys never accepted | **M5, tested** (wrong role, wrong tenant, forged, expired, alg=none) |
| Webhook spoofing / replay | HMAC-SHA256 over `timestamp.body`, 5-minute tolerance, constant-time compare; secrets derived from a master key, never stored | **M5, tested** |
| SSRF via webhook URLs | https only, no credentials, all resolved IPs public (checked at registration and before each send), no redirects; DNS-rebinding residual closed by egress proxy (M10) | **M5, tested** |
| **Prompt injection** (identifiers in evidence) | LLM is advisory only and has no tools; evidence passed as delimited JSON data and declared untrusted; identifiers restricted to `[A-Za-z0-9_-]` at the API; strict output schema; every cited ID validated against the evidence pack; no UPDATE grant on decisions | **M4, tested** |
| LLM cost abuse / runaway spend | Mock by default; $2 all-time and $0.25/day caps enforced by locked reservations in Postgres before every call; 500-token output cap; max 2 attempts | **M4, tested** (ADR-035) |
| Dependency vulnerabilities | Locked `uv.lock`; `pip-audit` and Dependabot in CI; `npm audit` for the web app | **M6**, web app **M9** |
| Oversized requests | Bodies over 64 KiB rejected with 413 before parsing | **M5, tested** |
| Stolen analyst session | Session in httpOnly cookies; no token or API URL in the browser bundle; server-side check on every page and action | **M9**, Playwright flow |

## Data
All data is synthetic. `customer_token` is an opaque token, not a PAN or personal identifier. The M11 identifiers (`device_id`, `ip_address`, `email_sha256`, `card_fingerprint`) are synthetic too; a raw email is refused (only a lower-case SHA-256 hex digest is accepted); no real card number or CVV is ever accepted (ADR-046).

## Supabase (M9)
- The Supabase secret key lives only in `.env.supabase-admin` (git-ignored) and is read only by `scripts/seed_dashboard_users.py`. It is not in `.env`, because Compose passes `.env` to every container.
- Only the project URL and the publishable key reach the browser. The project ref appears in `.mcp.json` and M9_WALKTHROUGH.md; it is an identifier, not a credential.
- `backend/apps/web/e2e/.users.json` holds the seeded test users' passwords in plain text. It is git-ignored and was never committed.

## Closed in M9.1 (ADR-049)
- **Dev secrets refused in production:** with `LG_ENV=production`, settings fail to load if `LG_JWT_SECRET` or `LG_WEBHOOK_MASTER_KEY` is a development value from `.env.example` (contains `dev-only` or `change-me`), or if `LG_WEBHOOK_ALLOW_INSECURE` is true (`tests/unit/test_production_settings.py`).
- **Disabled webhook endpoints** get no further attempts (`test_a_disabled_endpoint_gets_no_more_retries`).
- **The summariser can no longer reset a case an analyst acted on** (`test_an_analyst_action_during_summarising_is_not_overwritten`).
- **JWKS key fetch** runs off the event loop (`JwtVerifier.verify_async`).
- **Cross-tenant tests** for `GET /v1/transactions/{id}/decisions` and webhook endpoint list and delete (`test_merchants_cannot_reach_each_others_decisions_or_endpoints`).
- **Webhook delivery log and redelivery (M15)** are scoped to the merchant's own endpoints: another merchant gets 404 for both, so it cannot learn that an endpoint or delivery exists; redelivery is rate-limited with the client and audited (`test_webhook_delivery_log.py`).
- **Assignment and escalation (M14, ADR-052).** An assignee must be an analyst of the case's tenant (the `analysts` directory, filled from verified tokens only); on an escalated case only an admin reassigns, and only the assignee or an admin approves or declines (`test_console_v2.py`). Replaces the open item "`assigned_to` is free text; any analyst can close an escalated case".

## Open items (2026-12-07, tracked in TASKS.md)
| Item | Risk | Owner |
|---|---|---|
| Rotate the Supabase secret key that was pasted in chat during M9 setup | A leaked admin key can create users with any role and tenant | user |
| Turn off public sign-up in the Supabase project | A self-registered user gets no role, so the API refuses them, but the account should not exist | user |
| Tenant isolation rests on query filters, not row-level security | One missing filter would leak across tenants | RLS is a design question for M11 (the M9.1 cross-tenant tests cover `/decisions` and webhook endpoints) |
| Test users' passwords in `e2e/.users.json` | Low while the Supabase project holds no real data | rotate with the key |

A search of the tracked files on 2026-12-07 (provider key patterns, private keys, JWTs, quoted password literals) found placeholders and test fixtures only.
