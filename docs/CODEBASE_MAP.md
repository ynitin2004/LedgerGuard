# Codebase map: where things live and how a request moves

## The only two programs you run
Everything in LedgerGuard's backend is one of these two programs. All the other Python files are a shared library that both import.

| Program | Entry file | Start it | What it does |
|---|---|---|---|
| **API server** | [`backend/apps/api/main.py`](../backend/apps/api/main.py) → `create_app()` | `./scripts/dev.ps1 api` (= `uvicorn --factory apps.api.main:create_app`, inside `backend/`) → http://127.0.0.1:8000, interactive docs at `/docs` | Receives HTTP requests (payments, reads), decides, answers |
| **Worker** | [`backend/apps/worker/__main__.py`](../backend/apps/worker/__main__.py) | `python -m apps.worker <role>` inside `backend/`, or as containers: `./scripts/dev.ps1 workers-up` | Background jobs: `outbox-publisher`, `feature-updater`, `shadow-scorer` (M12: challenger scores beside each decision), `investigator` (AI case summaries), `janitor`, `replay-dlq`, `webhook-redeliver`, `reconcile`, `llm-spend` |

Postgres, Redis, Redpanda and the observability stack run in Docker (`./scripts/dev.ps1 up`, defined in `docker-compose.yml`).

## Folder map
```
LedgerGuard/
├── backend/                      everything Python (one uv project: pyproject.toml, uv.lock)
│   ├── apps/                     the two PROGRAMS (thin: wiring + HTTP/CLI only)
│   │   ├── api/main.py           API entry: builds the FastAPI app, connects DB/Redis
│   │   ├── api/routers/          HTTP endpoints: transactions, outcomes (M13), investigations, overview (overview + risk config, M9; analysts + models, M14), webhooks, admin, health
│   │   ├── api/deps.py           auth (API key), rate limit, hands use cases to routes
│   │   ├── api/problems.py       every error as RFC 9457 problem+json
│   │   ├── rag_service/          internal retrieval service: models + index loaded once, POST /v1/retrieve (M8.1)
│   │   ├── web/                  analyst console, Next.js 16 + Supabase Auth (M9, ADR-045; v2 in M14): app/ pages (overview, cases, models, rules), lib/ auth + API client,
│   │   │                         components/ (shadcn/ui), proxy.ts, e2e/ Playwright flow; its own CLAUDE.md
│   │   └── worker/               worker entry + loops (publisher, consumers, janitor), rag.py (rag-ingest, retriever wiring)
│   ├── packages/ledgerguard/src/ledgerguard/   the shared LIBRARY (all business logic)
│   │   ├── domain/               pure rules about money, transactions, idempotency, outcome labels (M13)
│   │   ├── risk/                 features, rules engine, ML scoring, policy, training sets cut at a time and weekly model metrics (M13) (pure)
│   │   ├── events/               event schemas, retry/DLQ routing (pure)
│   │   ├── investigation/        AI case evidence, prompt, output schema + validator (pure)
│   │   ├── rag/                  corpus, chunkers, dense index + RRF, eval + faithfulness metrics, routing.py (soft routing by document kind, M8.1) (pure)
│   │   ├── application/          use cases: CreateTransaction, publish outbox, consume...
│   │   ├── infrastructure/       Postgres (db/), Redis, Kafka, LLM (llm.py), fastembed (embeddings.py) adapters
│   │   ├── observability/        logs, correlation IDs, OpenTelemetry, metrics + stage timing
│   │   └── config.py             all settings (LG_* env vars, read from the root .env)
│   ├── migrations/               database schema history (Alembic)
│   ├── rules/ policy/ models/    versioned risk assets (YAML rules, thresholds, model JSON)
│   ├── corpus/                   retrieval corpus: handbook.md, glossary.md (case notes are generated)
│   ├── evals/                    golden_v1.yaml (tuning), golden_v2.yaml (held out, spent in M8.1), baseline.json (CI gate),
│   │                             human_review/ (40 claims labelled by the user; judge agreement 0.875) + results/ (eval reports, JSON)
│   ├── scripts/                  admin tools: create client, seed data, train/register model, replay check,
│   │                             ingest_corpus.py + eval_retrieval.py (M7), eval_rag.py + eval_faithfulness.py (M8),
│   │                             bench_rag_service.py, bootstrap_intervals.py, sample_claims_for_review.py (M8.1), import_llm_ledger.py (carry the LLM ledger to a new machine),
│   │                             seed_dashboard_users.py, demo_payments.py, show_case_trail.py (M9),
│   │                             M16: evaluate_real_data.py (IEEE-CIS), search_thresholds.py (promotion gate 1), retrain_on_labels.py,
│   │                             eval_investigator.py (real LLM batch), fetch_regulations.py + eval_real_corpus.py (Regulation E/Z),
│   │                             simulate_outcomes.py + model_metrics.py (M13)
│   └── tests/                    unit/, integration/ (real Postgres/Redis/Redpanda), concurrency/,
│                                 contract/ (frozen released event versions, M15)
├── infra/                        Dockerfiles + config: Postgres, OTel, Prometheus (+ alert rules),
│                                 Grafana (+ dashboard), bench/scale.yml (API replicas)
├── docker-compose.yml            local stack (and the containerised API/workers profiles)
├── load/                         k6 suite (hot, mixed, soak) + committed benchmark results
├── scripts/                      dev.ps1 + Makefile task runners; chaos.py (failure drill), bench_regression.py (M15),
│                                 scale_test.py (replicas, PgBouncer), rag_cold_start.sh (M8.1)
└── docs/                         architecture, decisions (ADRs), tasks, benchmarks, this map,
                                  ROADMAP.md (what comes after M9), DESIGN.md (console direction)
```

**Why "so many files":** the library is split by *job*, so each part can be tested on its own. `domain/`, `risk/` and `events/` never touch a database or network. That's what makes decisions replayable and the tests fast. `application/` holds the steps of each use case. `infrastructure/` is the only place that talks to Postgres, Redis or Kafka.

## Life of one payment through the files
`POST /v1/transactions`:
1. `apps/api/main.py`: the app built by `create_app()` receives the request; `observability/correlation.py` tags it with a correlation ID.
2. `apps/api/routers/transactions.py`: validates the JSON body (Pydantic) and the `Idempotency-Key` header.
3. `apps/api/deps.py`: checks the `X-API-Key` (cached lookup) and the per-client rate limit (Redis).
4. `application/transactions.py` → `CreateTransaction`: one database transaction, opened through `infrastructure/db/uow.py`:
   - claim the idempotency key (`infrastructure/db/repositories.py`);
   - read the customer's history and velocity windows (`infrastructure/redis.py`);
   - compute features → rules → model → policy (`risk/features.py`, `rules.py`, `model.py`, `policy.py`, `engine.py`);
   - insert the transaction, risk decision, audit event and **outbox event**, store the response, commit.
5. The router returns the decision as JSON. Errors anywhere become problem+json (`apps/api/problems.py`).
6. Later, in the worker: `apps/worker/events.py` publishes the outbox event to Redpanda; consumers (`application/events.py`) process it exactly once.

## How the frontend talks to the backend (API in M5; dashboard in M9, ADR-045)
- **Protocol:** HTTPS + JSON REST under `/v1`. The API publishes its contract at `/openapi.json`. The dashboard keeps hand-written types for the endpoints it uses (`backend/apps/web/lib/types.ts`).
- **Two kinds of callers, two kinds of auth:**
  - *Merchants' servers* (machine to machine) send `X-API-Key`. An API key **never goes into a browser**.
  - *Analysts* log in with Supabase Auth. The browser talks **only to the Next.js server** (a backend for the frontend), which forwards `Authorization: Bearer <access token>` to the API (`lib/api.ts`). The API verifies the token again against the project's JWKS and reads the role (`analyst` / `admin`) and tenant from `app_metadata`.
- **No CORS:** the browser never calls the API, so the API needs no browser origin allowlist.
- **Errors:** always RFC 9457 problem+json with a `correlation_id`, so the UI can show one ID that support can trace through logs.
- **Lists:** cursor pagination (`?cursor=&limit=`), which stays fast however deep you page.
- **Updates:** pages render on request and revalidate after each action; there is no polling yet.
- **Hosting:** local on 127.0.0.1:3001 for now (`next start`). The Vercel deploy was deferred by the user (2026-12-07); where the dashboard is hosted is decided with M10.
- **Pages:** `/` public landing page, `/login`, `/overview`, `/cases`, `/cases/[id]`, `/rules`. Overview, Rules and the landing page were added in M9.1. The landing page's verified numbers live in `lib/landing-facts.ts`; the Overview's system-health panel reads Prometheus server-side (`lib/prometheus.ts`, `LG_PROMETHEUS_URL`). The planned layout changes are in [DESIGN.md](DESIGN.md).

## Where data lives
| Data | Where |
|---|---|
| Payments, decisions, audit, outbox, idempotency, investigation cases, LLM usage | Postgres (the source of truth) |
| Velocity windows, rate-limit counters | Redis (rebuildable cache; never authoritative) |
| Events in flight | Redpanda topics `txn.events`, `.retry`, `.dlq` |
| Rules, thresholds, model | Files in `backend/rules`, `backend/policy`, `backend/models` (model also stored in Postgres) |
| Secrets | `.env` at the repo root (git-ignored) |
