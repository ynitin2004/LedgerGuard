# Security

> **Implemented (M0):** secret hygiene, localhost-only port bindings, input validation of correlation IDs, CI without credentials.
> **Implemented (M1):** hashed API keys, tenant-scoped reads, idempotency conflict detection, append-only audit trail via a least-privilege DB role, strict input validation, problem+json without internals.
> **Implemented (M2):** rate limiting, append-only risk decisions, rules as data (no eval), model artifacts as JSON with sha256 (no pickle), tenant-scoped feature history.
> **Implemented (M4–M5):** LLM without authority (no UPDATE grants), budget caps, Supabase JWT verification, tenant isolation (404), SSRF guard, signed webhooks with derived secrets (ADR-035..038).
> **Implemented (M6):** dependency audit in CI (`pip-audit` over `uv.lock`, fails on any known vulnerability) + Dependabot; `LG_JWT_SECRET` blank = unset and < 32 characters refused; the app role's only DELETE grants are the janitor's bookkeeping tables (`idempotency_records`, `outbox_events` published rows, `consumer_inbox`), asserted by a test; financial and audit tables stay append-only.
> Threat-model mitigations marked **Planned** arrive with the milestone shown.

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
| Dependency vulnerabilities | Locked `uv.lock`; Dependabot/pip-audit in CI | Planned (M6) |

## Data
All data is synthetic. `customer_token` is an opaque token, not a PAN or personal identifier.
| Oversized requests | Bodies over 64 KiB rejected with 413 before parsing | **M5, tested** |
