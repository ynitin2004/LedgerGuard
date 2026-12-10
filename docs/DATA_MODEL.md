# Data Model

> **Implemented:** `0001` baseline (M0). `0002` (M1): `api_clients`, `transactions`, `idempotency_records`, `audit_events` and the `ledgerguard_app` role with its grants. `0003` (M2): `risk_decisions`, `model_registry`, tenant-scoped history index. `0004` (M3): `outbox_events`, `consumer_inbox`. `0005` (M4): `investigation_cases`, `llm_usage`. `0006` (M5): `case_actions`, `webhook_endpoints`, `webhook_deliveries`, case status `escalated`, admin column grants. `0007` (M6): retention deletes for published outbox rows and inbox rows. `0008` (M7): `documents`. `0009` (M8): `chunks`. `0010` (M8.1): chunk titles in the lexical index. `0011` (M9.1, ADR-050): indexes for the workers' hot queries (below the table). `0012` (M11, ADR-047): optional payment identifiers and the device link index. `0013` (M12, ADR-048): shadow model flag, `activated_at`, `shadow_scores`. `0014` (M13, ADR-051): `labels`. `0015` (M13): `model_metric_snapshots`. `0016` (M14, ADR-052): `analysts`; `investigation_cases.due_at` and `resolution`.
> The table list below is all implemented. Planned work is under **Planned tables** at the end. The M11 identifier columns (migration 0012) are implemented and listed with `transactions`.

## Conventions
- UUID primary keys (`gen_random_uuid()`, built into PG13+). `created_at timestamptz NOT NULL DEFAULT now()` everywhere.
- **Money:** `amount_minor BIGINT` + `currency CHAR(3)`, with `CHECK (amount_minor > 0)`. No floats in authoritative data.
- Constraint names come from the naming convention in `infrastructure/db/base.py` (`pk_*`, `fk_*`, `uq_*`, `ck_*`, `ix_*`).
- Multi-tenant columns from day 1; in the MVP each API client is one tenant.
- Enumerations are `text` + `CHECK` constraints (cheaper to evolve than PG enum types).
- Append-only tables (`audit_events`, `case_actions`): the app DB role gets INSERT/SELECT only (`REVOKE UPDATE, DELETE, TRUNCATE`).

## Database roles (implemented M1, ADR-017)
| Role | Used by | Privileges |
|---|---|---|
| schema owner (`POSTGRES_USER`, `LG_MIGRATION_DATABASE_URL`) | Alembic, `backend/scripts/create_api_client.py` | Everything (owns the tables) |
| `ledgerguard_app` (`LG_DATABASE_URL`) | API, workers | `USAGE` on schema; `SELECT` alembic_version, api_clients, model_registry; `SELECT, INSERT` transactions, audit_events, risk_decisions; `SELECT, INSERT, UPDATE, DELETE` idempotency_records; `SELECT, INSERT, UPDATE` outbox_events (publisher marks rows); `SELECT, INSERT` consumer_inbox; `SELECT, INSERT, UPDATE` investigation_cases, llm_usage. Later migrations add grants for `case_actions` (append-only), the webhook tables, column-level admin grants (0006), `DELETE` on published outbox rows and `consumer_inbox` for the janitor (0007), and `SELECT` only on `documents` and `chunks` (0008, 0009); `SELECT, INSERT` on `shadow_scores` and `UPDATE (shadow, activated_at)` on `model_registry` (0013); `SELECT, INSERT` on `labels` (0014) and on `model_metric_snapshots` (0015); `SELECT, INSERT, UPDATE` on `analysts` (0016). The migrations are the exact list. No DDL |

Each migration grants exactly what the code it ships needs; there are no default privileges. The migration creates the role `NOLOGIN` if it is missing. The login password is per environment (local: `infra/postgres/init/10-app-role.sh` on a new volume, or `make db-role` / `./scripts/dev.ps1 db-role` on an existing one).

## Migration workflow
1. Change or add ORM models (from M1) under `infrastructure/db/`.
2. `uv run python -m alembic -c backend/migrations/alembic.ini revision --autogenerate -m "<what>"`, then **review and edit** the generated file. Autogenerate is a draft.
3. Migrations must be backward compatible with the running code (expand → migrate → contract). There are no destructive changes in the same release that stops using a column.
4. `upgrade head`, `downgrade -1` and `upgrade head` must all succeed (the integration test runs a full round trip).
5. Each revision runs in its own transaction (`transaction_per_migration=True`).

## Tables
| Table | Key columns | Milestone |
|---|---|---|
| `api_clients` | id, tenant_id, name, key_hash CHAR(64) UNIQUE (SHA-256), status CHECK (active/revoked) | **M1 ✅** |
| `transactions` | id, client_id FK, merchant_id, merchant_category CHAR(4), customer_token, amount_minor BIGINT CHECK > 0, currency CHAR(3) CHECK `^[A-Z]{3}$`, status CHECK (`created→evaluated→settled_sim/failed_sim`), decision CHECK (approve/decline/review, nullable for seeded history), risk_score numeric(6,5), policy_version, rules_version, model_version, correlation_id; idx (client_id, created_at desc), **(client_id, customer_token, created_at desc)** (M2, replaces customer_token-only), **(client_id, merchant_id, created_at desc) INCLUDE (amount_minor, customer_token)** (M9.1, replaces (merchant_id, created_at desc)); **M11:** device_id, ip_address INET, email_sha256 CHAR(64) CHECK lower-case hex, card_fingerprint (all nullable); idx **(client_id, device_id, created_at desc) INCLUDE (customer_token, status) WHERE device_id IS NOT NULL** | **M1 ✅**, risk columns written at insert since **M2 ✅** |
| `idempotency_records` | PK (client_id FK, key varchar(255)), request_hash CHAR(64), response_status, response_body jsonb, created_at, expires_at (24 h); idx expires_at | **M1 ✅** |
| `audit_events` | id, actor, action, resource_type, resource_id, correlation_id, metadata jsonb; idx (resource_type, resource_id); append-only | **M1 ✅** |
| `risk_decisions` | id, transaction_id FK (idx), rules_version, model_version, thresholds_version, policy_version, decision CHECK, score / model_score numeric(6,5) CHECK 0..1, reason_codes jsonb, feature_snapshot jsonb, evidence_refs jsonb; **append-only** | **M2 ✅** |
| `model_registry` | model_version PK, algo, trained_at, metrics jsonb, artifact_path, **artifact jsonb** (the full model), **artifact_sha256**, active; partial unique index: at most one active | **M2 ✅** |
| `model_registry` (0013) | **shadow** (partial unique index: at most one shadow; CHECK `NOT (active AND shadow)`), **activated_at** (last activation; rollback goes to the latest earlier one; backfilled from created_at for the active row only: earlier activations were never recorded, so an existing database has no rollback target until its next activation). Only `logistic_regression` rows can be activated (repository guard); a tree model can only be the shadow | **M12 ✅** |
| `shadow_scores` | PK (risk_decision_id FK, model_version FK model_registry), score numeric(6,5) CHECK 0..1, created_at; idx (model_version, created_at). **Append-only** for the app role (SELECT, INSERT; UPDATE/DELETE/TRUNCATE revoked). Written by the shadow-scorer worker after the decision; never read by the decision path | **M12 ✅** |
| `labels` | id, client_id FK, transaction_id FK, kind (chargeback, confirmed_fraud, confirmed_legit, refund, dispute_opened, analyst_disposition), label (fraud, legit or NULL), source (merchant, analyst, generator), external_id, actor, occurred_at, available_at (default now()), recorded_at. CHECKs: the label matches the kind (NULL-safe), `source = 'analyst'` exactly for `analyst_disposition`, `available_at >= occurred_at`. UNIQUE (client_id, source, external_id); idx (client_id, available_at), (transaction_id). **Append-only** for the app role (SELECT, INSERT). Written by `POST /v1/outcomes` and by analyst approve/decline | **M13 ✅** |
| `model_metric_snapshots` | id, run_id, client_id FK, model_version FK, role (active, shadow), rules_version, thresholds_version, cutoff, maturity_days, week_start (date, Monday), payments, frauds, flagged, declined, precision_flag, recall_flag, precision_decline, recall_decline, pr_auc (double, NULL when undefined), degraded, computed_at. CHECKs: role; counts consistent (frauds and flagged ≤ payments, declined ≤ flagged); every metric NULL or in [0, 1]. UNIQUE (run_id, model_version, week_start); idx (client_id, computed_at). **Append-only** for the app role (SELECT, INSERT). Written by `scripts/model_metrics.py`, read by `GET /v1/admin/model-metrics` and `GET /v1/models` (M14) | **M13 ✅** |
| `outbox_events` | event_id PK, aggregate_type, aggregate_id, event_type, schema_version, payload jsonb, correlation_id, created_at, published_at NULL, attempt_count, last_error; partial idx (created_at) WHERE published_at IS NULL | **M3 ✅** |
| `consumer_inbox` | PK (consumer_name, event_id), processed_at | **M3 ✅** |
| `investigation_cases` | id, transaction_id FK **UNIQUE**, client_id FK, decision CHECK (review/decline), priority (1 decline, 2 review), status CHECK (`open → summarizing → summarized / needs_review`, `closed`), evidence jsonb (the pack), summary jsonb (validated output), evidence_refs jsonb, llm_model, prompt_version, attempts, last_error, lease_until, assigned_to, created_at, updated_at; idx (status, priority, created_at). Since 0016 (M14): `due_at` (opening time + 4 h for priority 1, 24 h for priority 2; existing cases backfilled), `resolution` (approve or decline: the override that closed the case, CHECK; `COALESCE(resolution, decision)` is the current decision), partial idx (resolution, priority, created_at) WHERE resolution IS NOT NULL | **M4 ✅** |
| `analysts` | user_id (JWT `sub`) PK, tenant_id (NULL only for an admin, CHECK), role CHECK (analyst, admin), email (display only), first_seen_at, last_seen_at; idx tenant_id. Recorded from verified tokens on a user's first request; the assignee directory. App role: SELECT, INSERT, UPDATE (no DELETE) | **M14 ✅** |
| `llm_usage` | id, case_id FK, provider, model, prompt_version, input_tokens, output_tokens, cost_usd numeric(12,8), outcome CHECK (reserved/ok/invalid/timeout/error), created_at. SUM(cost_usd) = project LLM spend (ADR-035) | **M4 ✅** |
| `case_actions` | id, case_id FK, actor_id, actor_role, action CHECK, note, from_status, to_status, correlation_id, created_at; idx (case_id, created_at); **append-only** | **M5 ✅** |
| `webhook_endpoints` | id, client_id FK, url, events text[], status CHECK (active/disabled), created_at. **No secret stored** (derived, ADR-037) | **M5 ✅** |
| `webhook_deliveries` | id, endpoint_id FK, event_id, event_type, attempt, status CHECK (pending/sending/succeeded/failed/dead), payload jsonb, http_status, last_error, next_retry_at, lease_until, created_at; UNIQUE (endpoint_id, event_id, attempt); idx (status, next_retry_at) | **M5 ✅** |
| `documents` | id, source_key **UNIQUE** (`handbook/H-04`, `glossary/velocity-5m`, `case-note/CN-0042`), kind CHECK (handbook/glossary/case_note), title, body, content_sha256, corpus_version, **tsv tsvector GENERATED** (title A, body B), created_at, updated_at; **GIN** idx (tsv). Written by the owner (`ingest_corpus.py`), app role SELECT only | **M7 ✅** |
| `chunks` | **PK (chunker, chunk_id)** (`handbook/H-04#0`), source_key FK → documents.source_key **ON DELETE CASCADE**, kind, ordinal, **title** (the parent document's title, M8.1), text (header + piece), content_sha256, **tsv tsvector GENERATED** (english; title weight A, text weight B, migration 0010), embedding `real[]` (384-d, nullable: lexical-only ingest), embedding_model, created_at; **GIN** idx (tsv), idx (source_key). One row set per chunker (none/fixed/recursive/semantic). **No `vector` column**: ADR-040 found pgvector not justified, so dense search is exact cosine in memory. Written by the owner (`rag-ingest`), app role SELECT only (migration 0009) | **M8 ✅, title M8.1 ✅** |
| `eval_runs` | Not created: eval history stays in committed JSON (`backend/evals/results/`). M9 did not need it in the database | — |

**Worker query indexes (`0011`, M9.1, ADR-050).** `ix_investigation_cases_claimable (priority, created_at) WHERE status IN ('open','summarizing')` serves the investigator's lease; `ix_llm_usage_paid (created_at) INCLUDE (cost_usd) WHERE cost_usd > 0` serves the budget sums (which add `cost_usd > 0`; $0 mock rows change nothing); `ix_transactions_client_merchant_created_at (client_id, merchant_id, created_at DESC) INCLUDE (amount_minor, customer_token)` replaces `ix_transactions_merchant_id_created_at` and makes the investigator's 30-day merchant baseline an index-only scan. `tests/integration/test_worker_query_plans.py` fails if a query stops matching its index.

## Planned tables (ADR-046; shapes are fixed in each milestone's design)
| Table or change | Purpose | Milestone |
|---|---|---|
| Link queries over the identifier columns on `transactions` (implemented in 0012); an index on a further identifier only when a feature uses it, all scoped by `client_id` | Link features and related-entity queries in plain Postgres (ADR-047) | M11 |
| Shadow score on or beside `risk_decisions` (append-only, never an input to the decision) | Challenger evaluation on live traffic (ADR-048) | M12 |

Every new table needs an explicit GRANT for `ledgerguard_app` in its migration (ADR-017).

## Key invariants (enforced from M1)
- One business transaction writes `transactions`, `risk_decisions`, `audit_events`, `outbox_events` and updates `idempotency_records` atomically.
- A decision row is never mutated. Analyst overrides add a new `risk_decisions` row. Enforced by grants since M2.
- A transaction and its first risk decision are written in the same database transaction (M2), so there is never a payment without a decision.
- Idempotency races are resolved by the primary key on `(client_id, key)`, not by application locks.
