# Architecture Decision Records

Format: context → decision → consequences. Status is **Accepted** unless noted.
Source of truth for scope: *LedgerGuard AI — Final Project Plan v2* (supersedes v1).

| ADR | Title | Milestone |
|---|---|---|
| 001 | Modular monolith + worker roles | M0 |
| 002 | Redpanda instead of Apache Kafka | M0 |
| 003 | Pin Python 3.12 | M0 |
| 004 | Postgres 16 locally, Supabase hosted | M0 |
| 005 | Logistic-regression baseline model | M2 (decided) |
| 006 | pgvector gated behind a measured retrieval baseline | M7 (decided) |
| 007 | No Temporal / durable-workflow engine | M0 |
| 008 | asyncpg as the PostgreSQL driver | M0 |
| 009 | Use 127.0.0.1, never `localhost`, for host-side URLs | M0 |
| 010 | k6 runs from Docker, not a host install | M0 |
| 011 | Liveness vs readiness semantics | M0 |
| 012 | Metrics path: OTLP → Collector → Prometheus | M0 |
| 013 | Makefile + PowerShell task runner | M0 |
| 014 | Supabase Auth JWT roles for analysts | M5 (decided) |
| 015 | Package layout and app factory | M0 |
| 016 | Repository location | M0 |
| 017 | Two database roles: schema owner and least-privilege runtime role | M1 |
| 018 | API error and idempotency details | M1 |
| 019 | Tooling pins forced by the primary dev PC | M1 |
| 020 | Rules as data, model as JSON, everything versioned | M2 |
| 021 | Model training runs where numpy can load | M2 |
| 022 | Benchmark the API in a Linux container | M2 |
| 023 | Redis velocity windows with a Postgres fallback | M2 |
| 024 | In-process cache for API-key lookups | M2 |
| 025 | Rate limiting: fixed one-second window per client, fail-open | M2 |
| 026 | Connection pooling with PgBouncer (accepted) | M6 |
| 027 | Time partitioning (deferred; retention instead) | M6 |
| 028 | Read replicas (deferred) | M6 |
| 029 | Autoscaling signals and Kafka partitions (accepted) | M6 |
| 030 | Single region, single primary; sharding out of scope | M6 |
| 031 | Velocity windows: API fast-path write + feature-updater as the reliable writer | M3 |
| 032 | Event pipeline design (outbox, publisher, consumers, retry, DLQ) | M3 |
| 033 | Run the complete test suite in Linux from the Windows dev PC | M3 |
| 034 | All backend code under `backend/` | M4 |
| 035 | LLM provider and the $2 project budget | M4 |
| 036 | Investigation design: evidence contract, two steps, no authority | M4 |
| 037 | Webhooks: derived secrets, SSRF guard, fixed retry schedule | M5 |
| 038 | Analyst access: Supabase JWT, tenant scoping, state machine, overrides as rows | M5 |
| 039 | Observability and resilience changes from M6 measurements | M6 |
| 040 | Is pgvector justified? Decision rule fixed before measuring | M7 |
| 041 | M8 retrieval pipeline: settings and selection rule fixed before measuring | M8 |
| 042 | Local fastembed models instead of AgentRouter embeddings | M8 |
| 043 | Policy excerpts in investigations: lexical retrieval at case-open time | M8 |
| 044 | M8.1 retrieval optimisation: targets, evaluation rules and design | M8.1 |
| 045 | M9 analyst dashboard: Next.js server-side BFF, hosted Supabase Auth for login only | M9 |
| 046 | Roadmap after plan v2: milestones 9.1 and 11–15, M10 last | post-M9 |
| 047 | Entity relationships in Postgres; no graph database without a measured limit | M11 (decided) |
| 048 | Challenger models: offline and shadow only until ADR-005 is met | M12 (decided) |
| 049 | M9.1 fixes: the analyst's status wins, overrides are verified not replayed, disabled endpoints get nothing, one manual redelivery | M9.1 |
| 050 | Hot-path tail regression: Postgres sized for the data, worker queries indexed, `/dev/shm` raised; workers on the same host still cost the tail | M9.1 |
| 051 | Outcomes and labels: append-only labels with `available_at`, analyst labels kept out of training, datasets as of a cut-off | M13 (decided) |
| 052 | Console v2 backend: queue fields, assignee directory, due time, duties on escalated cases | M14 |
| 053 | Hot path with the investigators on the same host: optional CPU cap, realistic load profile; benchmark regression rule (replaced by ADR-054) | M15 |
| 054 | M16 credibility work: IEEE-CIS real-data evaluation, serving the tree model, monitoring under label noise, real LLM runs on real text, capacity and a same-session regression rule | M16 (decided) |
| 055 | Demo merchant: live synthetic traffic, scripted attacks and a console switch | Demo (post-M16) |

---

## ADR-001 Modular monolith + worker roles
**Context.** The system needs a low-latency hot path plus several asynchronous consumers. Microservices would add network hops, deployment surface and distributed-transaction problems without benefit at portfolio scale.
**Decision.** One importable core package (`backend/packages/ledgerguard`), one API process (`backend/apps/api`), one worker entrypoint whose role is chosen on the command line (`backend/apps/worker`). Boundaries are enforced by package structure: `domain` has no I/O imports; `application` depends on repository protocols; routers call use cases only.
**Consequences.** Simple deploys (one image, many roles); scaling is per role; module boundaries must be kept by review and import discipline rather than by the network.

## ADR-002 Redpanda instead of Apache Kafka
**Context.** The outbox needs a Kafka-API broker locally and in CI.
**Decision.** Redpanda: a single binary, no ZooKeeper or KRaft tuning, starts in seconds, about 1 GB RAM in dev mode, and ships Console. Client: `confluent-kafka` with `enable.idempotence=true`, `acks=all` (M3).
**Consequences.** 100 % Kafka-API compatible, so code and skills transfer. Pick Kafka or MSK instead when managed operations, Kafka Connect connectors or organisational standards require it.

## ADR-003 Pin Python 3.12
**Context.** The host has 3.14 as its system Python; wheels for scikit-learn, confluent-kafka and testcontainers dependencies are most reliable on 3.12.
**Decision.** `.python-version` = 3.12 and `requires-python = ">=3.12,<3.13"`. uv uses an existing user-level 3.12 interpreter (`uv python install 3.12` if absent). The system Python is never modified.
**Consequences.** Revisit when 3.13 and 3.14 wheels are universal for the stack.

## ADR-004 Postgres 16 locally, Supabase hosted
**Decision.** Local and CI use `pgvector/pgvector:0.8.0-pg16`, so Phase 2 needs no image swap. Hosted (M10) uses Supabase Postgres + Auth. Supabase RLS, Storage and Edge Functions are not used in the MVP.
**Consequences.** Migrations must stay plain PostgreSQL (no Supabase-only features) so the same Alembic history applies everywhere.

## ADR-005 Logistic-regression baseline model
Gradient boosting is adopted only if it improves PR-AUC by ≥ 0.05 on the held-out synthetic set. Metrics are recorded in MODEL_CARD.md.

## ADR-006 pgvector gated behind a measured retrieval baseline
The `vector` extension is **not** enabled until M7 measures a Postgres `tsvector` baseline (recall@6 on a 60-question golden set). M8 adopts pgvector only if the data justifies it. The M0 baseline migration therefore enables no extensions. **M7 outcome (ADR-040): not justified; the extension stays off.**

## ADR-007 No Temporal / durable-workflow engine
The outbox, idempotent consumers, retry topics and a DLQ cover the MVP's reliability needs with infrastructure already present. Revisit if multi-step human-in-the-loop workflows exceed what case state machines handle.

## ADR-008 asyncpg as the PostgreSQL driver
**Context.** psycopg 3's async mode cannot run on Windows' default `ProactorEventLoop`, which is what uvicorn and `asyncio.run` use on the primary dev machine.
**Decision.** SQLAlchemy 2 async engine with `asyncpg` for the app, Alembic (async `env.py`) and tests.
**Consequences.** One driver everywhere. `postgresql+asyncpg://` URLs. Sync scripts (M2 training) use the same engine via `asyncio.run`.

## ADR-009 Use 127.0.0.1, never `localhost`, for host-side URLs
**Context.** Measured on the dev machine (2026-11-05): an asyncpg connect to `localhost:55432` took **2.04 s**, while `127.0.0.1:55432` took **0.01 s**. Windows resolves `localhost` to `::1` first, compose publishes on IPv4 only, and the IPv6 attempt times out before falling back. `/readyz` timed out at 2 s because of this.
**Decision.** All host-side URLs in `.env.example`, settings defaults and the Redpanda external advertised address use `127.0.0.1`.
**Consequences.** New connections cost the expected time; the hot-path p99 target is not distorted by name resolution.

## ADR-010 k6 runs from Docker
The plan listed `winget install k6` in M0. k6 is first used in M2 and the execution rules require approval for system installs. Instead, load tests run with `docker run grafana/k6` (pinned tag chosen in M2). Nothing is installed on the host.

## ADR-011 Liveness vs readiness semantics
- `/healthz` (liveness): the process and its event loop respond. It touches no dependencies, so a database outage never causes restart loops.
- `/readyz` (readiness): 503 if **Postgres** is unreachable or its Alembic revision differs from the code's head. Redis and Redpanda are reported but never fail readiness: plan A8 degrades around Redis (Postgres fallback), and A9 makes broker outages invisible to the hot path (outbox). Removing instances from the load balancer for a degradable dependency would turn a partial outage into a full one.
- Each probe has a timeout (`LG_READINESS_TIMEOUT_S`, default 2 s), and probes run concurrently.

## ADR-012 Metrics path: OTLP → Collector → Prometheus
The app exports traces and metrics over OTLP/HTTP to the OpenTelemetry Collector. The collector exposes app metrics on `:8889` for Prometheus, and Grafana reads Prometheus. The app has no `/metrics` endpoint, which keeps one path and allows vendor-neutral backends later. Probe endpoints are excluded from instrumentation. Traces use the collector's debug exporter until a trace backend is chosen in M6.

## ADR-013 Makefile + PowerShell task runner
`make` is not installed on the Windows dev machine. The `Makefile` serves CI, Linux and EC2. `scripts/dev.ps1` mirrors every target on Windows. Both stay in sync in the same PR.

## ADR-014 Supabase Auth JWT roles for analysts
The analyst role lives in `app_metadata.role` ∈ {analyst, admin}. The verifier is pluggable so local dev can mint JWTs with a dev secret (`scripts/mint_dev_jwt.py`, M5).

## ADR-015 Package layout and app factory
`backend/packages/ledgerguard` uses a `src/` layout (`backend/packages/ledgerguard/src/ledgerguard/...`), so tests import the installed package, not the working tree by accident. The root project is a non-packaged uv workspace root holding `backend/apps/` (run from the repo root). The API is built by `create_app()` and run with `uvicorn --factory`. No module-level app exists, so importing never reads settings or opens connections.

## Notes on pinned images
`redpandadata/console` is pinned to **v2.8.0**. A truncated v2.7.2 pull on the dev machine left corrupted layers, and v2.8.0 was verified intact. All images are pinned to exact tags in `docker-compose.yml`.

## ADR-016 Repository location
**Context.** Plan v2 put the repo at `C:\dev\ledgerguard` (outside OneDrive). The user's VS Code workspace is `C:\Users\SSIPLIT1538\Downloads\guard`, and they asked for the project to live there.
**Decision.** The repository root is `C:\Users\SSIPLIT1538\Downloads\guard`. That folder is not synced by OneDrive, so the plan's reason (R2: OneDrive + Docker bind mounts) still holds.
**Consequences.** Nothing in the code or config depends on the path. The compose project name stays `ledgerguard`, so existing data volumes are reused.
**Finding.** Windows Application Control blocks some console-script shims (e.g. `.venv\Scripts\alembic.exe`, os error 4551) in this folder. All task runners, CI and docs therefore invoke tools as `uv run python -m <tool>`, which works on every platform.

## ADR-017 Two database roles: schema owner and least-privilege runtime role
**Context.** Plan v2 requires `audit_events` to be append-only for the application (`REVOKE UPDATE, DELETE`). A REVOKE means nothing while the API connects as the table owner.
**Decision.** Migrations and admin scripts connect as the owner (`LG_MIGRATION_DATABASE_URL`). The API and workers connect as `ledgerguard_app` (`LG_DATABASE_URL`). Each migration grants exactly the privileges its code needs; there are no default privileges, so a new table is invisible to the app until a reviewed GRANT says otherwise. The migration creates the role `NOLOGIN` if it is missing. The login password is environment configuration (local: a Postgres init script; hosted: set once by the operator). Roles are cluster-wide, so downgrades revoke privileges but keep the role.
**Consequences.** The audit trail, API-client table and schema are protected from app bugs and from a compromised app process, and tests prove it. One more connection string to manage. Existing local volumes need `db-role` once.

## ADR-018 API error and idempotency details
- Errors are RFC 9457 problem+json. Problem `type`s are URNs (`urn:ledgerguard:problem:<name>`): stable identifiers that don't imply a documentation URL that doesn't exist.
- Missing/invalid `Idempotency-Key` is `422` like any other validation error, not `400`, so clients handle one validation shape.
- Missing, unknown and revoked API keys share one `401`, so the response doesn't reveal which keys exist. Another client's transaction is `404`, not `403`.
- The claim is a single `INSERT … ON CONFLICT DO UPDATE … WHERE expires_at <= now()`. It covers new keys, expired keys (taken over) and live keys (waits on the PK, then re-reads) without raising, so the transaction stays usable and no app lock or retry loop is needed.
- Replays carry `Idempotent-Replayed: true` and the stored `jsonb` body. It is the same JSON document, though key order may differ.
- Rate limiting (plan A8) is deferred to M2 together with Redis on the hot path.

## ADR-019 Tooling pins forced by the primary dev PC
- **Hypothesis `<6.156`.** Since 6.156.1 (2026-07-03) Hypothesis imports a compiled `_native` extension. Windows Application Control on the primary dev PC blocks it ("DLL load failed … Application Control policy"), the same policy as ADR-016. 6.155.x is pure Python and fully featured for our use. Revisit when this PC is no longer used.
- **`tzdata` (dev).** Alembic's `timezone = UTC` needs the IANA database, which Windows doesn't ship; `tzdata` is the official data-only package.

## ADR-020 Rules as data, model as JSON, everything versioned
**Context.** Plan s.7 needs reproducible decisions: the same snapshot + versions must give the same answer forever.
**Decision.**
- Rules are YAML data (`backend/rules/v<version>.yaml`): `feature <op> value` conditions, all of which must hold. There is no expression language and no `eval`, so a rules file cannot run code. Policy thresholds live in `backend/policy/v<version>.yaml`. The file name must equal the declared version, and released files are pinned by SHA-256 in a test, so editing a released version fails CI.
- The model is exported as JSON (standardisation, coefficients, intercept, metrics) and stored whole in `model_registry.artifact` with its sha256. The API scores it in pure Python. There is no pickle (no code execution on load) and no numpy at runtime.
- Scores are rounded to 5 decimals *before* the policy compares them, which is the precision stored in `numeric(6,5)`. Stored values therefore re-derive the same decision exactly.
**Consequences.** `backend/scripts/verify_decisions.py` can prove that every stored decision reproduces (143,464 of 143,464 did). Changing anything means a new version file or model version.

## ADR-021 Model training runs where numpy can load
**Context.** On the primary dev PC, Windows Application Control blocks numpy's compiled core ("DLL load failed … Application Control policy"), so scikit-learn cannot run there. Same class of block as ADR-016/019.
**Decision.** Training needs numpy only offline. `make train` runs natively on Linux/macOS/CI; `./scripts/dev.ps1 train` runs the same script in a pinned Linux image (`infra/ml/Dockerfile`: uv 0.11.29 on python:3.12.10-slim-bookworm). numpy and scikit-learn are a separate `ml` dependency group. It is a default group so mypy sees numpy's types, but the API never imports it. The scikit-learn parity and reproducibility test skips where numpy cannot load and runs in CI.
**Consequences.** No production dependency on numerical libraries. Training is reproducible from any machine with Docker.
**Update (2026-12-09, M12).** The block is gone on the primary PC: numpy 2.5.5, scikit-learn 1.9.1, scipy 1.18.1, LightGBM 4.7.0 and confluent-kafka 2.16.1 (ADR-022) all import natively under `uv run`, so the ML tests and `reconcile` run on the host. The decision stands for its other reason: the `infra/ml` image is the pinned, reproducible training environment, and the numbers in MODEL_CARD.md come from it. The serving rule is unchanged: no numpy in the API (ADR-020, ADR-048).

## ADR-022 Benchmark the API in a Linux container
**Context.** Plan acceptance for M2 is 200 RPS with p99 < 100 ms. One uvicorn process tops out near 100 RPS (about 10 ms of Python per request), so several workers are needed. On Windows, uvicorn workers sometimes fail `listen()` on the shared socket (`OSError [WinError 10022]`), and orphaned workers keep accepting connections after their parent dies. In one run that made 25 requests hang.
**Decision.** Benchmarks run the API from `infra/api/Dockerfile` (uvicorn, 4 workers) in compose profile `bench`, with k6 on the same Docker network (`make bench-up`, `make load`). Production is Linux (M10), so this is also the representative setup. The image is a dev/bench image; M10 hardens it.
**Consequences.** Benchmark numbers exclude Docker Desktop port forwarding. The containerised API also runs Linux-only wheels (confluent-kafka is now blocked on the dev PC too), which M3 workers can reuse.

## ADR-023 Redis velocity windows with a Postgres fallback (plan A8)
**Context.** The plan keeps velocity features in Redis with Postgres as the fallback. The user confirmed this in M2 over a Postgres-only alternative.
**Decision.**
- One sorted set per (client, customer): member = transaction id, score = exact integer epoch microseconds. Window bounds are computed in Python; the Lua script does no arithmetic, because its 14-digit number formatting would round timestamps. Windows are half-open, `now - w < t <= now`, exactly like `velocity_from_history`, and `now` is the transaction's database timestamp.
- A window is trusted only if it contains a `!ready` marker. A miss computes velocity from the Postgres history (which the other features read anyway) and rebuilds the window with ZADD, a union. Each commit ZADDs the payment after commit. Because both are unions, a rebuild racing a commit never loses the payment.
- If a post-commit write fails, the window is deleted so the next read rebuilds it. If Redis is unreachable, reads fall back to Postgres. The Redis client has a 50 ms timeout and **no retries**: redis-py 8 defaults to 10 retries with backoff, which would turn an outage into slow requests.
**Consequences.** With Redis down, features are identical and tested (`test_redis_down_gives_the_same_features_as_redis_up`), just slower. Known gap: if a write fails *and* the following delete also fails while reads still succeed, a window under-counts until its TTL (65 min). M3's outbox-driven feature-updater makes the writes at-least-once.

## ADR-024 In-process cache for API-key lookups
**Context.** Authenticating every request cost a separate database transaction (4 round trips), the largest single item in the hot path.
**Decision.** Successful lookups are cached per process for `LG_API_KEY_CACHE_TTL_S` (default 10 s). The cache is keyed by the key's SHA-256 (never the raw key) and LRU-bounded at 10,000 entries. Misses are never cached, so random invalid keys cannot fill it. Set the TTL to 0 to disable.
**Consequences.** Revoking a key takes up to 10 s to apply in each API process (documented in SECURITY.md). Together with `now()` returned by the idempotency claim, this removed about 5 round trips per request; p99 at 200 RPS went from 49–156 ms to 42–59 ms.

## ADR-025 Rate limiting: fixed one-second window per client, fail-open
Moved from the M1 backlog. `INCR lg:rl:{client}:{epoch_second}` + `EXPIRE 2` in one pipeline. Above `LG_RATE_LIMIT_PER_SECOND` (default 1000; 0 disables) the API returns `429` problem+json with `Retry-After: 1`. Redis errors allow the request (plan A8: fail-open), with a warning log; M6 adds the alert. A fixed window allows up to 2× the limit across a second boundary, which is acceptable for abuse protection; it is not billing-grade metering.

## Scaling Postgres and the platform: decided in M6 (proposed 2026-11-16, decided 2026-12-04)
Each proposal was decided with a load test that first looked for the limit (BENCHMARK.md, 2026-12-04). The API and workers already scale horizontally because they hold no state; the open question was what breaks first when they do. Host for every number: one i7-14700 dev box (Docker VM: 28 CPUs, 7.6 GiB), so absolute ceilings are this machine's, not production's.

### ADR-026 Connection pooling with PgBouncer: **Accepted**
**Measured problem.** Each API worker's pool may open `db_pool_size + db_max_overflow` = 20 connections; Postgres allows 100. Under load, pools grow to cover in-flight requests, and the limit turns slowness into errors: 3 API replicas (12 workers) at 450 RPS **failed 3.2 % of requests** with Postgres at 97/100 connections; at 600 RPS, **39 %**. One saturated replica alone (350–400 RPS) reached the same wall.
**Decision.** PgBouncer in **transaction** mode (`pgbouncer` service, compose profiles `bench`/`workers`; `APP_DB_HOST=pgbouncer` routes every app container through it). asyncpg's prepared statements work because PgBouncer ≥ 1.21 tracks protocol-level statements (`MAX_PREPARED_STATEMENTS=500`). Migrations and admin scripts connect directly. Pool size 40 by default (`PGBOUNCER_POOL_SIZE`), leaving headroom under `max_connections` for the owner role, the janitor and humans. Production on Supabase uses its built-in transaction pooler (Supavisor, port 6543) with the same rules.
**Measured result.** Same 3 replicas: **0 errors at 450 and 600 RPS**, Postgres connections capped at 41 regardless of replica count.
**Costs, measured.** One more hop: at 200 RPS on one replica, p50 16.5 → 20.4 ms and p99 72 → 122 ms. Beyond the host's CPU capacity (~450 RPS here) PgBouncer turns errors into queueing (p50 470 ms at 450 RPS): a transaction holds its server connection while its event loop serves other requests, so the shared pool becomes the queue. That is the right failure mode (bounded by `QUERY_WAIT_TIMEOUT=5` s, no wrong answers), but the latency SLO is then breached and capacity must be added (ADR-029).
**When to switch it on:** as soon as `replicas × workers × (pool + overflow)` can exceed `max_connections − reserve`. One API host (M10) is below that; more replicas or Supabase's connection limits are not.

### ADR-027 Time partitioning: **Deferred**, replaced for now by retention of the event bookkeeping
**Measured.** The local database grew to **1.06 M transactions, 11.3× the 93,504 rows of the M2 benchmark** (the "10× data volume" test). Hot-path latency at 200 RPS stayed in the M2 range (p99 49.9 and 50.6 ms in 2 of 3 runs; one run 88 ms on this shared host), and the `history` stage (30-day customer window, index range scan) stayed at about 1–2 ms p50. Partitioning would not make these queries faster: they are already narrow index lookups, and B-tree depth grows logarithmically.
**What actually grew without bound** was bookkeeping nobody needs forever: 590 MB of already-published `outbox_events` and the `consumer_inbox` dedup rows.
**Decision.** No partitioning now. Migration 0007 adds retention indexes and a narrow DELETE grant on exactly those two tables; the `janitor` purges, in batches of short transactions, published outbox rows older than 7 days (`LG_OUTBOX_RETENTION_DAYS`) and inbox rows older than 14 days (`LG_INBOX_RETENTION_DAYS`, longer than the 7-day topic retention so a replayed event is still recognised; handlers are idempotent regardless). Unpublished outbox rows are never deleted. Financial and audit tables stay append-only.
**Partition when** a retention or archival policy for `transactions`/`risk_decisions`/`audit_events` needs cheap `DETACH/DROP PARTITION`, or autovacuum on those tables stops keeping up. Design notes for that day: primary keys must include `created_at`, and `risk_decisions.transaction_id` / `investigation_cases.transaction_id` FKs need a review.

### ADR-028 Read replicas: **Deferred** (no measured need)
**Measured.** Mixed k6 profile (160 writes/s, 30 merchant reads/s, 10 analyst queue pages/s, 0 errors): merchant reads p99 15.4 ms, analyst queue p99 12.7 ms, writes p99 43.4 ms. At 450 RPS Postgres used about 1.5 cores of 28 while the Python API used about 10: reads are cheap and the primary is nowhere near its limit; the API saturates first.
**Decision.** No replica and no second engine yet ("no speculative layers"). **Trigger:** primary CPU above ~60 % sustained, or analyst/dashboard reads (M9) measurably raising write p99. Then: a read engine via `LG_DATABASE_READ_URL` for analyst `GET`s only; the hot path and anything that must see its own writes stay on the primary; replication lag documented per endpoint. Supabase offers managed read replicas, so no self-managed replication is planned.

### ADR-029 Autoscaling signals and Kafka partitions: **Accepted**
**Signals** (Prometheus recording rules + alerts in `infra/prometheus/rules/ledgerguard.yml`): the API scales on hot-path p99 (`ledgerguard:hot_path_latency_ms:p99_5m`, alert at 150 ms for 5 min) and CPU; consumers on lag (`ledgerguard:consumer_lag:sum`, alert at 5,000 for 2 min); the publisher on outbox age (alert at 60 s). Stage-level p99 (`ledgerguard:decision_stage_ms:p99_5m`) shows *where* time goes before scaling blindly.
**Scale-out drill (measured).** One API replica at 350 RPS: p99 5.2 s, only 284 RPS served, 2.2 % errors. Two replicas, same load: p99 215 ms, 349 RPS, 0 errors. Consumers: 754 events/s with 1 replica, 1,419 with 3 (M3).
**Partitions.** `txn.events` keeps 6 partitions = the maximum useful consumer replicas per group; ~1.4 k events/s with 3 replicas is ~3× the API's single-host ceiling, so 6 leaves headroom. Re-partitioning moves keys (per-transaction ordering holds only within a partition generation), so raise it before it is needed, during a quiet period.
**Not built here:** the autoscaler itself (ECS target tracking on these metrics, documented for M10).

### ADR-030 Single region, single primary: **Accepted**; sharding out of scope
**Measured limits on this host:** the Python API saturates first (one replica ≈ 300–350 RPS, about 11 ms of CPU per request, rising under contention); with 3 replicas the host's CPU ran out near 450 RPS while Postgres used ~1.5 cores and stayed healthy. We could not saturate the primary on one machine, so there is no measured primary ceiling to quote.
**Sharding trigger:** sustained write load that keeps the primary's CPU or WAL throughput above ~70 % after pooling, retention and vertical scaling. **Shard key:** `client_id` (tenant): every query is tenant-scoped, idempotency keys and velocity windows are per client, and no transaction spans tenants. Multi-region is out of scope.

## ADR-031 Velocity windows: API fast-path write + feature-updater as the reliable writer
**Context.** M2 records each payment in its Redis window right after commit (best effort). The plan's M3 moves feature updates to a consumer of `txn.events`. If the consumer were the *only* writer, windows would lag behind by the consumer lag, and a burst inside that lag would be under-counted.
**Decision.** Keep both. The API records immediately after commit (fresh windows). The `feature-updater` consumes `transaction.evaluated` and records again (at-least-once, survives API crashes and Redis blips). `ZADD` of the same member is idempotent, so the double write cannot double-count.
**Consequences.** Closes the ADR-023 gap ("write failed and invalidate failed → under-count until TTL"): the event repairs the window. Costs one extra Redis write per payment in the background.

## ADR-032 Event pipeline design (outbox, publisher, consumers, retry, DLQ)
- **Outbox** row in the payment's transaction. **Publisher:** `SELECT … FOR UPDATE SKIP LOCKED LIMIT 100` → produce (idempotent producer, `acks=all`) → wait for acks → mark `published_at` → commit. A crash between ack and commit re-sends (duplicates by design). Any number of publishers can run in parallel.
- **Topic** `txn.events`: 6 partitions, key = transaction id (plan s.4). `txn.events.retry` (6) and `txn.events.dlq` (1).
- **Consumers:** manual offset commits only after processing. Each consumer runs **two groups**, `<name>` (main topic) and `<name>.retry` (retry topic), so waiting out one retry's backoff never blocks fresh events. Retry messages carry `target_consumer`, `attempt`, `retry_at` and `error` headers, so several consumers can share one retry topic.
- **Failure routing:** poison (bad headers, unknown schema/version, invalid body) → DLQ immediately. Other errors → retry with full-jitter exponential backoff (1 s base, 60 s cap), at most 5 attempts → DLQ. **Replay** (`apps.worker replay-dlq`) reads the DLQ with a throwaway group and re-sends to the retry topic for the original consumer.
- **Batch inbox (throughput):** the main loop polls up to 200 messages and processes them in **one database transaction**: one multi-row `INSERT … ON CONFLICT DO NOTHING RETURNING` identifies new events, the handler runs for those, one commit, then one offset commit. On any error the batch rolls back and is re-handled one message at a time, isolating the bad one. Handlers must be idempotent. Measured: 754 events/s per replica, against about 80–160 per replica with per-message transactions and commits (BENCHMARK.md).
- **Failover:** `session.timeout.ms=10000` (default 45 s). A killed consumer's partitions move within about 10 s instead of stalling for about 30 s, as observed in the first chaos run.
- **Schemas:** `transaction.evaluated` v1 (Pydantic, `extra=forbid`). Versions are immutable; additive change ships as v2 next to v1.

## ADR-033 Run the complete test suite in Linux from the Windows dev PC
`make test-linux` / `./scripts/dev.ps1 test-linux` run pytest inside the pinned `infra/ml` image with the Docker socket mounted (`TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal`, Ryuk disabled). This was the only way to run the Kafka and scikit-learn tests on the primary PC (ADR-021/022); since 2026-12-09 they also run natively there (ADR-021 update). CI runs them natively on Linux.

## ADR-034 All backend code under `backend/`
**Context.** Python code, migrations, risk assets and tests sat at the repo root next to infra, docs and (from M9) the frontend, so it was hard to see what the backend is and where it starts.
**Decision.** Everything Python moves into `backend/`, one uv project (`backend/pyproject.toml`, `backend/uv.lock`). The repo root keeps what spans the whole system: `docker-compose.yml`, `infra/`, `load/`, `docs/`, CI, task runners, `.env`. Task runners and CI run uv with `--directory backend`. Settings read the root `.env` (`env_file=("../.env", ".env")`). Docker images use the repo root as build context and copy from `backend/`, so the image layout (`/app`) is unchanged. `frontend/` arrives in M9 as a sibling.
**Consequences.** Paths only; no code logic changed. Verified after the move: Windows suite 130 passed, Linux suite 130 passed, API ready against the local stack, both images build. Map of the code: `docs/CODEBASE_MAP.md`.

## ADR-035 LLM provider and the $2 project budget
**Context.** M4 needs an LLM. AgentRouter (named in the stack) rejects every request from a backend with `unauthorized_client_error` *before* checking the key (same answer for no key, a fake key and a real one): it admits only AI coding tools. Making our backend impersonate such a tool would circumvent their access control, so it is not an option. The user set a hard budget of **$2 for the whole project**.
**Decision.**
- Provider: **OpenAI `gpt-5.4-nano`** through the OpenAI-compatible `/chat/completions` endpoint with plain `httpx` (no SDK dependency; any compatible provider is a base-URL change). Chosen over `gpt-4o-mini` after a side-by-side call: 4o-mini was half the price but misread "4 payments in 5 minutes" as low velocity.
- `LG_LLM_PROVIDER=mock` is the default: tests, CI and local runs cost $0. The real provider is opt-in.
- **Budget ledger in Postgres (`llm_usage`).** Before each call the worker takes a transaction-scoped advisory lock, checks all-time spend + worst-case cost against `LG_LLM_BUDGET_USD` (2.00) and today's spend against `LG_LLM_DAILY_BUDGET_USD` (0.25), and inserts a reservation. After the call the row is settled at the real cost. Timeouts keep the reservation (the provider may still bill); billed errors (HTTP 200 with truncated or empty content) are recorded at their real token cost.
- Prices are configuration (`LG_LLM_PRICE_*_PER_MTOK`), defaults from OpenAI's published rates.
**Consequences.** The cap holds with any number of workers, and a runaway (e.g. a new consumer replaying a historical backlog) burns at most $0.25 a day. Spend is reported per phase in `docs/LLM_COSTS.md`.

## ADR-036 Investigation design: evidence contract, two steps, no authority
- **Two steps, no LLM inside a database transaction.** `CaseOpener` consumes `transaction.evaluated` through the inbox and, for review/decline only, gathers evidence and creates one case per transaction (`UNIQUE(transaction_id)`). `CaseSummarizer` leases open cases (`FOR UPDATE SKIP LOCKED`, 120 s lease; abandoned leases are reclaimed), calls the LLM outside any transaction, validates, and stores the result.
- **Evidence-ID contract (plan A11).** Every evidence item has a stable ID: `<risk_decision_id>:<RULE>` (the same refs as `risk_decisions.evidence_refs`), `<id>:SCORES`, `<id>:FEATURES`, `txn:<uuid>`, `merchant:<id>:<stats-hash>`. Output must validate against a strict JSON schema (OpenAI strict mode + Pydantic limits) and cite only IDs in the pack; otherwise it is rejected and nothing unvalidated is stored.
- **At most 2 attempts**, then `needs_review` with the reason (invalid output, timeout, provider error, budget exhausted). The payment and its decision are never touched: the app role has no UPDATE on `transactions` or `risk_decisions`.
- **Prompt injection.** Evidence is delimited data, the model is told it is untrusted, it has no tools, identifiers in evidence are restricted to `[A-Za-z0-9_-]` by the API, and only validated, citation-checked output is kept.
- **Token efficiency.** Compact JSON, rounded features, a short system prompt with brevity rules (2-sentence summary, ≤ 3 factors), low reasoning effort, 500-token output cap. Prompt versions are recorded per case (`inv-v3` adds one sentence on score semantics after `inv-v2` misread a low model score as the reason for a review).

## ADR-037 Webhooks: derived secrets, SSRF guard, fixed retry schedule
- **Signing:** `LedgerGuard-Signature: t=<unix>,v1=HMAC-SHA256(secret, "<t>.<raw body>")`; receivers verify in constant time and reject timestamps older than 5 minutes (replay). Each request also carries `LedgerGuard-Event-Id` (dedup key), `-Event-Type` and `-Attempt`.
- **Secrets are derived, not stored:** `secret = HMAC(LG_WEBHOOK_MASTER_KEY, endpoint_id)`, shown once at registration. The database holds no signing secret (the plan's `secret_hash` cannot sign; this keeps the "nothing secret at rest" intent). Rotation = register a new endpoint; master-key rotation re-keys all endpoints (planned with KMS in M10).
- **SSRF:** https only; no credentials in URLs; every resolved address must be public (no loopback/private/link-local/metadata/reserved), checked at registration **and before every send**; redirects are never followed. Residual risk (DNS rebinding between check and connect) is closed by an egress proxy in M10. `LG_WEBHOOK_ALLOW_INSECURE` exists only for the local receiver stub.
- **Delivery:** one `webhook_deliveries` row per attempt (UNIQUE endpoint, event, attempt) = the delivery log; fixed schedule 10 s, 1 min, 5 min, 30 min, then `dead` after attempt 5 (deterministic, so it is asserted in tests); leases with SKIP LOCKED let several senders run.

## ADR-038 Analyst access: Supabase JWT, tenant scoping, state machine, overrides as rows
- **Auth:** `Authorization: Bearer <Supabase access token>`, verified against Supabase's JWKS (ES256/RS256) or, locally, an HS256 dev secret (`scripts/mint_dev_jwt.py`). Required claims: exp, sub, iss, aud. Role (`analyst`/`admin`) and `tenant_id` are read only from `app_metadata` (admin-controlled); `user_metadata` is ignored. Analysts must have a tenant; admins may be cross-tenant. Merchant API keys are never analyst credentials.
- **Tenant isolation:** every case query joins `api_clients.tenant_id`; another tenant's case is a 404, never a 403.
- **State machine in the domain** (`domain/cases.py`): assign/note anywhere open, escalate once, approve/decline close the case, closed allows only notes; invalid transitions are 409.
- **Overrides never mutate:** approve/decline append a `risk_decisions` row (`policy_version` + `+analyst_override`, reason `ANALYST_OVERRIDE`) and emit `transaction.decision_overridden` through the outbox, so merchants hear about it via webhooks. Every action writes `case_actions` (append-only) and `audit_events` in the same transaction.
- **Admin API, least privilege kept:** column-level grants only: INSERT `api_clients` + UPDATE `api_clients.status`, UPDATE `model_registry.active`. Key hashes, artifacts and decisions stay immutable for the app role.
- **HTTP edge:** request bodies over 64 KiB are rejected with 413 before parsing; CORS allowlist (`LG_CORS_ORIGINS`) for the M9 dashboard.
- **Packaging guard:** M5 found `httpx` used at runtime but declared only as a dev dependency (tests passed; the production image failed). CI now imports every entrypoint inside the production image.

## ADR-039 Observability and resilience changes from M6 measurements
- **Stage metrics and spans** on the hot path (`decision.idempotency|history|velocity|evaluate|persist|commit|velocity_record`): one span and one `decision_stage_duration` histogram sample per stage; `decisions_total{decision,policy_version}`, `redis_fallback_total{feature}`, `dlq_messages_total`, `webhook_delivery_attempts_total{outcome}`, `llm_calls_total{outcome}`, `llm_cost_usd_total`, `llm_tokens_total{direction}`. Histogram buckets are explicit (the SDK defaults started at 5 ms and could not resolve sub-millisecond stages).
- **Trace backend: Jaeger v2** (in-memory, `:16686`), fed by the collector (replaces the debug exporter). Chosen over Tempo: one container, no config file, and a Grafana datasource; storage is ephemeral by design locally.
- **Trace sampling 10 % by default** (`LG_OTEL_TRACES_SAMPLE_RATIO`, parent-based). Exporting every span added ~15–25 ms to hot-path p99 at 200 RPS (p99 70–76 ms vs 50 ms sampled). Metrics still cover every request.
- **Dashboards and alerts are provisioned from the repo** (`infra/grafana/dashboards`, `infra/prometheus/rules`): latency p50/p93/p97/p99, stage p99, decisions, Redis fallbacks, outbox, lag, DLQ, webhooks, LLM spend; alerts for rate-limiter fail-open (ADR-025), Postgres velocity fallback, p99, lag, outbox age, DLQ, dead webhooks, LLM spend.
- **Redis circuit breaker (chaos finding).** With Redis stopped, every request paid a failing DNS lookup (~200 ms each; one took 3.8 s) that no socket timeout bounds: chaos p99 2.06 s. The API's two Redis users now share a breaker: after a failure, skip Redis for 2 s (`LG_REDIS_BREAKER_COOLDOWN_S`), then let exactly one probe through while everyone else keeps failing fast. Result: p99 during the outage ≈ 60 ms (baseline ≈ 50); 84–130 ms in the final run on a 890 k-row DB. A later run showed a slow probe could still hold one request for seconds, so the breaker also bounds the whole call (`asyncio.timeout`, 2 × `LG_REDIS_TIMEOUT_S`), not only each socket operation.
- **Consumers pause on dependency outages (chaos finding).** A 20 s Redis outage used up the 5 retry attempts of healthy events and dead-lettered them. Adapters now raise `DependencyUnavailableError` for "the dependency is down" (as opposed to "this message is bad"); consumers then hold the batch, offsets uncommitted, and retry it with backoff (1 → 10 s) without spending attempts. Retry/DLQ stays for message-specific failures.
- **Database trouble is a 503, not a 500** (F4d, F12): stalled queries (`command_timeout`), an exhausted pool (`pool_timeout`) and dropped connections return `503 urn:ledgerguard:problem:database-unavailable` with `Retry-After: 1`; nothing is half-written, and the client's retry with the same Idempotency-Key succeeds once.
- **`LG_JWT_SECRET` hardening:** blank means unset (compose passes unset variables as ""), and secrets shorter than 32 characters are refused at startup.

## ADR-040 Is pgvector justified? Decision rule fixed before measuring (M7)
**Status:** Decided 2026-12-04 (M7): **pgvector is not justified.** The rule below was written before the first run and was not changed afterwards.

**Setup.** A synthetic policy corpus (operations handbook, reason-code glossary, 300 generated case notes) lives in a `documents` table with a stored, weighted `tsvector` (title A, body B) and a GIN index. A 60-question golden set (`backend/evals/golden_v1.yaml`) was written **before the first evaluation run** and is not edited afterwards except to fix a wrong label, which would be logged here. Metric: **recall@6** = |relevant ∩ top 6| / min(|relevant|, 6), averaged over questions (plus hit@6 and MRR). Each question also gets an automatic **lexical overlap** score: the share of its stemmed terms that appear in its best relevant document.

**Rule.** pgvector (M8) is **justified** if the best `tsvector` variant has recall@6 **< 0.85** *and* at least half of its misses (questions with recall@6 < 1) are vocabulary mismatches (overlap < 0.5), the failure mode embeddings address. Otherwise it is **not justified**: misses caused by ranking among lexical matches are a reranker's job, and M8 proceeds with `tsvector` + rerank only.

**Measurements** (`scripts/eval_retrieval.py`, corpus 1.0 = 350 documents, golden set SHA-256 `479d126e…`; details and latency in BENCHMARK.md):

| Variant | recall@6 | hit@6 | MRR | Misses | Vocabulary-mismatch misses |
|---|---|---|---|---|---|
| `and` (`websearch_to_tsquery`) | 0.142 | 0.150 | 0.150 | 52 | 7 |
| **`or`** (same lexemes, joined with `\|`) | **0.800** | **0.933** | **0.812** | **22** | **5** |

**Decision.** The best variant (`or`) has recall@6 0.800, below 0.85, but only **5 of its 22 misses** are vocabulary mismatches; the rule needs at least 11. So **pgvector is not justified**, and the `vector` extension stays off (ADR-006 holds). What the misses show instead: in **20 of the 22**, documents of the wrong kind take top-6 places. Questions about past cases get handbook sections that describe the same pattern, and policy questions get case notes on the right topic. That is a **ranking and intent** problem: a reranker, or a filter on document kind, addresses it; embeddings do not.

**What M8 does with this.** Start from `or` + rerank, and route or filter by kind ("past cases" → case notes). Compare chunkers on the same golden set. Embeddings may be measured in M8 as an experiment, scoring in memory over the 350 documents, with no index. Adopting pgvector would need a new ADR with measurements that beat the reranked baseline.

**Limits of this evidence (why the decision can change):**
- One author wrote both the corpus and the questions.
- The case notes come from templates, so their vocabulary repeats, which favours lexical search.
- Labels are strict. Q24 retrieved six refund-abuse case notes, which are on topic but not labelled, and still counts as a miss.
- 350 documents, English only.

Revisit when any of these happens:
- Real or LLM-paraphrased notes replace the templates.
- The corpus passes ~10 k documents.
- A second, independently written golden set disagrees.

## ADR-041 M8 retrieval pipeline: settings and selection rule fixed before measuring
**Status:** Accepted 2026-12-04. The rules below were fixed before the first run; the outcome at the end comes from `evals/results/m8-matrix.json` and `m8-faithfulness.json`.

**Candidates.** The four chunkers are none (whole document, the M7 unit), fixed, recursive and semantic. The four retrievers are:
- **lexical:** Postgres `tsvector`, the M7 `or` variant, run over chunks.
- **dense:** local `BAAI/bge-small-en-v1.5` (fastembed, 384-d), cosine similarity scored in memory, no pgvector (ADR-040).
- **hybrid:** reciprocal rank fusion of lexical and dense, k = 60.
- **hybrid + rerank:** cross-encoder `Xenova/ms-marco-MiniLM-L-6-v2` over the top 20 fused chunks.

Every chunk carries a header with its document kind and title. Chunk scores are rolled up to documents (best chunk wins), and documents are scored against the same golden set v1 as M7.

**Fixed settings (not tuned on the golden set):**
- fixed: 60 words, 15 overlap
- recursive: at most 80 words, split at paragraph, then sentence, then word
- semantic: split between sentences whose embedding similarity is below that document's 25th percentile, at most 80 words

**Selection.** The golden set is split by ID: odd = dev (30 questions), even = held-out test (30). The shipped configuration is the best on **dev** by recall@6, with MRR breaking ties. The report shows dev, held-out and all 60 for every configuration; the held-out numbers are the ones to quote.

**Gate.** CI (`evals.yml`) fails if the shipped configuration's recall@6 on all 60 questions drops more than **3 points** below the committed baseline.

**Faithfulness.** Real LLM calls on `gpt-5.4-nano`, up to $0.15 approved by the user on 2026-12-04, through the `llm_usage` ledger and its caps. For each question, the LLM answers from the top-6 chunks, citing chunk IDs; a judge call labels each claim as supported or not by the cited chunks. Reported:
- faithfulness = supported / all claims
- unsupported-claim rate
- citations outside the retrieved set (checked deterministically)

**Outcome (2026-12-04).** Full table in BENCHMARK.md (M8).
- **Selected on dev: recursive chunks + hybrid + rerank.** recall@6 held-out **0.817** (M7 `or` baseline on the same 30 questions: 0.772, so **+4.5 points**); all 60: 0.853 vs 0.800 (+5.3); MRR 0.936 vs 0.812. Misses fell from 22 to 17; "other kind in the top 6" misses from 20 to 15.
- **The reranker is the lever.** Rerank adds 3–8 points on all 60 over hybrid: none +7.5, fixed +8.3, recursive +6.4, semantic +3.3. Dense alone is no better than lexical (0.753 vs 0.767 with recursive chunks), and hybrid without rerank adds about 2 points.
- **The chunker barely matters on this corpus.** Documents are short (65 words on average, header included), so recursive produces 368 chunks for 350 documents. With rerank, none, fixed and recursive tie on all 60 (0.853) and semantic is at 0.844. Recursive won on dev MRR.
- **Cost of the win: latency.** The cross-encoder over 20 candidates takes p50 742 / p99 922 ms on this CPU, against 7 / 48 ms for lexical. Fine for analyst questions; it is never on the payment path.
- **Faithfulness** (held-out 30, gpt-5.4-nano answering and judging, $0.0385): none/lexical 0.987 (1 unsupported claim of 76); recursive/hybrid_rerank 0.941 (5 of 84). No citation outside the retrieved set in either. The gap is 6 claims in total, too few to call a difference. Answers from shorter chunks made more claims, and a claim judged only against an 80-word excerpt has less text to be supported by. Recorded, not tuned: the golden set and prompts stay frozen.
- **Deviation from the plan as written:** faithfulness ran on the 30 held-out questions, not all 60, to stay well inside the approved $0.15. The gate baseline is `evals/baseline.json` (recall@6 0.8528 on all 60, with the corpus and golden-set SHA-256 and both model names).

## ADR-042 Local fastembed models instead of AgentRouter embeddings (M8)
**Status:** Accepted 2026-12-04 (user decision: "Local fastembed").

The plan named AgentRouter for embeddings with fastembed as the CI fallback. We use fastembed everywhere: `BAAI/bge-small-en-v1.5` (384-d) for embeddings and `Xenova/ms-marco-MiniLM-L-6-v2` as the cross-encoder, both ONNX on CPU.
- **Why:** $0 per embedding; identical vectors on every machine and in CI, so the recall gate is reproducible; no API key in CI; 350 documents need no hosted service. The $2 LLM budget stays for generation.
- **Where it runs:** the `rag` dependency group (`fastembed>=0.7`). The API image is built with `--no-default-groups` and never imports it. The hot path does not retrieve.
- **Models** download once into `LG_RAG_MODEL_CACHE_DIR` (cached by `actions/cache` in `evals.yml`). Changing a model changes the stored `embedding_model`, forces a re-ingest, and needs a new baseline.

## ADR-043 Policy excerpts in investigations: lexical retrieval at case-open time (M8)
**Status:** Accepted 2026-12-04.

The investigator cites handbook chunks as evidence items `kb:<chunk_id>` (prompt `inv-v4`). `CaseOpener` retrieves the top 2 **handbook** chunks for the rules that fired (`"<reason codes> <decision>"`) when it opens a case.
- **Lexical only.** That retrieval runs inside the consumer's inbox transaction, in the app image, which has no fastembed. One indexed `tsvector` query keeps it fast and deterministic. Rule codes appear verbatim in the handbook, so lexical retrieval finds the right section. The hybrid + rerank pipeline is for free-text analyst questions (M9).
- **Degrades gracefully:** if the corpus is not ingested, the case simply has no policy items.
- **Bounded:** each excerpt is truncated to 400 characters, so the prompt grows by about 200 tokens.
- The excerpts come from the corpus, which is repository-controlled and read-only for the app role. The output contract is unchanged: every cited ID must exist in the evidence pack.


## ADR-044 M8.1 retrieval optimisation: targets, evaluation rules and design (fixed before any tuning)
**Status:** Accepted 2026-12-04 (user-approved plan; amendments agreed in chat). The outcome is added at the end; the rules below do not change.

**Baseline (frozen).** M8 as released at `40cbbb7`: recursive / hybrid_rerank, `evals/baseline.json`, `evals/results/m8-matrix.json`.

**Question sets.**
- **Golden v1 (all 60) is the tuning set.** Its held-out half has already been seen. The CI recall gate stays on v1.
- **Golden v2** has 60 new questions written by a separate agent that sees only the corpus and the file format: not v1, not the pipeline, not any result. Same group mix as v1 (25 policy, 11 definition, 16 past cases by pattern, 8 one specific case). It is hashed and committed before any pipeline change.
- v2 is evaluated exactly twice: once on the frozen M8 pipeline, once on the final candidate. It is never used for tuning or in CI.
- **Written 2026-12-04:** `evals/golden_v2.yaml`, SHA-256 `dcdc44c7ad96ea5c…`, pinned by a unit test. The author saw only an export of the corpus and a format description, and checked that each specific-case question identifies exactly one note. No question repeats a v1 question.
- **The author flagged possible label ambiguities**, kept as written (editing them after the fact would break the independence):
  - V23: H-26 is arguably partly relevant.
  - V17, V08: the glossary entry defines the term but doesn't say what to do.
  - V02, V03, V20, V22: glossary entries left out on purpose.
  - Handbook sections H-01, H-08, H-26, H-29 and H-30 have no question of their own.
  - Overlap with v1 is by topic only: with 10 scenarios, the 16 past-case questions necessarily reuse v1's scenarios.

**Provisional targets** (on Golden v2, all 60; the frozen M8 pipeline is reported on v2 alongside):

| Metric | Target |
|---|---|
| recall@6 | ≥ 0.85 |
| MRR | ≥ 0.93 |
| hit@6 | ≥ 0.97 |
| Faithfulness | ≥ 0.97 |
| p99 retrieval latency | ≤ 300 ms |

- **Met** means the point estimate reaches the target. Every metric is reported with a 95 % bootstrap interval over questions, and per category.
- **Latency:** one query at a time, warm models, in a Linux container with 4 CPUs, at least 600 samples, p50/p93/p97/p99. M8 is re-measured the same way first. Cold start (model load plus first query) is reported separately.

**Quality guard.** A latency optimisation is accepted only if v1 recall@6 and MRR fall by at most 1 point and no category falls by more than 2 points. Retrieval quality is never traded for latency automatically: if 300 ms is unreachable within the guard, the measured latency is reported.

**Design, in build order:**
1. **Stage profiling:** spans and timers per stage (embed, lexical, dense, fuse, rerank).
2. **Weighted title field** for chunk lexical search, as in M7.
3. **Soft, confidence-aware routing** by document kind. The question is compared with kind descriptions; when confident, the predicted kind gets a boost, never a hard filter. Thresholds are tuned on v1 only, and no golden question is used as training data.
4. **Reranker optimisation:** int8 model, one batch, fixed thread count, input truncation, fewer candidates.
5. **Long-running retrieval service:** an internal-only container with the `rag` dependency group and the read-only app role. The API image stays without models; M9 calls this service. It is never on the payment path.
6. **Small-to-big context:** retrieve chunks, give the answer model their parent documents (capped in size). The judge checks claims against the cited parent.
7. **Faithfulness:** extractive answer prompt, with a judge model different from (and stronger than) the answer model; the system never filters its own claims. **Human review:** about 40 sampled claims labelled by the user, with judge–human agreement reported. This is pending the user's agreement; without it, the report says the judge is unvalidated. (Done 2026-12-09: 0.875 agreement, no false passes; BENCHMARK.md.)

**Budget.** At most $0.30 of additional LLM spend, within the $0.25 daily cap, so paid runs span at least two days. No paid run before the model's price is verified on the provider's page and the cost estimate is announced.

**Outcome (2026-12-04).** The pipeline was frozen at `ad0bcd7` and run on v2 for the second and last time. Every number below comes from a result file in `backend/evals/results/`; the 95 % intervals come from `scripts/bootstrap_intervals.py` (`m81-intervals.json`). Details are in BENCHMARK.md (M8.1).

| Golden v2, all 60 | Frozen M8 | **M8.1** | 95 % interval, M8.1 | Target | Met |
|---|---|---|---|---|---|
| recall@6 | 0.914 | **0.942** | 0.886–0.983 | ≥ 0.85 | yes |
| MRR | 0.901 | **0.930** | 0.869–0.981 | ≥ 0.93 | yes, by 0.0002, well inside the interval |
| hit@6 | 0.967 | 0.967 | 0.917–1.000 | ≥ 0.97 | **no**: 58 of 60, two policy questions |
| p99 retrieval, warm, 4-CPU container | 3,499 ms (M8 as shipped, v1) | **195 ms** over HTTP | 600 requests | ≤ 300 ms | yes |
| Faithfulness, gpt-5.4-mini judge | not run on v2 (budget) | **1.000** (143 of 143 claims) | 1.000–1.000 (at most about 2.1 % unsupported by the rule of three) | ≥ 0.97 | yes, as reported by the judge; not yet checked by a person |

**What each step did** (measured on v1 only; quality on all 60 v1 questions):
- **ONNX threads fixed at 2.** In the 4-CPU container M8 started 28 threads per model, and the CPU quota throttled them (p99 3,499 ms). This one setting gave p99 429 ms with the same results.
- **15 rerank candidates and the int8 reranker.** p99 173 ms; recall 0.853 unchanged; MRR 0.936 → 0.939. The guard rejected int8 at 20 candidates (past-case MRR −3.1) and 10 or 12 candidates (definitions −9.1 and −4.5).
- **Weighted titles.** recall 0.853 → 0.867, MRR 0.939 → 0.942.
- **Soft routing by document kind.** recall 0.867 → 0.881, MRR 0.942 → 0.958, no category worse.
- **Parent documents and the extractive prompt.** On v1 dev with the same mini judge, faithfulness went from 0.901 (81 claims, interval 0.830–0.962) to 0.986 (72 claims, interval 0.956–1.000).

**Limits, stated plainly.**
- hit@6 is unchanged at 58 of 60.
- MRR meets its target by less than its own interval width; it should be read as "about 0.93".
- A judge that passes every claim needs a human check. The 40-claim review sheet is in `backend/evals/human_review/`. It holds all 9 claims the judge rejected during tuning and 31 random accepted ones, with the verdicts hidden. Until it is labelled, faithfulness counts as "judge-reported". **Labelled 2026-12-09:** agreement 35 of 40 (0.875), no claim accepted by the judge was rejected by the human, all 16 sampled final-run claims agree, and the 5 disagreements are v1-dev claims the judge rejected and the human accepted (BENCHMARK.md). The 1.000 faithfulness is therefore not inflated by a lenient judge on this sample.
- The frozen M8 pipeline's faithfulness was not re-run on v2 with the mini judge, to stay within the $0.30 budget. The v1 dev comparison above stands in for it.
- **LLM spend in M8.1: $0.139410** of the $0.30 allowed (cumulative $0.183083 of $2.00). All of it fell on 2026-12-04 and stayed under the $0.25 daily cap ($0.177918 that day), so no second day was needed.

## ADR-045 M9 analyst dashboard: Next.js server-side BFF, hosted Supabase Auth for login only
**Status:** Accepted 2026-12-07. The design was agreed in chat. The user chose the hosted project over a local Supabase CLI stack.

**Context.** The analyst API, its JWT verification (JWKS, ES256/RS256) and tenant scoping already exist (M5, ADR-038). M9 adds the UI. The plan puts Vercel in M9; the user deferred it ("not deploying on Vercel for now"). Earlier the user kept Supabase local-only. For this milestone they approved the hosted project `LedgerGuard`, **for login only**.

**Decision.**
- **App and port.** Next.js 16 (App Router) in `backend/apps/web`, on 127.0.0.1:**3001** because Grafana owns 3000.
- **Auth.** Supabase Auth with `@supabase/ssr`, keeping the session in httpOnly cookies. `proxy.ts` refreshes the session and redirects anyone signed out to the login page. That check is only a convenience. Every page and server action verifies the session itself with `getClaims()`, which checks the signature against the project's JWKS.
- **Backend for frontend.** The browser never calls the API. The Next.js server forwards the user's access token as a Bearer token (`lib/api.ts`), and the API verifies it again against the same JWKS (`LG_SUPABASE_JWKS_URL`, issuer `https://<ref>.supabase.co/auth/v1`). This means no CORS, and no API URL or token-handling code in the browser bundle.
- **Where things live.**
  - **App data:** stays in the local Postgres. Supabase holds only the user accounts.
  - **Roles and tenants:** go in `app_metadata`, set only by `scripts/seed_dashboard_users.py` through the Auth admin API.
  - **The Supabase secret key:** lives in `.env.supabase-admin` (git-ignored), read only by that script. It is deliberately not in `.env`, because Compose passes `.env` into every container and no running service needs this key.
- **Browser-visible values.** Only the project URL and the publishable key reach the browser.
- **UI standards.** The UI follows the user's Frontend Development Standards (`backend/apps/web/CLAUDE.md`): shadcn/ui, and five design skills applied by a dedicated frontend agent.
- **Testing.**
  - **End-to-end:** a Playwright test of the whole analyst flow, recorded as video, against the real stack and the hosted Auth. It runs locally only, because CI has no Supabase secret.
  - **CI:** lint, type check, production build and `npm audit` of the web app.

**Consequences.**
- Dev tokens minted with `scripts/mint_dev_jwt.py` (HS256) stop working against an API that has `LG_SUPABASE_JWKS_URL` set, because the JWKS check takes precedence. Unset it to go back to dev tokens. The Python tests are unaffected, since they build settings without `.env`.
- Supabase's public sign-up should be **disabled** in the project (Dashboard → Authentication → Sign In / Providers). A self-registered user would get no role, so the API would refuse them anyway, but the account shouldn't exist at all.
- **Environment note.** The investigator consumer was 749,130 events behind, all synthetic M6 load-test traffic. With the user's approval, its Redpanda offsets were moved to the first M9 demo payment (`rpk group seek … --to <ms>`). Nothing was deleted: the old payments and decisions are still in Postgres, they just never get cases.

## ADR-046 Roadmap after plan v2: milestones 9.1 and 11–15, M10 last
**Status:** Accepted 2026-12-07. This is the written proposal that CLAUDE.md requires before work outside *Final Project Plan v2*; the user approved it in chat.

**Context.** Plan v2 ends at M10 (deploy). An external review of the repository ("Gap Assessment & Redesign Roadmap", 2026-12-07) proposed eight weeks of further work: evidence hygiene, fraud signals, model evaluation and governance, outcome feedback, a richer analyst console, reliability and deployment. The review was a static read; it ran nothing. Each of its points was checked against the code and the docs, and the result is [ROADMAP.md](ROADMAP.md). The check also found three defects and that several docs were behind the code.

**Decision.**
- **New milestones, in this order:** M9.1 evidence hygiene and fixes → M11 fraud signals → M12 ML evaluation and governance → M13 outcomes feedback → M14 analyst console v2 → M15 reliability → M10 deploy.
- **M10 keeps its number, scope and EC2 target** (user decision 2026-12-07) and moves to the end, so the public demo shows the finished system.
- **Targets.** Plan v2 has no acceptance criteria for these milestones. Each gets provisional targets fixed before its work starts (TASKS.md), following M8.1 (ADR-044). Each milestone's design is agreed in chat and recorded as an ADR before code.
- **Not built** without a measured reason and a new ADR: Kubernetes; a split of the monolith into services (ADR-001); a graph database (ADR-047); a replacement of the retrieval stack (ADR-040 to ADR-044); an LLM in the decision path; real card data; a map view.
- **Cost.** No new paid service. LLM spend stays inside the $2 cap (ADR-035). EC2 in M10 is the only planned cost.
- **Claims.** All data stays synthetic. No document compares these results with a production fraud system.

**Consequences.**
- The one-milestone-at-a-time rule still holds; M9.1 is next and needs the user's go-ahead like any other.
- The review's proposed new directories (`outcomes/`, an offline ML package, `risk/device_intelligence.py` and others) are not created in advance. Modules appear with the milestone that needs them (CLAUDE.md: no placeholder modules).
- Items the review listed as missing but that already exist (artifact checksums, DLQ replay, reconciliation, failure drills, risk overview, rule and model visibility) are not redone.

## ADR-047 Entity relationships in Postgres; no graph database without a measured limit
**Status:** Accepted 2026-12-07 (direction); schema agreed 2026-12-09 (M11).

**Context.** M11 adds device, IP, email and card-fingerprint identifiers and the links between them ("this device was used by 6 customers"). Analysts will see those links as a graph (DESIGN.md). A graph database is the obvious tool by name, but it would add a second store that must be kept consistent with Postgres, backed up, secured per tenant and run in CI.
**Decision.** Links live in Postgres, scoped by tenant like every other table, with an index on each identifier a feature or link query uses (see the schema section below) and recursive queries to a fixed depth. Link features for the hot path are counts read through an index, or from Redis with a Postgres fallback as in ADR-023. A graph database is considered only if a link query that the product needs cannot meet its latency target after indexing, with the measurement in BENCHMARK.md.
**Schema (M11, agreed 2026-12-09).**
- **Identifiers on the payment row, not entity tables.** `transactions` gains four nullable columns (migration 0012): `device_id`, `ip_address` (INET, canonical form), `email_sha256` (lower-case hex, CHECK; a raw email is refused by the API) and `card_fingerprint`. All synthetic, all opaque. Nullable columns rewrite nothing and add no write to the payment path beyond the row itself; entity and link tables would add writes to every payment, so they are built only if a measured query needs them.
- **Links are queries over an index.** `ix_transactions_client_device_created_at (client_id, device_id, created_at DESC) INCLUDE (customer_token, status) WHERE device_id IS NOT NULL`: tenant first, so the same device in two tenants never links; covering, so device features are an index-only scan. Other identifiers get an index when a feature uses them.
- **Scope of M11.** All four identifiers are accepted and stored; only `device_id` feeds features in the first scenario (shared device). A shared-IP scenario follows only if the first lands cleanly.
- **Risk assets.** New features go into the one shared feature function; a new rules version (`v1.1`) uses them; a model trained with them (`lr-v2`) is adopted only under ADR-005. Released assets stay unchanged, and earlier decisions replay with their own versions.

**Implemented (M11, 2026-12-09).**
- **Features:** `has_device`, `device_customers_30d` (distinct customers on the device in 30 days, the payer included), `customer_devices_30d`, `device_new_for_customer`, `device_failed_24h` (failures on the device in 24 hours, any customer). All 0 without a `device_id`. The hot path reads them with one extra query (`device_history`, tenant first, capped at 500 rows), only when the payment carries a device.
- **Rules 1.1** = 1.0 + `SHARED_DEVICE` (`device_customers_30d >= 4`, soft 0.25) + `DEVICE_FAIL_BURST` (`device_failed_24h >= 5`, soft 0.20). The M11 design (agreed in chat on 2026-12-09) proposed `>= 3`; on the held-out legitimate payments with a device, 3.64% already see 3 customers on it (households) and none see 4 (`scripts/compare_device_policy.py`), so `>= 3` would send every such payment to review. Without a device, 1.1 decides exactly like 1.0 (test).
- **Adoption rule for a feature family:** ADR-005's margin, applied here. The model with the new family must beat the same features without it by PR-AUC ≥ 0.05, on the same rows and split.
- **`lr-v2` adopted:** PR-AUC 0.8658 against 0.6713 for the same features without the device family (MODEL_CARD.md, with the caveats there). Gradient boosting passed plan §7's margin on this data (0.9577, recorded in the artifact as `gradient_boosting_adopted: true`); the serving model is not switched, because serving is JSON logistic regression (ADR-020/021). Open for M12 (ADR-048).
- **Case evidence and links.** A case whose payment has a device gets a `device_link` item, `<risk_decision_id>:DEVICE` (customers, payments and failures on the device, up to 10 other customers), so the investigator can cite it. `GET /v1/investigations/{id}/related` returns the customer → devices → customers graph, two hops, the case's API client only, 30 days up to the payment, capped at 10 devices and 25 customers per device. The evidence and the graph's second hop read the device index (with 20,000 device-less payments and fresh statistics the planner prefers it over the customer index; sequential scans are disabled in that test); the first hop reads the customer index. The payer's own edges are kept even when a device is cut at 25 customers. The device_link counts come from the device's newest 500 earlier payments; the graph's counts are uncapped and include the case payment.
- **Scope closed.** The shared-IP scenario (above: "only if the first lands cleanly") is not built: M11 was closed on 2026-12-09 at the user's request with the device scenario complete and its benchmark pending. The IP, email-hash and card-fingerprint columns are stored and unused until a measured need.
- **Known limits.** `device_new_for_customer` needs an earlier payment *with* a device, so a tenant that starts sending `device_id` does not flag every customer. Two payments on one device committed at the same moment do not see each other (read committed), so a ring can be undercounted by its concurrent payments. The device history is capped at the newest 500 rows. `DEVICE_FAIL_BURST`, like `REPEAT_FAIL_24H`, counts `failed_sim` rows, which only seeded history contains: API payments are stored as `evaluated`, so the rule cannot fire on live traffic until payment outcomes are recorded (M13 feedback).

**Consequences.** One system of record, one tenant-isolation mechanism, one migration history (ADR-004). Deep traversals (beyond two or three hops) will be slow or unavailable; the console's graph is limited to the depth the queries support.

## ADR-048 Challenger models: offline and shadow only until ADR-005 is met
**Status:** Accepted 2026-12-07 (direction); evaluation protocol fixed 2026-12-09 (M12 start).

**Context.** The review proposes a LightGBM challenger. Two earlier decisions constrain it. ADR-005: gradient boosting is adopted only if it improves held-out PR-AUC by at least 0.05; `HistGradientBoostingClassifier` already failed that bar (0.5344 against 0.5358, MODEL_CARD.md). ADR-020 and ADR-021: the serving model is JSON scored in pure Python, with no numpy and no native library in the API image.
**Decision.**
- A challenger is trained and evaluated offline in the ML container, and its report is committed whatever the result.
- A registered challenger may score live payments in shadow: its score is stored next to the decision and is never an input to it. Replay of the decision is unaffected.
- Serving a tree model for real decisions needs its own ADR, covering how it is scored without native code in the API image (for example a JSON tree dump with a pure-Python scorer, parity-tested like the current model) and its effect on hot-path latency.
- The comparison uses the evaluation fixed in M12 (customer-disjoint temporal split), decided before the challenger is trained.
**M12 evaluation protocol (fixed 2026-12-09, before any challenger was trained; user: "go with recommendation").**
- **Data:** `SyntheticConfig(seed=s, devices=True)` for seeds 7–11, rows from `build_rows` (the serving feature function).
- **Splits:** *temporal* (train on the first 21 days, test on the last 9, as before) and *customer-disjoint temporal*: each customer goes to the test side when `sha256("<seed>:<group>")` falls in the lowest 20%. A ring's customers share one group (the ring's device), so a ring never straddles the split. Train = before the cutoff and not in a test group; test = after the cutoff and in a test group. Features stay causal: a test customer's device features may count train customers on the same device, as in production.
- **Models,** each with hyperparameters fixed here and not tuned:
  - logistic regression on the `v2` features (the incumbent recipe) and on the `v1` features;
  - `HistGradientBoostingClassifier(random_state=seed)`;
  - `LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, deterministic=True, force_row_wise=True, n_jobs=1, random_state=seed, verbose=-1)`. `force_row_wise` is what LightGBM's documentation asks for with `deterministic` (otherwise it picks the histogram layout at run time); `verbose` only silences logging.
- **Adoption** of a challenger over logistic regression, on the customer-disjoint split: mean PR-AUC gain over the 5 seeds ≥ 0.05 (ADR-005), and the 2.5th percentile of a 1,000-resample bootstrap of that mean gain > 0. Otherwise "not adopted". Adoption means shadow scoring first; serving a tree for real decisions still needs its own ADR.
- **Reported, not gating:**
  - Brier score and a 10-bin (quantile) reliability table;
  - PR-curve points;
  - cohort PR-AUC by fraud pattern, amount band (< 20.00, < 100.00, < 500.00, ≥ 500.00 in minor units of mixed currencies), new vs returning customer, and with vs without a device.
- **Threshold search** on the active engine (`rules@1.1`, `lr-v2`):
  - Data: an isotonic calibration is fitted on the last 9 days of seeds 8–9; thresholds are searched on seeds 10–11; the result is judged on seed 7's last 9 days (the MODEL_CARD window). `lr-v2` was trained on seed 7's first 21 days only, so every one of these windows is out of sample for the model. Seed 7's last 9 days is not untouched, though: M11 reported `lr-v2` and compared rules 1.0 and 1.1 on it, and M12 uses it for two choices (raw vs calibrated scores, 1.0 vs 1.1).
  - Constraints: at most **2%** of legitimate payments flagged (review or decline), and a legitimate decline rate no higher than thresholds 1.0 give on the same rows.
  - Objective: the fraud amount flagged. Ties (added after the first run, which it did not change): fewer legitimate payments flagged, then more fraud amount declined, then fewer legitimate payments declined. The decline threshold never changes what is flagged, so it is chosen by the last two keys.
  - Outcome: a new `policy/v1.1.yaml` ships only if, on seed 7, it flags more fraud amount than 1.0 within both constraints. Calibrated scores are used only if they beat the raw scores on that same test; they would need a new model version.

**M12 outcome (2026-12-09, `evals/results/m12-model-eval.json`).** Both challengers passed. LightGBM had a mean gain of +0.1317 (CI 0.1092–0.1559) and HistGradientBoosting +0.1267 (CI 0.1028–0.1513). LightGBM is the shadow challenger. The threshold search produced `policy/v1.1.yaml` (review 0.125, decline 0.80), which flags 372 instead of 351 of 478 frauds on the judging window, with 1.803% of legitimate payments flagged and the same declines. Calibrated scores lost and are not used. Details: MODEL_CARD.md.

**M12 shadow scoring and activation (implemented 2026-12-09).**
- `lgbm-v3` is exported from LightGBM's tree dump into JSON and scored in pure Python (`risk/tree_model.py`). It matches `predict_proba` to 4.4e-16, so the API image needs no LightGBM.
- It is registered as the **shadow** model (migration 0013). The `shadow-scorer` consumer writes its score of each decision's stored snapshot to `shadow_scores`, after the decision; nothing on the decision path reads it.
- The registry refuses to activate a tree model (repository guard, 409 on the admin API). Serving a tree still needs its own ADR. *(Superseded by ADR-054, 2026-12-14: the guard and the 409 are removed; a tree may decide once its promotion gate passes.)*
- **Hot activation.** Each API process checks the active version every `model_refresh_s` (default 5 s; one indexed single-row query) and swaps its engine in one assignment. This replaces the earlier rule that a new active model takes effect on restart, which let 4 workers serve different versions until each restarted.
  - A request uses the engine it fetched, so each decision still records one consistent `policy_version`, and replay is unchanged.
  - During the ≤ 5 s window, processes can still differ. Each decision is recorded with the model that made it.
  - A model that fails to load leaves the current one serving.
- **Rollback** reactivates the most recently activated other version (`activated_at`), so it is a toggle between the last two, not a history stack: `POST /v1/admin/models/rollback`, or `scripts/activate_model.py --rollback --operator <name>`. Activations and rollbacks take a transaction-level advisory lock, so concurrent changes run one after the other. They are audited with the replaced version and whether the target stopped being the shadow.

**Consequences.** "LightGBM did not beat the baseline" is an acceptable, publishable outcome. On data this simple the linear model may well stay; M11's link features are the more likely source of a real difference.

## ADR-049 M9.1 fixes: who wins a race, how overrides are verified, what a disabled endpoint gets
**Status:** Accepted 2026-12-07 (M9.1).

**Context.** Three defects found by reading the code (TASKS.md M9.1), each now reproduced by a test that failed before the fix:
1. An analyst may approve, decline or escalate while the investigator holds the case's lease (`summarizing`). The worker's `finish()` then wrote `summarized` or `needs_review` over the analyst's status.
2. An analyst override is a new `risk_decisions` row that copies the engine row's snapshot and versions but records the analyst's decision. `verify-decisions` replayed it through the engine, so it could never match.
3. `lease_due` ignored the endpoint's status, so a merchant who deleted (disabled) an endpoint kept receiving its pending retries.

**Decision.**
- **The analyst's status wins.** `finish()` stores the advisory summary in every case but changes the status only while it is still `summarizing` (`CASE WHEN status = 'summarizing'`). Analysts are not blocked while a summary is being written; the summary is still useful on a closed case. `finish()` returns the stored status, and the worker logs both the stored status and its own outcome.
- **Overrides are verified, not replayed.** `verify_transaction()` (`application/replay.py`) replays engine rows as before and checks each override against the engine row it names in `evidence_refs` (`override:<decision id>:<actor>`): same transaction, same versions, score, model score and snapshot, `policy_version` with the `+analyst_override` suffix, reason codes plus `ANALYST_OVERRIDE`, decision approve or decline. `verify_decisions.py` reports `match`, `override_ok` and `MISMATCH`.
- **A disabled endpoint gets nothing.** `lease_due` only claims deliveries whose endpoint is `active`. Its deliveries stay as they are (pending, or dead); nothing is deleted.
- **One manual redelivery (F11).** `python -m apps.worker webhook-redeliver --delivery-id <id> | --all` inserts attempt n + 1, due now, with the same event and payload, for a `dead` delivery that is the latest attempt of its event and whose endpoint is active. It is idempotent (a second run finds a later attempt) and audited (`operator:<name>`, `webhook_delivery.redeliver`). If that attempt fails, the sender marks it dead again: no new retry schedule.

**Consequences.** No schema change. The 143,464-decision replay figure (M2) predates overrides; the M9.1 re-run on the current database is the new figure (BENCHMARK.md). A re-enable API for endpoints does not exist; if one is added, pending deliveries resume.

## ADR-050 Hot-path tail regression: cause and fixes
**Status:** Accepted 2026-12-08 (M9.1).

**Context.** The M9.1 re-measure met p99 < 100 ms at 200 RPS in 1 of 3 isolated runs (M6: 3 of 3) and 0 of 3 with the investigators draining a backlog (BENCHMARK.md). Every slow stage was a Postgres write or round trip. The cause was investigated on 2026-12-08 by changing one thing at a time; the k6 summaries of every run are in `load/benchmarks/2026-12-08-m91-cause/`, and the Postgres counters of each run (`pg_stat_bgwriter`, `pg_stat_wal`, block reads) were taken before and after it.

**Findings.**
1. **Postgres ran on stock settings against a 4 GB database.** `shared_buffers` 128 MB, `max_wal_size` 1 GB, `checkpoint_timeout` 5 min. The indexes the payment path writes to (random UUIDs, about 700 MB) did not fit, so backends wrote dirty pages themselves (55k to 77k per 60 s run) and load runs filled the WAL cap fast enough to force checkpoints. The worst isolated M9.1 run overlapped a forced checkpoint that wrote 36 % of the buffer pool over 71 s, and autovacuum of `outbox_events` and `transactions`; a bad run on 2026-12-08 overlapped ANALYZE of `idempotency_records` and `outbox_events`. Five runs on stock settings: p99 72.9, 81.7, 179.2, 77.8, 66.5 ms. Five runs after sizing: p99 60.9, 89.5, 76.2, 75.5, 69.5 ms, no checkpoint during any run and no backend writes in four of them (the fifth read exactly 65,536, with no bgwriter or checkpoint activity beside it). Counters, the checkpoint log line, the worker-query plans and the run map are in `load/benchmarks/2026-12-08-m91-cause/README.md`, with the helper script `runload.sh`.
2. **Three worker queries read far more than they needed.** The investigator's lease (`status = 'open' OR (status = 'summarizing' AND lease_until < now())`, ordered by priority and age) cannot use the `(status, priority, created_at)` index, so every poll scanned and sorted the whole case table. The LLM budget check sums `llm_usage` twice under a global advisory lock (ADR-035): 15 ms and 1,701 pages per sum, although 367 of 122,000 rows cost anything (mock calls cost $0). The merchant baseline in `gather_evidence` read about 3,700 heap pages per case.
3. **`/dev/shm` was 64 MB** (Docker's default): `VACUUM` failed with "could not resize shared memory segment ... No space left on device", and a parallel query could fail the same way.
4. **The benchmark data drifts.** k6 reuses 2,000 customers, so each now has about 229 payments in 30 days (47 at the start of M6), and every request reads and scores that history (HISTORY_LIMIT 1,000). This explains most of the higher p50 (15 ms against 12.5 ms in M6); it is a property of the synthetic load, not a defect, and each benchmark run adds to it.
5. **With the investigators on the same host, the tail is still far above target, and the fixes above do not change that.** This load flags 70 to 88 % of payments (`review` or `decline`), so it opens about 160 cases a second, each with its evidence queries, retrieval and commit. Ruled out by measurement: API CPU (8 uvicorn workers instead of 4: p99 697, 385, 744 ms), WAL flush (`synchronous_commit = off` for one diagnostic run: p99 338 ms), the summaries (paced to 20 a second: p99 1,460, 548, 621, 372 ms). Investigators alone hurt; the webhook sender alone did not.

**Decision.**
- **Size Postgres for the data** (`docker-compose.yml`): `shared_buffers=1GB`, `effective_cache_size=3GB`, `max_wal_size=4GB`, `checkpoint_timeout=15min`, `wal_compression=lz4`, `log_autovacuum_min_duration=1s` (so maintenance that overlaps a run is visible in the log), `shm_size: 1gb`. Sized for the 7.6 GiB Docker VM; M10 sizes them for the EC2 instance.
- **Index the worker queries** (migration 0011): partial `ix_investigation_cases_claimable (priority, created_at) WHERE status IN ('open','summarizing')`; partial covering `ix_llm_usage_paid (created_at) INCLUDE (cost_usd) WHERE cost_usd > 0`, with `cost_usd > 0` added to both budget sums (the totals are the same); `ix_transactions_client_merchant_created_at (client_id, merchant_id, created_at DESC) INCLUDE (amount_minor, customer_token)` replaces `ix_transactions_merchant_id_created_at` (its only user), built `CONCURRENTLY` so payments are not blocked. Measured: lease 0.18 ms (index scan), sums 0.3 ms, merchant baseline 1.3 ms (index-only scan). `tests/integration/test_worker_query_plans.py` EXPLAINs the SQL the repositories send and fails if a query stops matching its index.
- **Rejected: pacing the summariser** (a per-worker summaries-per-second cap). It made no measurable difference, so it was not kept.
- **The plan target stays defined on the M6 conditions** (API, outbox publisher and feature updater; no investigators). The cost of opening cases at this load's 160 a second on the same host is recorded, not hidden; it is an M15 item (run workers on separate resources or cap their CPU, and make the benchmark load realistic).

**Consequences.** Postgres uses about 1.7 GiB of the VM instead of about 0.25 GiB. Benchmarks report the per-customer history depth next to the result, because it changes per-request cost. The investigation created about 525k load-test payments and 472k cases; the investigators drained the case backlog, and the test payments were then deleted with their dependent rows (user's OK, 2026-12-08). The clean final re-measure is still open: the host ran out of memory (BENCHMARK.md).

## ADR-051 Outcomes and labels (M13)
**Status:** Accepted 2026-12-09 (design agreed with the user before any code: "go with the M13 design as it is").
**Context.** Until M12 labels existed only outside the platform: `is_fraud` in the synthetic generator, and a local file for the shadow run. Analyst overrides were stored as decisions and actions but never used as labels. Real labels arrive late (a chargeback comes days or weeks after the payment), some never arrive, and some are wrong. A training set that ignores *when* a label became known leaks the future into the past.
**Decision.**
- **One append-only `labels` table** (SELECT and INSERT for the app role only, like `shadow_scores`). One row per outcome: `kind` (`chargeback`, `confirmed_fraud`, `confirmed_legit`, `refund`, `dispute_opened`, `analyst_disposition`), `label` (`fraud`, `legit` or none), `source` (`merchant`, `analyst`, `generator`), `occurred_at` (when it happened), `available_at` (when the platform learned it), `recorded_at`, and `external_id`, unique per client and source.
  - The label follows from the kind: chargeback and confirmed fraud mean fraud; confirmed legitimate means legit; a refund and an open dispute carry no label. Only an analyst disposition carries its own (approve = legit, decline = fraud). A CHECK enforces this.
  - A correction is a new row, never an update.
- **Effective label of a payment at time T:** among its labelled rows with `available_at <= T`, the highest priority wins (chargeback and confirmed fraud 3, confirmed legitimate 2, analyst 1); within a priority, the latest `available_at`; on an exact tie, the row recorded later. Pure function in `domain/labels.py`.
- **Merchants report outcomes** with `POST /v1/outcomes` (API key, `Idempotency-Key`, problem+json). The server sets `available_at`: a client cannot backdate what it knew. `occurred_at` must lie between the payment and now; within 5 minutes of either bound it is clamped (clock skew), beyond that refused. Source `merchant`. No new event: nothing consumes labels yet.
- **Simulated outcomes** (`scripts/simulate_outcomes.py`) come from ground truth with delay and noise: frauds get a chargeback with probability 0.80 (delay about 3–25 days, median about 10) or a customer fraud confirmation with 0.15 (about 2 days); 5 % are never labelled; 0.3 % of legitimate payments get a "friendly fraud" chargeback (a wrong label, on purpose); 2 % get a refund (no label). Seeded history is labelled with backdated `available_at` (source `generator`, inserted as the owner like `seed_history.py`); live traffic is labelled through the endpoint on a scaled clock.
- **Analyst approve and decline write a label** (`analyst_disposition`, source `analyst`) in the same transaction as the override. They are stored and reported but **excluded from training sets by default**: analysts only see what the model flagged, so learning from them feeds the model's own bias back. A flag includes them.
- **Datasets as of a cut-off T** with a maturity window M (default 21 days in synthetic time): only payments created at or before T − M, only labels with `available_at <= T`. A matured payment without a label counts as legitimate (stated as an assumption, and the builder reports how many rows relied on it). Features come from the one shared feature function over each payment's history in Postgres, so seeded history (no decisions) is covered. A unit and a Hypothesis test prove that no label or payment after T reaches the set and that moving T back never adds rows. Retraining on it is not part of M13: a model trained on platform labels is a new candidate under ADR-005.
- **Metrics over time** (`scripts/model_metrics.py`): per matured decision day, precision and recall at the decline and at the flag threshold, and PR-AUC of the active and the shadow model, from labels arrived by the time of the run. Snapshots go to an append-only `model_metric_snapshots` table (a week's numbers change as labels arrive), readable through an admin endpoint for the M14 Models page.
- **"Degraded", fixed before measuring:** recall at the flag threshold for a matured week more than 10 points below the mean of the previous 4 weeks, with at least 30 frauds labelled in that week.
**Consequences.** Labels have provenance and a time, so any training set or metric can be rebuilt as of any past moment. Unlabelled-means-legitimate after maturity understates fraud by the never-labelled share (5 % of frauds in the simulation); the builder reports the assumption instead of hiding it. Out of scope: retraining, drift alerting through Alertmanager (M10), the console UI (M14).
**Implementation notes (2026-12-09).**
- *Metrics decide each matured payment again*, from the shared feature walk with the released rules and policy and the active or shadow model (`risk/monitoring.py` `decide`, equal to `RiskEngine.evaluate` for the same model, tested), grouped by calendar week (Monday, UTC). Stored decisions are not read: seeded history has none. The per-day wording above became per week, the unit of the "degraded" rule.
- *Snapshots:* migration 0015 `model_metric_snapshots`, one row per run, model and week; append-only for the app role; `GET /v1/admin/model-metrics` returns the newest runs.
- *Simulator:* `history` inserts only outcomes whose time has come (later ones are counted, not inserted) and can write the ground truth to a git-ignored file; `model_metrics.py --truth` prints the same weeks against it, never stored. `live` derives the idempotency key and reference from the transaction and the kind, so running it again records nothing twice (409).
- *What the first run showed* (MODEL_CARD, "Metrics over time on platform labels"): with 939 frauds in 367,533 payments, the 0.3 % friendly-fraud chargebacks outnumber the true fraud labels (the matured rows hold 1,403 fraud labels and 540 true frauds). They fall mostly on payments the model rightly approved, so label-based recall (30.6 % for v2 over all weeks) is far below the truth (82.6 %), while precision barely moves (7.4 % vs 7.6 %). With 56–164 labelled frauds a full week, the noise can hide a real drop (v2's week of 2026-10-12 is degraded against the truth, not on labels) and could as well create a false one. The rule stays as fixed; reading it needs this caveat.

## ADR-052 Console v2 backend: queue fields, assignee directory, due time, duties (M14)
**Status:** Accepted 2026-12-10 (design agreed with the user before any code: "go with the M14 design as it is").
**Context.** The console v2 layouts (DESIGN.md) need values the API did not return: a risk score and the current decision per queue row, the previous period on the stat tiles, a list of analysts to assign to, a due time, and model metrics an analyst may read. `assigned_to` was free text and any analyst could close an escalated case (SECURITY.md).
**Decision.**
- **Queue fields.** Each case item carries `score` (the engine's combined score, from the case's own scores evidence), `current_decision`, `due_at`, `customer_token` and `payment_at`. The list filters on `current_decision`, which gives the "approved after review" tab.
- **Current decision without a per-row read.** Overrides are only made by the approve and decline case actions, so the closing action stores its decision on the case (`resolution`). `COALESCE(resolution, decision)` equals the transaction's latest risk decision. Reading the latest `risk_decisions` row per case instead cost 5.5 s for the "approve" filter over 378k local cases; with the column and a partial index it is 0.1 ms. The page of case ids is chosen first and the payment columns are joined to those rows only (1.2 s otherwise, 141 ms as before).
- **Previous window.** `/v1/overview` adds the engine decision counts of the equally long window before. Case counts are a current state and have no previous figure.
- **Analyst directory.** A table `analysts` (user id, role, tenant, email, first and last seen) records each console user on their first request with a verified token, and again when role, tenant or email change (one write per process per user). The API never holds a Supabase admin key. `GET /v1/analysts` lists the caller's tenant's analysts (admin: every tenant's, each with its tenant; admins are not assignees and assign only themselves). An assignee other than the caller must be an analyst of the case's tenant; otherwise 422 `unknown-assignee`. The email is for display only and never authorises anything.
- **Due time.** `due_at` = opening time + 4 h for declines (priority 1) or 24 h for reviews (priority 2), stored when the case opens so a later change of the SLA never moves an existing case. The migration backfills every existing case with the same rule.
- **Separation of duties on escalated cases.** Escalating clears the assignee. Only an admin reassigns an escalated case, and only its assignee or an admin approves or declines it (403 `case-action-forbidden`; notes stay open to all). Without the first two rules an analyst could take the case, escalate it and close it themselves (found by the M14 verifier before release).
- **Models page data.** `GET /v1/models` (analyst or admin): registered models with their training-time metrics and role, and the weekly metric runs (ADR-051) of one API client of the caller's tenant. The reliability plot stays in MODEL_CARD: its data exists only in an offline report the API does not serve.
- **No live push (SSE).** Pages refresh after each action; nothing measured needs more.
**Consequences.** One migration (0016, expand only). `resolution` must be set by any future path that overrides a decision; today `ApplyCaseAction` is the only one, and a test checks that the column agrees with the latest decision row. The directory only knows users who have signed in at least once, so a new analyst appears in the picker after their first visit; rows never expire, so an analyst removed in Supabase stays listed (and assignable) until removed by hand, and `last_seen_at` is approximate. Only the "approve" filter was measured; `review` and `decline` filter on an unindexed expression (cost as for the plain queue).

## ADR-053 Hot path with the investigators on the same host; benchmark regression rule (M15)
**Status:** Accepted 2026-12-10. **Context:** ADR-050 left one item open: with the investigators beside the API, the load of `load/transactions.js` (2,000 reused customers at 200 RPS) flags nearly every payment, about 160 cases a second are opened, and p99 went to 184.7 ms – 2.13 s over 24 diagnostic runs (M12's back1–3: 120 ms – 1.88 s). M15 measured two options agreed in the design: a realistic load profile, and a CPU cap on the investigator container. It also added a regression check.

**Decisions.**
1. **Optional CPU cap, default off.** `docker-compose.yml` gives the investigator `cpus: ${LG_INVESTIGATOR_CPUS:-0}` (0 = no limit, as before). The cap is not made the default yet. With it (1 CPU) on the realistic profile, p99 stayed under 100 ms in 3 of 3 runs, against 1 of 3 and 0 of 3 without it. But the flag rate drifted between the sets (BENCHMARK.md, 2026-12-10), so the evidence is 3 runs per condition with a confound. At the stress load the three measured capped runs had no dropped iterations and p99 147–222 ms, but the capped warm-up just before them (the first minute after switching clients) failed 7.5 % of requests with p99 7.35 s; the measured runs paid with a case backlog (6,600–7,600 cases opened per run against 12,000 flagged payments; 18,519 events behind after 3 runs). **Trade-off:** a capped investigator protects payments and delays cases; the case queue is advisory and has a due time (ADR-052), payments are not. For the deploy (M10) the investigators run on their own resources anyway (the plan's separate worker processes), which is the same trade-off without the cap.
2. **Realistic profile = a larger seeded pool.** `LOAD_CUSTOMERS` is now passed to k6 (it was silently fixed at 2,000), and a client is seeded with as many customers. At 20,000 customers the flag rate started at 13 % (not the low single digits the design expected) and rose as the session's runs filled the one-hour velocity windows. A stable profile needs the pool to grow with the payments sent per hour; measured sets should use a fresh pool or start an hour apart.
3. **Regression rule.** `scripts/bench_regression.py`, baseline built by it from the M12 clean runs iso1–3 (median p99 45.9 ms): fail on any error or dropped iteration, or a median p99 over 3+ runs more than 25 % above the baseline or above 100 ms. **Finding:** the rule flags runs of unchanged code. M12's own later runs (iso4–5 + dev1) and the M15 isolated runs (p99 66.5–88.7 ms, target 3 of 3) both fail it. The rule was fixed before measuring and is kept as written; changing the tolerance or the baseline (for example a baseline re-measured in the same session as the candidate) is left to the user.

**Consequences.** No hot-path code changed in M15 except constant predicates rendered as SQL literals so cached generic plans keep their partial indexes (case lease, LLM spend, delivery log; found by the plan tests). The ADR-050 item is narrowed, not closed: the measured conditions that meet the target with investigators present are "capped" or "separate resources".

## ADR-054 M16 credibility work: real data, serving the tree model, label noise, real AI runs, capacity
**Status:** Accepted 2026-12-14 (user: "let's perform this all task", on the five-point plan given in chat). Every protocol below is fixed here before its first measurement. A protocol changed after a result is recorded as a second run, with both results kept.

**Context.** A review of the finished M15 state found five weaknesses the documents already admit one by one: (1) every model number is on fraud the project generated itself; (2) the stronger model (`lgbm-v3`) only shadows; (3) label-based monitoring cannot tell a good model from a bad one (recall 30.6 % on labels against 82.6 % true, ADR-051); (4) the LLM path has run almost only against the mock, on an invented corpus; (5) the performance claim is one load level on one laptop, and the regression rule flags unchanged code (ADR-053). M16 addresses them at no new cost except LLM spend inside the existing caps. M10 still runs last.

### 1. Serving `lgbm-v3` (the ADR that ADR-048 requires)
- **How it is scored.** Unchanged from shadow scoring: `risk/tree_model.py`, pure Python over the JSON artifact, parity with LightGBM 4.4e-16. No native library enters the API image (ADR-020, ADR-021 hold). The artifact is not changed: its `training.use` field still reads "shadow scoring only", and this ADR supersedes that note.
- **Thresholds belong to a model.** Thresholds 1.1 were searched for `lr-v2`. A new file `policy/by-model.yaml` maps a model version to the thresholds version tuned for it; a model not listed uses the configured default. The engine provider reads it on every model swap, so a rollback also restores that model's thresholds. Each decision still records the triple it was made with.
- **Threshold search for `v3`:** the ADR-048 search, unchanged (searched on seeds 10–11, judged on seed 7's last 9 days, raw scores only). The decline limit is the legitimate decline rate of the serving system (`rules@1.1+model@v2+thresholds@1.1`) on the same rows; the review cap stays 2 %.
- **Promotion gate, all four required:**
  1. On the judging window, `v3` with its thresholds flags more fraud amount than the serving system, within both constraints. If the searched thresholds do not beat `v3` with thresholds 1.1, 1.1 is kept and no new policy file ships.
  2. Hot path at 200 RPS with `v3` active: p99 < 100 ms in 3 of 3 isolated runs, and it passes the same-session regression rule (section 5) against `lr-v2`.
  3. `verify-decisions` replays decisions made by `v3` with 0 mismatches.
  4. A test shows a switch to `v3` and a rollback each serve the thresholds paired with the model.
- **Gate 1, second protocol (fixed 2026-12-14 after gate 1 failed and before this run; user: "run the second gate with the precision rule").** Gate 1 judged declines by the share of legitimate payments declined, so a model that declines more fraud at the cost of a few more legitimate payments could not pass. The second protocol changes one thing: the decline constraint becomes **precision at decline**, frauds declined divided by all payments declined, which must be at least the serving system's on the same rows (search set for the search, judging window for the judgment). Rows, the 2 % review cap, the grid, the ranking keys, the rule for keeping thresholds 1.1 and the pass condition (more fraud amount flagged than the serving system, within both constraints) are unchanged. The number of legitimate payments declined is reported for both systems, so the cost this rule accepts is visible. The rule was chosen after seeing gate 1's result, is labelled so, and both results are kept. Gates 2–4 are unchanged.
- **Gate 2, how it is run (fixed 2026-12-14 before it ran; the host has 8 GB of free disk, too little for six fresh pools, as in section 5):** the 40,000-customer pool of the breaking point is reused for every run, starting at least one hour after the last case-opening run so the one-hour windows are empty. Isolated (investigator and webhook-sender stopped), realistic profile, 200 RPS for 60 s. One warm-up with `v2`, then `v2` and `v3` interleaved three times; each switch goes through `activate-model` and the run starts after the 5 s swap interval has passed twice. The API image is rebuilt from the working tree first. Pass: `v3` meets p99 < 100 ms with no failed request and no dropped iteration in 3 of 3 runs, and `bench_regression.py compare` passes with the `v2` runs as the baseline. The flag rate of every run is reported, so a drift of the pool is visible.
- **If the gate passes:** `v3` becomes the active model and the default of `register-model`; `lr-v2` becomes the shadow, so the comparison continues with the roles swapped. **If any part fails:** `v3` stays the shadow and the failure is recorded.

### 2. Real data: the IEEE-CIS fraud dataset (offline evaluation only)
- **Data.** `train_transaction.csv` and `train_identity.csv` of the Kaggle competition `ieee-fraud-detection` (real card-not-present payments from Vesta; the competition's test files carry no labels and are not used). Downloaded by the user under the competition rules they accept; kept in `backend/data/` (git-ignored). No row, and no file derived per row, is committed: only aggregate metrics.
- **Nothing trained on it is served.** The platform's API, rules and registry stay on synthetic data. This is an evaluation of the method, not a product model.
- **Field mapping (fixed; the dataset has no customer, merchant or device identifier, so each is a stand-in and is reported as one):**
  - `amount_minor` = `TransactionAmt` × 100, rounded; currency taken as USD.
  - `created_at` = a fixed origin plus `TransactionDT` seconds.
  - `customer_token` = the tuple `card1`–`card6` and `addr1` (one card at one billing region).
  - `merchant_category` and `merchant_id` = `ProductCD` (5 values; the only merchant-side field).
  - `device_id` = the tuple `DeviceType`, `DeviceInfo`, `id_30`, `id_31`, `id_33` where the identity row exists. This is a coarse fingerprint many customers share, not a device ID.
  - Payment status: every payment counts as succeeded (the dataset has no failures), so `failed_24h` and `device_failed_24h` are 0.
- **Split.** By time: the first 80 % of `TransactionDT` trains, the last 20 % tests. Features come from the platform's one feature function over each customer's earlier payments.
- **Runs, hyperparameters as fixed in ADR-048, no tuning:**
  - **A. Platform features.** Logistic regression and LightGBM on the 13 platform features.
  - **B. Reference.** LightGBM on the dataset's own columns (numeric as they are, categorical as category codes), to show how much of the available signal the platform features carry.
  - **C. Transfer.** `lr-v2` and `lgbm-v3`, trained on synthetic data, scoring the real test rows unchanged.
- **Second run (protocol fixed 2026-12-14, after the first result and before this run; user: "do the second real data run").** The first run could not tell coarse stand-ins from narrow features. The second changes one thing: `customer_token` gains a third part, the day the card was first seen, `floor(TransactionDT / 86,400) − D1` (`D1` is the dataset's days-since-first-transaction column; this "card + address + start day" key is the customer key commonly used for this dataset). A payment with `D1` empty keeps an empty third part. Split, device and merchant mapping, features, runs A and C, hyperparameters and metrics are unchanged; run B does not depend on the key and must reproduce. Both results are kept and quoted together; the key was chosen after seeing the first result and is labelled so.
- **Reported:** fraud rate, PR-AUC, ROC-AUC, Brier, recall at 2 % of legitimate payments flagged, a 1,000-resample bootstrap interval of each PR-AUC, and A's LightGBM − LR gain with its interval. PR-AUC is read against the fraud rate, which is several times the synthetic one. Nothing is adopted from this evaluation.

### 3. Monitoring under label noise
The simulator's friendly-fraud chargebacks carry a fraud reason, as real ones do: a reason code cannot separate them, and none is added to do so.
- **Trusted positives.** Recall is also measured only on payments with a `confirmed_fraud` label (the customer reported it), which friendly fraud never produces. On a random subsample of true frauds this estimates true recall; the caveat is that a customer's report is assumed independent of the model's score.
- **Every weekly and windowed rate is reported with a 95 % Wilson interval**, and the report states the smallest drop the label volume could detect.
- **"Degraded v2", next to the ADR-051 rule, which stays:** recall at the flag threshold on trusted positives over the latest 4 matured weeks, against the 8 weeks before them. It fires when the upper bound of the recent interval is below the lower bound of the reference interval. A second signal fires on precision at decline in the same way.
- **Score drift without labels.** Population stability index of the model score per week against the first 4 weeks (10 quantile bins of the reference; alarm above 0.2, the usual convention), and the flag rate per week. It needs no labels and no maturity wait.
- **Retraining on platform labels.** Logistic regression (the `v2` recipe) and LightGBM (ADR-048 hyperparameters) trained on a dataset cut by `build_dataset` (ADR-051), with its noisy, delayed labels; judged against the generator's ground truth on later payments, next to the same recipes trained on true labels. Report only: a model trained this way is a candidate under ADR-005 and is not registered here.
- **Judged against the simulation's ground truth:** whether degraded v2 fires in the week the truth shows a drop (2026-10-12 for `v2`), and whether it fires anywhere else. Either result is recorded.

### 4. Real LLM runs and real text
- **Investigator batch.** 300 cases from fresh synthetic traffic summarised with the real provider (`gpt-5.4-nano`, prompt as shipped), estimated at $0.15; the faithfulness judge on 60 of them, estimated at $0.06. Reported: valid-output rate, share of citations that name evidence the case holds, fallback rate, latency p50/p93/p97/p99, cost per case, judged faithfulness, and 40 claims for the user to label by hand. The run is announced with its estimate before it starts and stays inside the $0.25 daily and $2 total caps.
- **Real corpus.** The text of Regulation E (12 CFR 1005) and Regulation Z (12 CFR 1026) from the eCFR, which is US federal text in the public domain, ingested as a second corpus beside the synthetic handbook. The synthetic corpus, its CI gate and the investigator's handbook lookup are not changed.
- **Golden v3.** 60 questions on the real corpus written by a separate agent that sees the documents but not the retrieval code, its configuration or any result. The shipped retrieval configuration is evaluated on it **once**, with no tuning: recall@6, hit@6, MRR and bootstrap intervals. The soft routing was tuned for the synthetic corpus's document kinds; if it does not apply to the new corpus, that is reported, not fixed.

- **How the real corpus is kept apart (set 2026-12-14, before its evaluation).** The regulation sections go into a database of their own on the same server (`ledgerguard_regs`, same migrations), one document per section, sections only (no appendices, no official interpretations), each stored with kind `handbook` because the table allows three kinds. With one kind the routing has nothing to choose between. Lexical search over the same chunks is reported beside the shipped configuration as the plain baseline; it is not a second attempt.

### 5. Capacity and the regression rule
- **Regression rule, replacing ADR-053's (user decision, 2026-12-14):** baseline and candidate are measured in the same session, interleaved (baseline, candidate, three times), each on a fresh customer pool of the same size. Fail on any failed request or dropped iteration in the candidate, a candidate median p99 more than 25 % above the baseline median, or above 100 ms. The fixed `baseline.json` remains only as a record.
- **Breaking point.** Isolated condition, realistic profile (fresh 20,000-customer pool per step): 200 RPS, then steps of 100 RPS, 60 s each, until p99 ≥ 100 ms or failed requests ≥ 0.1 %. Reported as "holds to X, breaks at Y" with p50/p93/p97/p99 per step, on this laptop; M10 repeats it on the EC2 host.
- **The headline benchmark uses the realistic profile.** The 2,000-customer profile stays as the stress case and is named so.
- **Investigators on the same host.** ADR-050 measured pacing of the *summaries* and rejected it. M16 measures a cap on case *opening* (events consumed per second by the investigator), which is what ADR-050 found expensive. It is kept only if 3 of 3 runs with investigators meet the target on the realistic profile without the CPU cap; otherwise the result is recorded and the CPU cap or separate resources remain the answer.

- **Changes to the two measurements above, made 2026-12-14 before either ran, because the laptop has 13 GB of free disk and a seeded 20,000-customer pool takes about 2 GB:**
  - *Breaking point.* One fresh pool of **40,000** customers serves the warm-up and every step, in place of a fresh 20,000-customer pool per step. Up to 600 RPS a customer of this pool has received about 3 payments on average by the end of the step, where the velocity rule needs 8 in an hour. The share of flagged payments is reported for every step, so any drift is visible. A step also counts as broken when k6 drops iterations.
  - *Cap on case opening.* Measured on the same pool at least one hour after the last breaking-point step, so the one-hour windows are empty again. Capped and uncapped runs are interleaved (uncapped, capped, three times) after one warm-up: without an uncapped control from the same session a pass would not show that the cap did anything. The cap is `LG_INVESTIGATOR_MAX_CASES_PER_S` (events the investigator consumes per second; 0 = no cap), set to **20** for the measurement: 200 RPS at the 13–27 % flag rate M15 saw on this profile opens 26–54 cases a second, so 20 holds the investigator below the load and lets a backlog build, which is the trade being tested. The backlog after each run is reported.

**Outcomes so far (2026-12-14; details in MODEL_CARD.md).**
- **§1, gate 3 passed** (`verify-decisions`, 2026-12-14): **1,890,036 decisions replayed, 0 mismatches** (1,890,007 engine decisions reproduced exactly, among them all 42,778 made by `v3` with thresholds 1.2 in gate 2, including the run cut short at 09:26; 29 analyst overrides verified), 1,645 s. Gate 4 passed (`test_risk_engine_provider.py`, and two API processes switch to `v3` and roll back in `test_hot_activation.py`). Gate 2 alone decides the outcome.
- **§1, gate 2 failed: `lgbm-v3` stays the shadow.** Interleaved with `v2` at 200 RPS (realistic profile, isolated): `v3` p99 100.6, 437.9 and 583.2 ms (the third repeated alone after a Docker restart, with 42 dropped iterations); `v2` 572.4, 85.4 and 66.0 ms. Median p99 437.9 against 85.4 ms, median p93 70.0 against 24.4 ms. Tree scoring costs 0.5–0.7 ms per decision at the median. The thresholds pairing (`policy/by-model.yaml`, thresholds 1.2) and tree activation stay in the code; `v2` is active, `v3` the shadow, `register-model` unchanged.
- **§1, gate 1, second protocol: passed.** With precision at decline as the decline constraint, the search chose review 0.05 and decline 0.375 (thresholds 1.2), which beat `v3` with thresholds 1.1. On the judging window: 424 frauds flagged against 372, 404 declined against 278, fraud amount flagged 89.4 % against 83.2 %, legitimate flagged 1.79 % against 1.80 %. Precision at decline 0.896 against the limit 0.894, so the margin is thin; the cost is **47 legitimate declines against 33** (14 more of 28,843). The review threshold sits at the grid's lowest value. Gate 1 re-ran unchanged after the script change and reproduced. Gates 2–4 are recorded above.
- **§1, gate 1 failed as written.** No threshold pair meets both constraints for `lgbm-v3`. With thresholds 1.1 it declines 37 legitimate payments against 33 on the judging window (109 against 97 on the search set), over the limit, while declining 387 frauds against 278. `lgbm-v3` stays the shadow. At this point gates 2–4 were not run and thresholds per model were not built; both came after the second protocol (above).
- **§3 measured.** Trusted-positive recall recovers the true recall within its interval (v2: 88.2 %, interval 78.5–93.9, truth 82.6 %, all labels 30.6 %). Degraded v2 fired nowhere, on labels or on the truth: at 21–31 trusted positives per 4 weeks it could show only a drop of 30 points or more. PSI showed no drift (the history has none). Retraining on labels of which 70 % of the frauds are wrong cost logistic regression 0.027 PR-AUC and LightGBM nothing measurable.
- **§2 measured, one run.** On real payments (104,637 test rows, 3.40 % fraud) the platform's 13 features give PR-AUC 0.0995 with LightGBM and 0.0847 with logistic regression (gain 0.0148, below ADR-005's margin); the dataset's own 431 columns give 0.5507; the unchanged synthetic models 0.0767 and 0.0660. The features that separate the synthetic fraud carry little of the real signal, and the dataset's stand-ins for customer, merchant and device are coarse; the run cannot tell the two apart. Two details the protocol did not state, set before the run: an identity row with all five device fields empty counts as no device, and the 80 % is of the time span, not of the rows.
- **§2, second run.** With the card's start day in the customer key (222,493 customers against 43,018), the platform's features give PR-AUC 0.0951 with LightGBM (0.0904–0.1001) and 0.0816 with logistic regression; run B reproduced at 0.5507. The finer key did not help, so the coarse customer stand-in is not the cause of the low first result.
- **§4, investigator batch measured (second attempt, 2026-12-14, new key).** 297 of 300 cases summarised on `gpt-5.4-nano` (prompt `inv-v4`) before the $0.15 summary cap stopped the run; 0 fallbacks, 293 valid on the first attempt (4 needed a retry); **1,336 of 1,340 citations (99.7 %) name evidence the case holds**; latency per call p50 2.23 / p93 2.98 / p97 3.33 / p99 4.06 s; $0.000499 per case. The judge (`gpt-5.4-mini`, `rag-judge-v1`) checked 49 of the planned 60 before its $0.06 cap stopped it: **109 of 121 risk-factor claims supported (faithfulness 0.901)**, 40 of 49 cases fully supported. 40 claims are in `evals/human_review/m16-investigator-claims.csv` for the user to label. Phase cost $0.204312. Both caps stopped their stage slightly short of the plan; nothing was retried past them. Source: `evals/results/m16-investigator-real.json`.
- **§4, first attempt: the OpenAI key was expired.** The first attempt (2026-12-14) got HTTP 401 `expired_secret_key` on every call, so nothing was summarised and nothing was billed. One reservation of $0.000794 stays in the ledger as `reserved`, because the run was stopped during that call; the ledger counts it, so recorded spend then read $0.183877 (designed to over-estimate). The batch ran later with a new key (above).
- **§4, real corpus measured once.** The shipped `recursive/hybrid_rerank` reaches recall@6 0.675 (0.558–0.783), hit@6 0.700, MRR 0.523 on golden v3 over Regulation E and Z, against 0.942 recall on the synthetic golden v2; lexical search over the same chunks reaches 0.375. 18 of the 21 misses are vocabulary mismatches. Not tuned afterwards.
- **§5, breaking point measured.** Realistic profile, isolated, one fresh 40,000-customer pool: holds at 200 RPS (p99 77.1 ms, 0 errors, 0 dropped), breaks at 300 RPS (p99 676.2 ms, 75 dropped iterations). The Postgres-bound stages (idempotency, persist) make the tail.
- **§5, regression rule implemented** (`bench_regression.py compare`).
- **§5, cap on case opening not kept.** Interleaved at 200 RPS on the realistic profile with the investigator on the same host (mock LLM): capped runs met the target 1 of 3 (p99 91.3, 378.7, 104.3 ms), uncapped 2 of 3 (62.7, 39.9, 189.3 ms). Each capped run left 4,451–4,901 events waiting; uncapped runs ended with none. The misses sit in the Postgres stages in both arms. The setting stays in the code, default 0 (off).

**Consequences.** The real-data numbers will be far below the synthetic ones and are the ones to quote. One public dataset is not a card network's data: the claim becomes "measured on real public data", no more. The LLM budget falls by about $0.21. If the promotion gate passes, new decisions carry `model@v3` and the CI smoke expectation changes.

## ADR-055 Demo merchant: live synthetic traffic, scripted attacks and a console switch

**Context.** The console only shows cases that payments create, and payments come from merchants through the API. A demo or a recorded video therefore needs something that sends payments live. The IEEE-CIS data cannot be used for that: its rules forbid publishing or redistributing it (ADR-054), so it stays on this PC and out of any video. The Models page cannot show a live session either: its metrics count only payments at least 21 days old (M13).

**Decision.**
- **A demo merchant** (`backend/scripts/demo_merchant.py`) is an ordinary API client. `setup` creates the client with 30 days of device-enabled synthetic history on **seed 21**, which no model was trained or evaluated on. It also writes the next 24 hours of the same generator's payments as a live stream to the git-ignored `backend/data/demo-merchant/`, with the API key and the ground truth. `run` sends that stream through `POST /v1/transactions`, 2 per second by default.
- **Scripted attacks**, sent on request through the same API:
  - card testing: six 1–3 USD payments on one card, 1.5 s apart;
  - account takeover: a new device and an unfamiliar category at about 30× the usual amount, then 12,000 USD;
  - device ring: one new device for six customers.
- **Truth labels go through the platform's own path.** The simulator reports each fraud through `POST /v1/outcomes` after 60 s: `chargeback` for the stream's frauds, `confirmed_fraud` for attacks. Legitimate payments get no outcome.
- **A live scorecard** compares the API's real decisions with the simulator's ground truth for the current session. It is shown in the console and labelled as such. It is a demo figure, not a benchmark: time is compressed (a day of payments in under an hour).
- **Console switch: `/v1/demo`** (status, start, stop, attacks), backed by a few Redis keys (`lg:demo:*`).
  - Usable by analysts of `LG_DEMO_TENANT_ID` and by admins; everyone else gets 404. Unset means the endpoint is off and no Redis client is opened.
  - A run lasts at most 30 minutes and ends by itself, and attacks are at least 20 s apart, so a forgotten session cannot spend the LLM budget for hours.
  - Nothing here touches decisions, financial state or the hot path.
- **The demo login** `demo-analyst@example.com` (`seed_dashboard_users.py --tenant-demo`) sees only the demo tenant. A recording therefore never shows another tenant's data, including the IEEE-CIS rows.

**Consequences.**
- A recorded or public demo shows real decisions, real cases and real investigator summaries, made by the same code as everything else, on data that may be published.
- Cost: at 2 payments/s about 5 % of the stream is flagged, about 6 cases a minute. With the real model (`gpt-5.4-nano`, about $0.0005 a case, M16) that is about $0.003 a minute, and the $0.25 daily cap still applies.
- The simulator runs as a local process. M10 will need it as a container.

