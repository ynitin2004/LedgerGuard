# Architecture

> **Implemented (M0):** repository layout, configuration, logging, correlation IDs, OTel export, DB engine, Alembic baseline, `/healthz`, `/readyz`, local infrastructure.
> **Implemented (M1):** domain + application layers, SQLAlchemy repositories and Unit of Work, `/v1/transactions`, API-key auth, idempotency, audit trail, problem+json errors, least-privilege DB role, janitor worker.
> **Implemented (M2):** `risk/` (features, rules, LR scoring, policy, engine), synthetic generator, Redis velocity windows with a Postgres fallback, model registry, decision per transaction in the same DB transaction, decisions endpoint, rate limiting, replay verification, containerised benchmark.
> **Implemented (M3):** transactional outbox, outbox publisher (SKIP LOCKED), `txn.events` + retry + DLQ topics, consumer base with inbox dedup and batch processing, feature-updater, DLQ replay, reconcile command, consumer-lag and outbox-backlog metrics, workers in containers.
> **Implemented (M4):** advisory AI investigator: evidence packs with stable IDs, cases for review/decline payments, `gpt-5.4-nano` summaries with strict-schema + citation validation, `needs_review` fallback, budget ledger with all-time and daily caps (ADR-035/036).
> **Implemented (M5):** analyst API with Supabase JWT, tenant-scoped case queue and actions, case state machine, overrides as appended decisions, signed webhooks with a fixed retry schedule and SSRF guard, admin endpoints (ADR-037/038).
> **Implemented (M6):** stage spans and metrics, Jaeger, recording rules and alerts, Redis circuit breaker, 503 on database trouble, PgBouncer profile, retention for event bookkeeping (ADR-026 to ADR-030, ADR-039).
> **Implemented (M7–M8.1):** retrieval corpus, `tsvector` baseline, chunkers, hybrid retrieval with rerank on local models, the internal retrieval service (ADR-040 to ADR-044).
> **Implemented (M9):** analyst dashboard, Next.js backend-for-frontend with hosted Supabase Auth for login (ADR-045).
> Everything marked **Planned (Mx)** is agreed design, not yet code: M10 from Final Plan v2, M9.1 and M11–M15 from [ROADMAP.md](ROADMAP.md) (ADR-046).

## Style
A modular monolith plus worker roles (ADR-001). One core package, one API process, and one worker entrypoint with roles.

```mermaid
flowchart LR
  client[API client] -->|HTTPS + X-API-Key| api[backend/apps/api FastAPI]
  analyst[Analyst browser] --> web[backend/apps/web Next.js BFF M9]
  analyst -.->|login only| sb[(Supabase Auth, hosted)]
  web -->|Bearer Supabase JWT| api
  api -.->|JWKS| sb
  api -->|one transaction| pg[(Postgres 16)]
  rag[apps/rag_service M8.1, internal] -->|chunks, read-only| pg
  api -.->|features, cache| redis[(Redis)]
  pg -->|outbox rows| pub[worker: outbox-publisher M3]
  pub --> rp[[Redpanda txn.events]]
  rp --> fu[worker: feature-updater M3] --> redis
  rp --> ss[worker: shadow-scorer M12<br/>challenger scores, never decides] --> pg
  rp --> inv[worker: investigator M4] --> llm[(OpenAI LLM, budget-capped)]
  rp --> wh[worker: webhook-sender M5] --> ext[client webhooks]
  inv --> pg
  api & pub & fu & inv & wh -->|OTLP| otel[OTel Collector] --> prom[Prometheus] --> graf[Grafana]
  otel --> jaeger[Jaeger traces M6]
```

## Module boundaries (`backend/packages/ledgerguard/src/ledgerguard/`)
| Module | Responsibility | May import | Status |
|---|---|---|---|
| `domain/` | Pure dataclasses/enums, state machines, Money, errors | stdlib only | **M1: transactions, canonical hashing, API keys. M5: case state machine, webhook signing** |
| `risk/` | Features, rules, LR scoring, policy, engine, dataset builder (pure) | domain | **M2: implemented** |
| `application/` | Use cases; depend on repository **protocols** (`ports.py`) | domain, risk, events | **M1: CreateTransaction, GetTransaction, authenticate, register client, janitor purge. Later: events (M3), investigation (M4), analyst and webhooks (M5), retrieval (M8), overview (M9)** |
| `infrastructure/` | SQLAlchemy backend/models/repositories/UoW, Redis, Kafka, LLM, auth | everything above | **M0: engine, migrations, probes. M1: models, repositories, UoW. Later: Redis windows (M2), Kafka (M3), LLM client (M4), JWT verifier (M5), fastembed (M8)** |
| `events/` | Versioned event schemas, envelope, retry/DLQ routing (pure) | — | **M3: implemented** (publisher/consumer use cases in `application/events.py`, Kafka adapter in `infrastructure/kafka.py`, worker loops in `backend/apps/worker/events.py`) |
| `investigation/` | Evidence gatherer, prompts, output schema, validator | domain, application | **M4: implemented. M8: `kb:` handbook excerpts in the evidence pack** |
| `rag/` | Corpus (parser + seeded case-note generator), chunkers, dense index + RRF, eval metrics, grounded-answer and faithfulness contracts (pure). Wired by `application/retrieval.py` (lexical / dense / hybrid / hybrid + rerank over `chunks`) with local fastembed models (`infrastructure/embeddings.py`, `rag` dependency group, never in the API image) | — | **M7: corpus, `tsvector` baseline; pgvector not justified (ADR-040). M8: chunks (0009), hybrid + rerank selected on dev (held-out recall@6 0.817 vs 0.772), `evals.yml` gate, faithfulness 0.941; investigator cites `kb:` chunks (ADR-041/042/043). M8.1: weighted titles, soft routing by document kind (`rag/routing.py`), int8 rerank over 15 candidates, 2 ONNX threads, answers from parent documents; Golden v2 recall@6 0.942, p99 195 ms via the retrieval service (ADR-044)** |
| `observability/` | structlog, correlation IDs, OTel | — | **M0: implemented** |
| `config.py` | Typed settings (`LG_*` env vars) | — | **M0: implemented** |

Rules: `domain` never imports infrastructure. Routers call use cases only. Dependencies are wired in the app lifespan / `backend/apps/api/deps.py` (no DI framework).

## Composition root
`backend/apps/api/main.py:create_app()` configures logging and builds resources in the lifespan: the async engine, Unit of Work factory, use cases (M1), Redis client and readiness probes. Resources are stored on `app.state`, and `deps.py` hands them to routes. Tests inject fakes through `create_app(settings, probes=...)` instead of monkeypatching. `backend/apps/api/problems.py` installs the RFC 9457 handlers. Workers have their own entrypoint, `python -m apps.worker <role>` (M1: `janitor`).

## Unit of Work (M1)
`SqlAlchemyUnitOfWork` is one `AsyncSession`, which means one database transaction. Repositories share its session. It is single use and rolls back on exit unless `commit()` was called, so business writes never autocommit. Use cases receive a `UnitOfWorkFactory` protocol and never see SQLAlchemy.

## Health and readiness (M0, ADR-011)
| Endpoint | Meaning | Checks | Failure |
|---|---|---|---|
| `/healthz` | Process alive | none | — (always 200 while the loop runs) |
| `/readyz` | Can serve traffic correctly | Postgres reachable **and** `alembic_version` = code head (required); Redis, Redpanda (optional) | 503 if a required check fails; 200 `degraded` if only optional ones fail |

## Hot path, target p99 < 100 ms
`auth → canonical hash → UoW.begin → INSERT idempotency (PG unique PK resolves races) → features (Redis, PG fallback) → rules + model → policy → INSERT transaction, risk_decision, audit_event, outbox_event → UPDATE idempotency response → commit → 201`. No LLM and no vector search on this path.
**Implemented (M2):** auth (cached in-process, ADR-024), rate limit (Redis, fail-open), canonical hash, idempotency claim (returns the DB clock), customer history (one indexed query), velocity (Redis windows or the same history, ADR-023), features, rules, model, policy, then INSERT transaction (born `evaluated` with its decision), risk_decision and audit_event, store the response, and commit. The Redis window is updated after commit. **M3:** the outbox event is inserted in the same transaction (about +2 ms at p50).
Measured: 200 RPS with p99 42–59 ms (BENCHMARK.md).

## Risk decisioning (M2)
Since M16 (ADR-054) the thresholds belong to a model: `policy/by-model.yaml` maps a model version to its thresholds version (`v3` → 1.2), read on every model swap, so activation and rollback also switch thresholds; a model not listed uses `LG_POLICY_VERSION` (1.1). The engine accepts a logistic or a tree model; `v2` (logistic) is active and `v3` (LightGBM) the shadow, because `v3` failed its latency gate.
```mermaid
flowchart LR
  hist[(30-day history<br/>Postgres)] --> feat[compute_features]
  vel[(velocity windows<br/>Redis, PG fallback)] --> feat
  feat --> snap[feature_snapshot]
  snap --> rules[rules v1.1<br/>YAML]
  snap --> model[LR model v2<br/>JSON, pure Python]
  rules --> pol[policy v1.1<br/>thresholds]
  model --> pol
  pol --> dec[decision + score + reason codes]
  snap & dec --> rd[(risk_decisions<br/>append-only)]
```
- One pure function computes features for serving, training (`risk/dataset.py`) and replay, so they cannot diverge.
- The engine is an immutable `(rules, model, policy)` triple. `RiskEngineProvider` loads rules and policy from files and the active model from `model_registry`, lazily. A missing model makes `/readyz` 503 and `POST` 503 without writing anything; registering one makes the running API ready.
- Training (`backend/scripts/train_model.py`) happens offline on synthetic data. The artifact is JSON, registered with its sha256 (ADR-020/021).

## Cold path (M3; investigator consumer M4, webhook sender M5)
```mermaid
flowchart LR
  api[API hot path] -->|same DB txn| ob[(outbox_events)]
  ob -->|SKIP LOCKED batches, N publishers| pub[outbox-publisher]
  pub -->|idempotent producer, key=txn id| t[[txn.events x6]]
  t --> fu[feature-updater group<br/>batch inbox, 1-6 replicas] --> r[(Redis windows)]
  fu -. failure .-> rt[[txn.events.retry]] -. backoff .-> fu
  rt -. attempts exhausted / poison .-> dlq[[txn.events.dlq]] -. replay-dlq .-> rt
```

`outbox-publisher (FOR UPDATE SKIP LOCKED, batch 100) → txn.events (key = transaction_id) → consumers`. Each consumer inserts into `consumer_inbox` and applies side effects in one Postgres transaction, then commits the offset. Transient errors go to `txn.events.retry` (exponential backoff + jitter, max 5), then `txn.events.dlq`, with a replay CLI.

## Local infrastructure (M0, `docker-compose.yml`)
| Service | Image | Host port | Purpose |
|---|---|---|---|
| postgres | pgvector/pgvector:0.8.0-pg16 | 55432 | System of record (5432 is often taken on dev hosts) |
| redis | redis:7.4-alpine | 6379 | Feature windows, response cache, budgets (degradable) |
| redpanda | redpanda:v24.2.7 | 19092 | Kafka-API broker for domain events |
| redpanda-console | console:v2.8.0 | 8080 | Inspect topics, consumer groups, DLQ |
| otel-collector | opentelemetry-collector-contrib:0.111.0 | 4317/4318 | Receives OTLP; exports metrics for Prometheus, traces to Jaeger |
| jaeger | jaegertracing/jaeger:2.10.0 | 16686 | Trace backend, in-memory (M6, ADR-039) |
| prometheus | prom/prometheus:v2.54.1 | 9090 | Metrics storage, recording rules, alerts (M6) |
| grafana | grafana/grafana:11.2.2 | 3000 | Dashboards (Prometheus + Jaeger datasources, overview dashboard provisioned) |
| pgbouncer (profiles `bench`, `workers`) | edoburu/pgbouncer:v1.24.1-p0 | — | Transaction pooling for app containers when `APP_DB_HOST=pgbouncer` (M6, ADR-026) |
| renderer (profile `screenshots`) | grafana/grafana-image-renderer:3.12.0 | — | PNG export of dashboards (README screenshot) |

All ports bind to 127.0.0.1. Every service has a healthcheck except the distroless collector, whose health is shown by Prometheus target status. Production compose (`compose.prod.yml`) is M10.

## Retrieval service (M8.1, ADR-044)
`apps/rag_service` is an internal FastAPI process built from the retrieval image (`infra/rag/Dockerfile`). The image has the `rag` dependency group and the embedding and reranker models baked in. It starts with compose profile `rag`, publishes only on 127.0.0.1:8002, and is limited to 4 CPUs.

**Startup.** The service loads the models and the dense index once at start-up and runs one warm-up search. All of that takes about 0.86 s, and `/readyz` reports ready only when it is finished.

**Endpoints.** `POST /v1/retrieve` returns ranked chunks and the time each stage took.

**Limits.**
- It runs one search at a time, because the models already use the whole CPU budget.
- ONNX uses a fixed 2 threads per model. Inside a container, `os.cpu_count()` sees all 28 host CPUs, and letting ONNX size its thread pool from that is what made M8 slow there.
- It reads chunks as the app role.
- It has no auth and is never on the payment path. The API image still loads no models, and M9 calls this service.

## Analyst dashboard (M9, ADR-045)
`backend/apps/web` is a Next.js 16 app on 127.0.0.1:3001 that works as a backend for the frontend. The browser talks only to the Next.js server, which forwards the user's Supabase access token to the analyst API.

**Auth and data.**
- **Login:** hosted Supabase Auth, used for login only. Tokens are ES256.
- **Verification:** every page and server action verifies the session with `getClaims()`, and the API verifies the same token against the project's JWKS.
- **Data:** stays in the local Postgres. Supabase holds only the user accounts, with role and tenant in `app_metadata`.

**Rendering.**
- Cache Components and partial prerendering are on: the page shell is static, and everything that depends on the session streams inside Suspense.
- A side effect: a not-found page for another tenant's case keeps HTTP 200 (documented Next.js behaviour; every page is `noindex` via the root layout), and the API's 404 means no data reaches the page.

**Pages (M9.1 additions).**
- **`/` landing page:** public, static, light theme. Its numbers come from repository results (`lib/landing-facts.ts`). The motion respects `prefers-reduced-motion`.
- **`/overview`:** the tenant's decision mix, top reasons, case backlog and analyst actions (`GET /v1/overview`; admins see all tenants and LLM spend). A system-health panel queries Prometheus from the Next.js server (`LG_PROMETHEUS_URL`); those numbers are system-wide, not per tenant.
- **`/rules`:** the served rules, thresholds and model, read-only (`GET /v1/risk/config`).
- The console (everything behind sign-in) uses the dark theme; the landing page alone is light.

**Tests.**
- **End to end:** Playwright, locally only, against the real stack.
- **CI:** lint, type check, build and `npm audit`.

Walkthrough: [M9_WALKTHROUGH.md](M9_WALKTHROUGH.md).

## Deployment — Planned (M10, runs after M15)
One EC2 host with `compose.prod.yml` and Caddy TLS, Supabase Postgres and Auth, secrets from SSM, and images built by GitHub Actions. The ECS/Fargate path is documented only.

## Planned after M9 (ADR-046, [ROADMAP.md](ROADMAP.md))
Not code yet, except where marked.
- **M11 fraud signals (implemented):** optional device, IP, email-hash and card-fingerprint identifiers on payments (columns on `transactions`, migration 0012); five device features in the shared feature function, rules 1.1 and `lr-v2` (one tenant-scoped indexed device query on the hot path, only when a device is sent); `device_link` case evidence and a two-hop related-entities endpoint over the device index, no graph database (ADR-047). Only devices are linked; the other identifiers are stored.
- **M12 model governance (implemented):** the LightGBM challenger scores every decision in shadow (`shadow-scorer` → `shadow_scores`), never an input to it; every API process picks up a newly active model within `model_refresh_s` (5 s) without a restart; rollback to the previous version is one audited call (ADR-048).
- **M13 outcomes (implemented, ADR-051):** simulated disputes and chargebacks as events, an append-only label table with source and availability time, training sets cut at a point in time.
- **M15 reliability (implemented, ADR-053):** frozen event contracts (`backend/tests/contract/`), merchant webhook delivery log and redelivery, failure drills F14–F18, `scripts/bench_regression.py`, optional investigator CPU cap (`LG_INVESTIGATOR_CPUS`).
- **M14 console v2 (implemented, ADR-052):** sidebar shell, queue with score and analysis panel, case page with actions, activity and a Related tab (connection graph), Models page; [DESIGN.md](DESIGN.md).
- The hot path keeps its rule: no LLM, no vector search, and no dependency on any consumer.

## AI investigation (M4)
```mermaid
flowchart LR
  t[[txn.events]] --> o[CaseOpener<br/>inbox consumer] -->|review/decline only| c[(investigation_cases<br/>evidence pack)]
  c -->|lease, SKIP LOCKED| s[CaseSummarizer]
  s -->|reserve worst-case cost| u[(llm_usage<br/>$2 total, $0.25/day)]
  s -->|outside any DB txn| l[LLM gpt-5.4-nano<br/>strict JSON schema]
  l -->|validate schema + evidence IDs| s
  s -->|summarized / needs_review| c
```
The investigator can write only `investigation_cases` and `llm_usage`; decisions are protected by grants. See ADR-035 (provider, budget) and ADR-036 (evidence contract, prompt injection, token efficiency).

