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
All data is synthetic. `customer_token` is an opaque token, not a PAN or personal identifier. The identifiers planned for M11 (device, IP, email hash, card fingerprint) are synthetic too; no real card number or CVV is ever accepted (ADR-046).

## Supabase (M9)
- The Supabase secret key lives only in `.env.supabase-admin` (git-ignored) and is read only by `scripts/seed_dashboard_users.py`. It is not in `.env`, because Compose passes `.env` to every container.
- Only the project URL and the publishable key reach the browser. The project ref appears in `.mcp.json` and M9_WALKTHROUGH.md; it is an identifier, not a credential.
- `backend/apps/web/e2e/.users.json` holds the seeded test users' passwords in plain text. It is git-ignored and was never committed.

## Open items (2026-12-07, tracked in TASKS.md M9.1)
| Item | Risk | Owner |
|---|---|---|
| Rotate the Supabase secret key that was pasted in chat during M9 setup | A leaked admin key can create users with any role and tenant | user |
| Turn off public sign-up in the Supabase project | A self-registered user gets no role, so the API refuses them, but the account should not exist | user |
| The dev values of `LG_JWT_SECRET` and `LG_WEBHOOK_MASTER_KEY` from `.env.example` are accepted when `LG_ENV=production`, and so is `webhook_allow_insecure` set to true (it is off by default) | A deploy that copies `.env.example` runs with public secrets | M9.1 |
| A disabled webhook endpoint still receives scheduled retries | Data keeps going to an endpoint the merchant turned off | M9.1 |
| The summariser can reset a case an analyst closed | The case status stops matching the audited action (the override decision itself is not changed) | M9.1 |
| `assigned_to` is free text; any analyst can close an escalated case | Weak separation of duties | M14 |
| Tenant isolation rests on query filters, not row-level security; no cross-tenant test for `/decisions` and webhook endpoints | One missing filter would leak across tenants | tests in M9.1; RLS is a design question for M11 |
| Test users' passwords in `e2e/.users.json` | Low while the Supabase project holds no real data | rotate with the key |

A search of the tracked files on 2026-12-07 (provider key patterns, private keys, JWTs, quoted password literals) found placeholders and test fixtures only.
