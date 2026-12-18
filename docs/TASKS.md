# Tasks & Milestones

Owner: you. One milestone at a time; the next starts only after acceptance and approval.
Status: ✅ done · 🟡 in progress / partially verified · ⬜ not started

| M | Weeks | Deliverable | Status |
|---|---|---|---|
| 0 | 1 | Foundation | ✅ done — verified locally and CI green (run 42002451764) |
| 1 | 2 | api_clients, transactions API, idempotency, audit, problem+json | ✅ done — verified locally and CI green (run 42166619870) |
| 2 | 3–4 | Synthetic data, rules v1, features, LR model, policy, decisions endpoint, first k6 | ✅ done — verified locally and CI green (run 43839427935) |
| 3 | 5 | Outbox, publisher, consumers + inbox, retry/DLQ, replay CLI | ✅ done — verified locally, Linux suite, chaos drills, CI green (run 43857220697) |
| 4 | 6–7 | Investigator: evidence, LLM client, validation, cases | ✅ done — Windows + Linux suites, real LLM demo ($0.005), CI green (run 47098088173) |
| 5 | 8 | Supabase JWT, investigations API, webhooks | ✅ done — Windows + Linux suites (196), benchmark, CI green (run 47102768809) |
| 6 | 9–10 | Failure matrix, chaos, k6 suite, dashboards → **tag v0.1.0** | ✅ done — Windows suite (210), chaos + scale + soak, CI green (run 47271178088), tag `v0.1.0` |
| 7 | 11 | RAG prerequisite: corpus, tsvector baseline, golden set | ✅ done — 230 tests, eval in CI, CI green (run 47295247015) |
| 8 | 12–13 | Chunkers, embeddings, pgvector (if justified), hybrid + rerank, evals CI | ✅ done — 251 tests, faithfulness measured, CI green (ci run 47302777654, evals run 47302777577) |
| 8.1 | — | Retrieval optimisation against targets fixed in advance (not in plan v2, ADR-044) | ✅ done; judge checked by hand (0.875 agreement, no false passes) |
| 9 | 14–15 | Next.js analyst dashboard | ✅ done — Playwright flow recorded (3 passed); Vercel deferred |
| 9.1 | — | Evidence hygiene and fixes (ADR-046, ADR-049, ADR-050) | 🟡 done except Supabase key rotation (user); clean re-measure done 2026-12-09 (5 of 5 isolated) |
| 11 | — | Fraud signals: device / IP / email / card identifiers, entity links (ADR-047) | ✅ done — benchmark 2026-12-09 (4 of 5 with device IDs); shared-IP scenario not built |
| 12 | — | ML evaluation and governance: calibration, cohorts, challenger, shadow scoring (ADR-048) | ✅ done — LightGBM in shadow (live PR-AUC 0.8963 vs 0.6388), hot activation, benchmarks recorded |
| 13 | — | Outcomes feedback: disputes, chargebacks, delayed labels (ADR-051) | ✅ done 2026-12-09 — label-based recall 30.6 % against 82.6 % true (friendly fraud) |
| 14 | — | Analyst console v2 ([DESIGN.md](DESIGN.md), ADR-052) | ✅ done 2026-12-10 — Playwright flows, 45 screenshots at 3 sizes |
| 15 | — | Reliability: contract tests, webhook delivery log and redelivery endpoint, drills (ADR-053) | ✅ done 2026-12-10 — hot path with investigators narrowed, not closed |
| 16 | — | Credibility: real-data evaluation, tree model serving, monitoring under label noise, real LLM runs, capacity (ADR-054) | ✅ done 2026-12-14 — real data PR-AUC 0.10; LightGBM fails the latency gate, stays shadow; user labels pending |
| 10 | 16 | EC2 + compose.prod + Caddy, Supabase prod, SSM, demo | ⬜ runs last (ADR-046) |

Milestones 9.1 and 11–16 are not in plan v2. They come from the 2026-12-07 review ([ROADMAP.md](ROADMAP.md)) and run in the order shown, top to bottom. M10 keeps its number and moves to the end.

## M0 — Foundation
Acceptance: `make up && make test` green on a clean clone (`./scripts/dev.ps1 up; ./scripts/dev.ps1 test` on Windows).

- [x] Repo at `C:\Users\SSIPLIT1538\Downloads\guard` (your VS Code workspace; moved from the planned `C:\dev\ledgerguard`, ADR-016), git initialised, `.gitignore`, `.gitattributes`, `.env.example`
- [x] uv workspace, Python 3.12 pinned, `uv.lock`; runtime vs dev dependencies separated
- [x] Core: typed settings, structlog, correlation-ID middleware, OTel export, async engine, declarative base with naming convention
- [x] `/healthz` (liveness) and `/readyz` (Postgres + schema head required; Redis/Redpanda optional)
- [x] Alembic (async env, empty baseline `0001`, round-trip tested)
- [x] docker-compose: postgres/pgvector, redis, redpanda, console, otel-collector, prometheus, grafana with healthchecks, volumes, env config
- [x] Makefile + `scripts/dev.ps1`
- [x] Tests: 13 unit + 1 integration (Testcontainers)
- [x] Ruff, mypy (strict), pytest config; GitHub Actions `ci.yml` (quality + compose smoke jobs)
- [x] Docs: CLAUDE.md, README, PRD, ARCHITECTURE, DATA_MODEL, API_SPEC, TASKS, TESTING, DECISIONS, SECURITY, OBSERVABILITY, FAILURE_MATRIX, BENCHMARK, MODEL_CARD
- [x] Pushed to github.com/ynitin2004/LedgerGuard; CI green: https://github.com/ynitin2004/LedgerGuard/actions/runs/42002451764

## M1 — Transactions API
Acceptance (plan v2): Hypothesis property tests; Testcontainers test where 50 concurrent same-key requests create exactly 1 transaction row and return identical responses; a different body with the same key returns 409.

- [x] Migration `0002`: `api_clients`, `transactions`, `idempotency_records`, `audit_events` (reviewed autogenerate + hand-written grants); upgrade/downgrade round trip tested
- [x] `ledgerguard_app` least-privilege role; API/workers connect as it; audit trail append-only (ADR-017)
- [x] `domain/` (transaction invariants, canonical hashing, API keys) and `application/` (ports, use cases), SQLAlchemy repositories + Unit of Work
- [x] `X-API-Key` auth (SHA-256 at rest); `backend/scripts/create_api_client.py`
- [x] `POST /v1/transactions` with `Idempotency-Key`: replay, 409 on conflict, 24 h TTL, expired key = new
- [x] `GET /v1/transactions/{id}` scoped to the calling client
- [x] Audit event in the same transaction as the business write
- [x] RFC 9457 problem+json for every error, with correlation ID
- [x] Janitor worker: `python -m apps.worker janitor`
- [x] Tests: 50 unit/property + 15 integration/concurrency (65 total, all passing locally)
- [x] CI stack job: create client → POST → replay → 409 against the compose stack
- [x] CI green: https://github.com/ynitin2004/LedgerGuard/actions/runs/42166619870

## M2 — Risk decisioning
Acceptance (plan v2): the replay test reproduces decisions; MODEL_CARD has a measured PR-AUC; k6 locally at 200 RPS with p99 < 100 ms, recorded in BENCHMARK.md.

- [x] Synthetic generator (`ledgerguard/synthetic.py`) with three fraud patterns and legitimate noise; `backend/scripts/seed_history.py`
- [x] Features (`risk/features.py`) shared by serving, training and replay; tenant-scoped history index
- [x] Redis velocity windows with Postgres fallback and rebuild (ADR-023)
- [x] Rules engine + `backend/rules/v1.0.yaml` (7 rules), policy + `backend/policy/v1.0.yaml`, engine with composite `policy_version` (ADR-020)
- [x] LR model v1 trained on synthetic data (JSON artifact, pure-Python scoring); gradient boosting measured and not adopted; `model_registry` + `backend/scripts/register_model.py`
- [x] Migration `0003`: `risk_decisions` (append-only), `model_registry`, index swap (expand → contract), grants
- [x] Decision written with the transaction in one DB transaction; `GET /v1/transactions/{id}/decisions`; `503` without a model; readiness requires the engine
- [x] Rate limiting, fail-open (ADR-025); API-key lookup cache (ADR-024); bounded DB timeouts
- [x] Replay: `backend/scripts/verify_decisions.py` (143,464 / 143,464 matched) + integration and property tests
- [x] MODEL_CARD with measured PR-AUC 0.5358 (policy: decline precision 0.72 / recall 0.41)
- [x] k6 (`grafana/k6:1.7.0`, ADR-010) at 200 RPS: p99 44 / 42 / 59 ms over 3 runs, 0 errors (BENCHMARK.md, ADR-022)
- [x] Tests: 111 passing locally (+1 ML test that runs in CI); CI registers the model, checks a decision and replays
- [x] CI green: https://github.com/ynitin2004/LedgerGuard/actions/runs/43839427935

## M3 — Event backbone
Acceptance (plan v2): kill the publisher mid-batch under load, then no lost events and duplicates deduped (a test asserts counts); consumer lag metric visible.

- [x] Migration `0004`: `outbox_events` (partial unpublished index), `consumer_inbox`, grants
- [x] Hot path writes `transaction.evaluated` v1 to the outbox in the payment's transaction
- [x] Versioned event schemas + envelope; retry/DLQ routing with full-jitter backoff (pure, unit-tested)
- [x] Outbox publisher (SKIP LOCKED, idempotent producer, parallel-safe) as worker role + container
- [x] Consumer runner: inbox dedup, **batch inbox** (one transaction per batch), retry topic with per-consumer targeting, DLQ, replay CLI, 10 s failover
- [x] Feature-updater consumer (reliable Redis windows, ADR-031)
- [x] Metrics: `consumer_lag`, `outbox_backlog`, `outbox_oldest_age_seconds`; `reconcile` command
- [x] Acceptance test on real Redpanda (kill mid-batch under load; counts asserted) + DLQ/replay test; `test-linux` runner (ADR-033)
- [x] Chaos drill on the real stack (publisher + consumer SIGKILL under 200 RPS): reconciled exactly; drain 754 events/s (1 replica) → 1,419 (3 replicas)
- [x] Hot-path benchmark with outbox: p50 12.8–13.0 / p93 22.1–22.3 / p97 30.8–32.8 / p99 51.8–56.1 ms at 200 RPS
- [x] CI stack job runs both workers and reconciles
- [x] CI green: https://github.com/ynitin2004/LedgerGuard/actions/runs/43857220697

## M4 — AI investigator
Acceptance (plan v2): invalid or fabricated evidence IDs rejected in tests (mock LLM); LLM timeout leaves the transaction untouched; the `needs_review` path works.

- [x] Evidence gatherer (SQL): rule hits `<risk_decision_id>:<RULE>`, scores, features, prior payments (24 h), merchant stats (hashed)
- [x] Migration `0005`: `investigation_cases` (one per review/decline payment), `llm_usage` (budget ledger), grants (no UPDATE on decisions)
- [x] `investigator` worker role: `CaseOpener` (inbox consumer) + `CaseSummarizer` loop with leases; `investigate-once`, `case`, `llm-spend` roles; compose service (mock by default)
- [x] OpenAI client (`gpt-5.4-nano`, strict JSON schema, timeouts, max 2 attempts) + mock client; AgentRouter rejected (ADR-035)
- [x] Budget: $2 all-time + $0.25/day caps, reserved under an advisory lock before each call; billed errors recorded at real cost
- [x] Output schema + evidence-ID validator; prompt-injection stance (ADR-036)
- [x] Tests (mock LLM): fabricated IDs rejected, timeout leaves payment untouched, budget + daily caps block calls, billed errors costed, lease reclaim, idempotent cases
- [x] Real demo (`scripts/demo_investigation.py --real`): 2 cases summarised correctly at ≈ $0.0005 each; LLM spend for M4 **$0.005012** (docs/LLM_COSTS.md)
- [x] Backend moved under `backend/` + docs/CODEBASE_MAP.md (ADR-034)
- [x] CI green: https://github.com/ynitin2004/LedgerGuard/actions/runs/47098088173

## M5 — Analyst API and webhooks
Acceptance (plan v2): negative auth tests (wrong role, wrong tenant); webhook retry schedule asserted; audit rows for every action.

- [x] Supabase JWT verifier (JWKS ES256/RS256 or HS256 dev secret; iss/aud/exp; role + tenant from `app_metadata`) + `scripts/mint_dev_jwt.py` (ADR-038)
- [x] `/v1/investigations` list (filters, keyset cursor pagination), get (evidence, summary, actions, current decision), actions (assign / approve / decline / escalate / note), tenant-scoped
- [x] Case state machine in the domain; invalid transitions → 409; `case_actions` append-only; audit row for every action
- [x] Analyst overrides append a `risk_decisions` row + `transaction.decision_overridden` outbox event
- [x] Webhooks: `/v1/webhook-endpoints` register/list/disable, derived HMAC secrets, SSRF guard, `webhook-sender` worker (fan-out consumer + sender), retry schedule 10 s / 1 min / 5 min / 30 min → dead, delivery log, `scripts/webhook_receiver.py` (ADR-037)
- [x] Admin: `/v1/admin/api-clients` (create, list, revoke), `/v1/admin/models` (list, activate) with column-level grants
- [x] Request size limit (413), CORS allowlist (blueprint gaps)
- [x] Tests: 196 passing on Windows and Linux (wrong role/tenant, forged/expired/alg-none tokens, pagination, state machine, overrides, every action audited, SSRF, signature, retry schedule, admin)
- [x] Benchmark rerun (hot path gained middleware): 200 RPS, p50 12.2–12.9 / p93 19.2–26.4 / p97 26.0–39.2 / p99 44.6–62.8 ms, 0 errors
- [x] Packaging fix: `httpx` declared at runtime; CI imports every entrypoint in the production image
- [x] LLM spend in M5: $0.00 (cumulative $0.005165)
- [x] CI green: https://github.com/ynitin2004/LedgerGuard/actions/runs/47102768809

## M6 — Prove it, then tag v0.1.0 (done 2026-12-04)
Acceptance (plan v2): every FAILURE_MATRIX row has a passing test or scripted demo; dashboards screenshot in README; **tag v0.1.0 = MVP**.

Original plan scope:
- [x] FAILURE_MATRIX: every row has a test or a scripted demo. New tests: stalled query and exhausted pool (F4d), connection killed mid-request and idle connections killed (F12), dependency outage pauses consumers (F8c), Redis breaker; chaos drill committed (`scripts/chaos.py`, `make chaos`): Redis down, publisher and consumer SIGKILL, DB connections terminated, 2 s table stall, all under 200 RPS, then strict reconcile
- [x] k6 suite: `hot`, `mixed` (writes + merchant reads + analyst queue), `soak` (100 RPS, 10 min), chaos, scale; every run reports p50 / p93 / p97 / p99
- [x] OTel stage spans + `decision_stage_duration`, `decisions_total` and more counters; Jaeger as the trace backend; 10 % trace sampling (ADR-039)
- [x] Grafana dashboard (provisioned) and Prometheus recording rules + alerts (rate-limit fail-open, Redis fallback, p99, lag, outbox age, DLQ, dead webhooks, LLM spend)
- [x] Dependency audit: `pip-audit` CI job over `uv.lock` (0 known vulnerabilities) + Dependabot (uv, GitHub Actions, Docker)

Scaling additions (user request 2026-11-16; decided with measurements, DECISIONS.md):
- [x] PgBouncer (transaction pooling) + replica-count load test: the connection wall (3.2 % / 39 % errors at 450 / 600 RPS) and the fix (0 errors, 41 server connections) (ADR-026, **accepted**)
- [x] 10× data volume (1.06 M rows = 11.3× the M2 benchmark): hot path unchanged, so partitioning is **deferred**; retention for published outbox and inbox rows instead (migration 0007, janitor) (ADR-027)
- [x] Mixed read/write benchmark: reads are cheap and the primary has headroom, so read replicas are **deferred** with a trigger (ADR-028)
- [x] Autoscaling signals (recording rules + alerts) and a scale-out drill: 1 → 2 API replicas at 350 RPS, p99 5.2 s → 215 ms; partition count kept at 6 (ADR-029, **accepted**)
- [x] Single-primary limits recorded (the API saturates first on one host), sharding trigger and key `client_id`; multi-region out of scope (ADR-030)

Found and fixed by the chaos drill and the benchmarks:
- [x] Redis outage cost ~200 ms per request (unbounded DNS lookups): circuit breaker with a single half-open probe (chaos p99 2.06 s → 0.47 s; Redis-outage window p99 ≈ 60 ms)
- [x] A 20 s Redis outage dead-lettered healthy events: consumers now pause on `DependencyUnavailableError` (0 dead-lettered)
- [x] Database trouble returned 500: now 503 `database-unavailable` + `Retry-After`
- [x] DB outages (`too many clients` in the 3-replica test) dead-lettered 280 events: one shared classifier makes consumers pause on them too; all DLQ events replayed and reconciled
- [x] A slow Redis probe could still hold a request: the breaker bounds the whole call (2 × socket timeout)
- [x] Final chaos run (DB ~890 k outbox rows): 892,881 events reconciled, 0 new DLQ; 33 of 35,837 requests got a retry-safe 503 during the 2 s table lock (p99 2.1 s, attributed in BENCHMARK.md)
- [x] Exporting every span cost 15–25 ms of p99: 10 % head sampling
- [x] `LG_JWT_SECRET`: blank = unset, < 32 characters refused
- [x] A flaky Hypothesis property (`{"": "0, "}`) in the canonical-JSON test fixed
- [x] LLM spend in M6: $0.00 (cumulative $0.005165)
- [x] CI green (run 47271178088), tagged `v0.1.0`

## M7 — RAG prerequisite (done 2026-12-04)
Acceptance (plan v2): BENCHMARK shows tsvector baseline numbers → ADR "pgvector justified / not" based on data.

- [x] Synthetic policy corpus 1.0: 30 handbook sections, 20 glossary entries (every reason code), 300 seeded case notes over 10 scenarios (`backend/corpus/`, `rag/corpus.py`); `documents` table with a generated weighted `tsvector` + GIN (migration 0008, app role read-only); idempotent `ingest-corpus`
- [x] Baseline retrieval with Postgres `tsvector`: `and` (websearch) and `or` (same lexemes, any term) variants, `ts_rank_cd`
- [x] Golden set v1 (60 questions, written before the first run) + eval runner (`eval-retrieval`): `or` recall@6 **0.800**, hit@6 0.933, MRR 0.812; `and` 0.142; search p50/p93/p97/p99 in BENCHMARK.md
- [x] ADR-040: decision rule fixed before measuring → **pgvector not justified** (5 of 22 misses are vocabulary mismatches; 20 of 22 are wrong-kind ranking → M8 reranker / intent)
- [x] Tests: 15 unit (corpus, golden set, metrics) + 5 integration (sync, search, app-role grants); CI ingests twice and runs the eval
- [x] LLM spend in M7: $0.00 (cumulative $0.005165)
- [x] CI green (run 47295247015)

## M8 — Retrieval (done 2026-12-04)
Acceptance (plan v2): chunker comparison table; recall@6 improvement vs baseline recorded; CI fails on a > 3-point regression; faithfulness + unsupported-claim rate measured.

- [x] Chunkers: none / fixed / recursive / semantic behind one `Chunker` interface (`rag/chunking.py`). `chunks` table (migration 0009, app role read-only, cascades with its document)
- [x] Embeddings: local fastembed `bge-small-en-v1.5` everywhere (ADR-042, a deviation from "AgentRouter" approved by the user). pgvector not used (ADR-040); exact cosine runs in memory
- [x] Hybrid retrieval (RRF k=60) + cross-encoder rerank over the top 20 (`application/retrieval.py`). 16-configuration comparison table in BENCHMARK.md. **Selected recursive/hybrid_rerank: held-out recall@6 0.817 vs 0.772 for M7 (+4.5 points); all 60: 0.853 vs 0.800**
- [x] Investigator cites chunk IDs: the top 2 handbook chunks for the fired rules become `kb:<chunk_id>` evidence (prompt `inv-v4`, lexical at case-open, ADR-043)
- [x] `evals.yml` CI gate (fails if recall@6 drops > 3 points below `evals/baseline.json`); `rag-ingest` worker role (`ingest-corpus` calls it). CI stack smoke test ingests lexically
- [x] Faithfulness measured with real calls (gpt-5.4-nano, held-out 30): **0.941** for the selected pipeline (unsupported-claim rate 0.059), 0.987 for none/lexical; 0 citations outside the retrieved set
- [x] Tests: 13 unit (chunkers, RRF, dense index, faithfulness metrics, mock schemas, kb evidence) + 8 integration (chunk sync, 4 retrievers as the app role, kind filter, grants, cascade, ledgered eval calls, kb citations in cases); 251 total pass
- [x] LLM spend in M8: **$0.038507** (cumulative $0.043673 of $2.00)
- [x] CI green (ci run 47302777654, evals run 47302777577)

## M8.1 — Retrieval optimisation (done 2026-12-04, ADR-044; judge checked by hand 2026-12-09)
Provisional targets on Golden v2 (all 60): recall@6 ≥ 0.85, MRR ≥ 0.93, hit@6 ≥ 0.97, faithfulness ≥ 0.97, p99 retrieval ≤ 300 ms (warm, Linux container, 4 CPUs). Tuning uses Golden v1 only. Extra LLM budget: ≤ $0.30.

- [x] Golden v2: 60 questions by a separate agent (corpus only), hashed (`dcdc44c7…`) and committed before any pipeline change; pinned by a unit test
- [x] Frozen M8 pipeline on v2 (first of the two v2 runs): recall@6 0.914, hit@6 0.967, MRR 0.901. M8 latency re-measured in the 4-CPU container: p99 3,499 ms (ONNX threads oversubscribed the CPU quota)
- [x] Stage profiling (embed / lexical / dense / fuse / rerank) in `Retriever.search`; cold start reported separately; retrieval image `infra/rag/Dockerfile`, compose `rag-bench`
- [x] Weighted title field for chunk lexical search (migration 0010): v1 recall 0.853 → 0.867, MRR 0.939 → 0.942, misses 17 → 15; policy +4.0, past cases −1.0 (within guard). Gate baseline 0.8667
- [x] Soft, confidence-aware routing by document kind (`rag/routing.py`; tuned on v1: temperature 0.02, threshold 0.8, boost 2): v1 recall 0.867 → 0.881, MRR 0.942 → 0.958, no category worse. Gate baseline 0.8806
- [x] Reranker optimisation within the quality guard: 2 ONNX threads, 15 candidates, int8 MiniLM-L-6 → container p99 **173 ms** (v1 recall 0.853, MRR 0.939). Rejected: int8 at 20 candidates (past-case MRR −3.1), 10 and 12 candidates (definitions −9.1 / −4.5). Already one batch; truncation not needed (chunks ≤ 80 words)
- [x] Long-running internal retrieval service (`apps/rag_service`, compose `rag`, 127.0.0.1:8002 only): warm over HTTP p50 139 / p93 164 / p97 175 / p99 192 ms (600 requests, v1); cold start: in-service start-up (models + index + warm-up search) ≈ 0.86 s, container start to healthy ≈ 3.3 s (upper bound)
- [x] Parent documents as answer context (small-to-big), extractive prompt `rag-answer-v2`, gpt-5.4-mini as judge (price checked first: $0.75 / $4.50 per 1M tokens). v1 dev, same judge: faithfulness 0.901 → 0.986
- [x] Human review of 40 judged claims (labelled by the user, verdicts hidden): agreement **0.875**, judge yes / human no **0**, all 16 final-run claims agree (BENCHMARK.md)
- [x] Final candidate on v2 (second and last v2 run, frozen at `ad0bcd7`): recall@6 **0.942**, MRR **0.930**, hit@6 0.967 (target 0.97 **not met**, 58 of 60), p99 **195 ms** over HTTP, faithfulness **1.000** (143 claims, as reported by the judge). M8.1 LLM spend **$0.139410** (cumulative $0.183083)

## M9 — Analyst dashboard (done 2026-12-07, ADR-045; Vercel deferred)
Acceptance (plan v2): analyst end-to-end flow recorded in a demo video.

- [x] Design agreed: Next.js server-side BFF, hosted Supabase Auth for login only, API verifies the same JWKS (ADR-045)
- [x] Auth and data layer: `proxy.ts` session refresh, `getClaims()` check on every page and action, server-only typed API client, server actions for login and case actions
- [x] `scripts/seed_dashboard_users.py` (analysts in tenants A and B, plus an admin; role and tenant in `app_metadata`); `scripts/demo_payments.py` (risky payments through the real pipeline)
- [x] UI built by the frontend agent under the user's Frontend Development Standards: Tailwind 4 + shadcn/ui, IBM Plex, one teal accent, AI summary in a dashed 'advisory' frame. Includes login, case queue (filters, cursor pages), case view (citations jump to evidence), actions with confirm dialogs. 29 screenshots at 1440/834/390 px in `backend/apps/web/e2e/screenshots/`
- [x] Playwright end-to-end flow with video (`e2e/analyst-flow.spec.ts`): 3 passed on the production build and on `next dev`. Covers login guard, assign → note → approve, a stale tab's approve gets a 409, sign out, and tenant B sees no data. Videos in `docs/demo/m9/`; the database trail was checked with `scripts/show_case_trail.py`
- [x] CI: `ci.yml` job `web` (npm ci, lint, tsc, build, npm audit); Dependabot watches npm
- [x] [docs/M9_WALKTHROUGH.md](M9_WALKTHROUGH.md), M9 summary and LinkedIn post (`docs/updates/`)
- [ ] ~~Deployed to Vercel~~ deferred by the user (2026-12-07)

## M9.1 — Evidence hygiene and fixes (ADR-046, ADR-049, ADR-050; done except the items marked open)
Provisional targets: the three defects below each have a test that fails before the fix and passes after; `verify-decisions` passes on the current database with analyst overrides present; the hot path is re-measured at 200 RPS (p50 / p93 / p97 / p99, commit and configuration recorded); the human review is scored; no dev secret from `.env.example` is accepted when `LG_ENV=production`. LLM spend: $0 expected.

Docs:
- [x] Docs reconciled with the code (2026-12-07): status table, README, ADR index 001–048, ARCHITECTURE banners and diagram, API_SPEC, DATA_MODEL, SECURITY, FAILURE_MATRIX, TESTING, MODEL_CARD, LLM_COSTS, CODEBASE_MAP, PRD
- [x] [ROADMAP.md](ROADMAP.md) (the external review, checked against the repository) and [DESIGN.md](DESIGN.md) (console direction); ADR-046, ADR-047, ADR-048

Defects (found by reading the code on 2026-12-07; each reproduced by a failing test, then fixed):
- [x] The summariser can overwrite an analyst's decision (fixed, ADR-049; `test_an_analyst_action_during_summarising_is_not_overwritten`): `finish()` has no status condition, and approve / decline / escalate are allowed while a case is `summarizing`
- [x] `verify-decisions` fails once any analyst override exists (fixed, ADR-049; `tests/unit/test_replay_overrides.py`): override rows (`policy_version` ending `+analyst_override`) are replayed and can never match
- [x] A disabled webhook endpoint still receives its pending retries (fixed, ADR-049; `test_a_disabled_endpoint_gets_no_more_retries`): `lease_due` ignores the endpoint's status

Hardening:
- [x] When `LG_ENV=production`, refuse the dev values of `LG_JWT_SECRET` and `LG_WEBHOOK_MASTER_KEY` from `.env.example`, and refuse `webhook_allow_insecure` set to true (it is off by default)
- [x] JWKS fetch off the event loop (`JwtVerifier.verify_async`; `test_a_slow_jwks_fetch_does_not_block_the_event_loop`) (`JwtVerifier.verify` blocks on a cache miss)
- [x] Cross-tenant tests for `GET /v1/transactions/{id}/decisions` and for webhook endpoint list and delete (`test_merchants_cannot_reach_each_others_decisions_or_endpoints`)
- [x] Operator command to redeliver a `dead` webhook (FAILURE_MATRIX F11): `dev.ps1 webhook-redeliver -DeliveryId <id>|all`

Evidence:
- [x] Re-run `verify-decisions` on the current database: 1,037,781 decisions, 17 of them overrides, 0 mismatches (BENCHMARK.md M9.1)
- [x] Re-run the hot-path benchmark and record commit, hardware and configuration next to the result (BENCHMARK.md M9.1): **p99 < 100 ms met in 1 of 3 isolated runs** (M6: 3 of 3); the tail is in Postgres writes
- [x] Find the cause (ADR-050): Postgres on stock memory/WAL settings for a 4 GB database (backend writes, forced checkpoints, maintenance during runs) → sized in `docker-compose.yml`, **target met in 5 of 5 runs** (4 of 5 before); worker lease, budget sums and merchant baseline indexed (migration 0011, `test_worker_query_plans.py`); `/dev/shm` raised (FAILURE_MATRIX D4)
- [x] Delete the 524,830 load-test payments of 2026-12-08 with their dependent rows (user's OK; database 7.9 → 3.75 GB)
- [x] Clean final re-measure of both conditions at `532f241` (2026-12-09, BENCHMARK.md): isolated **5 of 5 runs met** (p99 37.9–84.7 ms); with the investigators 0 of 3 (p99 120 ms to 1.88 s), the M15 item of ADR-050
- [x] Console work built after the M9 commit, committed and documented (2026-12-07): `GET /v1/overview`, `GET /v1/risk/config`, pages Overview and Rules, the public landing page, `e2e/console-pages.spec.ts`, `screenshots.spec.ts`, `landing-assets.spec.ts`; update M9_WALKTHROUGH and the TESTING inventory with their results

The user's tasks:
- [x] Label the 40 claims in `backend/evals/human_review/m81-claims.csv`, then `scripts/sample_claims_for_review.py score`: **0.875** (ADR-044, BENCHMARK.md; closes M8.1)
- [ ] Rotate the Supabase secret key (it was pasted in chat during M9 setup) and turn off public sign-up in the Supabase dashboard
- [x] One-time machine setup in CLAUDE.md: confirmed 2026-12-09 that this is still the first PC; the section stays for the next machine

## M11 — Fraud signals (done 2026-12-09, ADR-047; shared-IP scenario not built, device_link dashboard grouping moved to M14; design agreed 2026-12-09)
Provisional targets: one shared-device scenario works end to end (payment → features → rule or model → case evidence) before a second scenario is added; the model is compared with and without the new feature family on the same split; no link crosses a tenant (tests); hot path stays p99 < 100 ms at 200 RPS. The design is agreed in chat before any code.

- [x] API: optional synthetic identifiers on `POST /v1/transactions` (`device_id`, `ip_address`, `email_sha256`, `card_fingerprint`); old clients keep working, their request hash and response unchanged (`test_payment_identifiers.py`, unit and integration)
- [x] Migration 0012: four nullable identifier columns on `transactions`, CHECK on `email_sha256` (instant: the column is new and all NULL), partial covering device index built CONCURRENTLY; no new grant needed (table-level)
- [x] Synthetic generator: `device_ring` scenario behind `SyntheticConfig(devices=True)` with household sharing as noise and 20% of customers without a device; the default output is unchanged, so `lr-v1` still reproduces (`test_device_features.py`)
- [ ] Shared-IP scenario: **not built in M11.** It was conditional on the device scenario landing, and M11 was closed on the user's request (2026-12-09) before it; IP, email and card columns stay stored and unused (ADR-047)
- [x] Dashboard (done in M14): `device_link` evidence renders under "Other" with `other_customers` as raw JSON; give it its own group, and use `/related` for the connection graph
- [x] Features in the one shared function: 5 device features, one tenant-scoped indexed query on the hot path only when a device is sent (`test_device_signals.py`: plan uses the partial device index)
- [x] Rules 1.1 (`SHARED_DEVICE >= 4`, `DEVICE_FAIL_BURST >= 5`) shipped as the default; thresholds stay 1.0
- [x] `lr-v2` trained with and without the device family on the same split: PR-AUC 0.8658 against 0.6713, adopted under ADR-005 (MODEL_CARD.md); `register-model` activates it
- [x] Tenant-scoped link queries in Postgres (two hops: customer → devices → customers, indexed) and `GET /v1/investigations/{id}/related` for analysts (`test_device_cases.py`, plan test with realistic data)
- [x] Case evidence carries a `device_link` item, `<risk_decision_id>:DEVICE`, that the investigator can cite
- [x] Tests: device features, generator, rules 1.1, a pre-M11 snapshot replaying under 1.0, the same device in two tenants never linking
- [x] `verify-decisions` on the stack: 1,109,912 decisions, 0 mismatches, 180 of them made by the API with `rules@1.1+model@v2` (MODEL_CARD.md, Versioning)
- [x] Benchmarks (2026-12-09, BENCHMARK.md): hot path at 200 RPS with device IDs (`LOAD_DEVICES`) **4 of 5 runs met** (p99 66.6–124.3 ms; the miss overlapped an auto-ANALYZE), device query p50 0.8–0.9 ms; related graph (`load/related.js`) at 200 requests/s p99 8.7–12.0 ms

## M12 — ML evaluation and governance (done 2026-12-09, ADR-048; design agreed 2026-12-09: review capacity 2%, LightGBM in the ML container only, shadow scoring in a worker, hot activation and rollback)
Provisional targets: every number below is produced by a repository script and recorded in MODEL_CARD.md; a challenger is adopted only under ADR-005 (PR-AUC gain ≥ 0.05) and otherwise the result is recorded as "not adopted"; shadow scoring changes no decision (test).

- [x] Evaluation protocol fixed in ADR-048 before any challenger ran; `scripts/evaluate_models.py` (`make`/`dev.ps1 evaluate-models`), deterministic (two runs byte-identical)
- [x] Customer-disjoint temporal split next to the current one (rings kept whole); both reported over 5 seeds
- [x] Calibration: Brier score, reliability table and plot (`docs/m12/reliability.svg`); isotonic calibration tried and not used (it lost the threshold test)
- [x] PR curves; cohort metrics by fraud pattern, amount band, new and returning customers, with and without a device
- [x] Threshold search (capacity 2% of legitimate payments flagged, declines no higher than 1.0, maximise fraud amount): `policy/v1.1.yaml` (review 0.125), now the default
- [x] LightGBM challenger in the ML container; report committed: PR-AUC 0.9729 vs 0.8413, gain CI 0.1092–0.1559, adopted for shadow scoring
- [x] Challenger as an artifact the API can score without LightGBM: `scripts/train_challenger.py` (`make`/`dev.ps1 train-challenger`) exports `models/lgbm-v3.json` (300 trees, pure-Python scorer `risk/tree_model.py`); parity with `predict_proba` 4.4e-16; PR-AUC 0.9681 vs lr-v2's 0.8658 on lr-v2's own held-out window
- [x] Registry for shadow scoring (migration 0013): one shadow model, `shadow_scores` (append-only), `activated_at`; a tree model can be registered (`register_model.py --shadow`, in `register-model`) but activating it is refused (409 on the admin endpoint)
- [x] Shadow scoring: `shadow-scorer` worker (inbox, compose service) scores each decision's stored snapshot with the shadow model into `shadow_scores`; started by `workers-up`/`bench-up` and checked by `reconcile` like `feature-updater`; tests: every decision gets the score the tree gives its snapshot (batch path), duplicates are skipped, and identical payments get identical decisions with and without a shadow model. Events processed without a shadow model (including up to 30 s after one is registered) are never scored later. Ran on the local stack on 2026-12-09 (MODEL_CARD live comparison, BENCHMARK); the Kafka path is the shared `ConsumerRunner`, and CI's reconcile step runs it
- [x] Shadow vs active comparison on live decisions (`drive_shadow_traffic.py`, `compare_shadow.py`; MODEL_CARD): 17,597 labelled payments on unseen seed 12, PR-AUC 0.6388 active vs 0.8963 shadow; time compression inflates the velocity flags (caveat recorded)
- [x] `reconcile` checks set inclusion (every published event in each consumer's inbox), not equal counts: the janitor's outbox purge made counts meaningless on a long-lived stack
- [x] Activation that every API process picks up without a restart (within `LG_MODEL_REFRESH_S`, default 5 s); rollback to the previous version (`POST /v1/admin/models/rollback`, `dev.ps1 rollback-model`); both audited with the replaced version; test: two API processes on one database both switch and roll back
- [x] Benchmarks (2026-12-09, BENCHMARK.md): shadow-scorer and model watcher cost nothing measurable on the hot path (p99 71.8/45.9/37.9 ms on, 76.1/41.1/37.4 off); a v1 activation and rollback in the middle of a 200 RPS run: 0 errors, p99 70.8 ms, every API worker switched within about 6 s
- [x] ADR-021 updated: numpy, scikit-learn, LightGBM and confluent-kafka load natively on the primary PC since 2026-12-09

## M13 — Outcomes feedback (done 2026-12-09, ADR-051; design agreed 2026-12-09: merchant endpoint plus simulator, analyst labels kept out of training by default, matured unlabelled payments counted as legitimate)
Provisional targets: a training set built at time T contains no label that became available after T (test); model metrics over time come only from arrived labels. The design and its ADR are agreed first.

- [x] ADR-051; `domain/labels.py`: implied labels, analyst labels, the label as of a time (unit and Hypothesis tests: later labels never change the label as of a cut-off)
- [x] `labels` table (migration 0014), append-only for the app role, CHECKs tie the label to the kind; `POST /v1/outcomes` (idempotent, server-set `available_at`, reference unique per merchant; `test_outcomes.py`)

- [x] Outcome events: simulated chargebacks (true and friendly fraud), confirmed frauds and refunds with realistic delays (`synthetic_outcomes.py`; `scripts/simulate_outcomes.py`: `history` backfills a new client, `live` posts through `POST /v1/outcomes` on a scaled clock). The simulator emits no `dispute_opened` or `confirmed_legit`; both are accepted from merchants (`test_outcomes.py`). Simulator and metrics: `test_model_monitoring.py`, `test_model_metrics.py`
- [x] Analyst dispositions recorded as one label source (they are not ground truth): approve and decline append an `analyst_disposition` label in the override's transaction (`test_analyst_api.py`)
- [x] Dataset builder that takes a cut-off time; leakage test: `risk/dataset.py` `build_dataset` (21-day maturity, unlabelled matured rows counted as assumed legit) shares one feature walk with the synthetic `build_rows`; `application/datasets.py` `load_dataset` reads one client's payments and labels (`test_dataset_cut.py`, `test_outcomes.py`)
- [x] Metrics over time (precision, recall at the decline threshold) with a fixed rule for "degraded": `scripts/model_metrics.py` per week for the active and shadow model, appended to `model_metric_snapshots` (migration 0015), `GET /v1/admin/model-metrics`; run on 120 days of simulated history (MODEL_CARD): friendly-fraud labels make label-based recall far lower than the truth, and the rule flags one week only against the truth

## M14 — Analyst console v2 (done 2026-12-10, ADR-052; design agreed 2026-12-10: analyst directory from verified tokens, stored due time 4 h / 24 h, escalated cases closed only by the assignee or an admin, analyst-readable Models endpoint, no SSE, Recharts and React Flow)
Provisional targets: the four reference layouts in [DESIGN.md](DESIGN.md) with the dark palette kept; no screen shows a value the backend does not produce; Playwright flows and screenshots at 1440 / 834 / 390 px. Built by the frontend agent.

- [x] Backend (ADR-052, migration 0016, `test_console_v2.py`, `test_case_duties.py`): queue items carry `score`, `current_decision`, `due_at`, `customer_token`, `payment_at`, filter `current_decision` (stored `resolution`: the "approve" tab 0.1 ms over 378k local cases); overview `previous` window; `analysts` directory and `GET /v1/analysts`, assignee validated (422); escalated cases reassigned only by an admin and closed only by the assignee or an admin (403); `GET /v1/models` for analysts, scoped to the tenant's clients

- [x] Sidebar shell with status counts (drawer below `lg`); queue tabs including "Approved after review"; score bar and band (from the served thresholds) per row; due and overdue badges
- [x] Analysis panel beside the queue (from `xl`, fetched only when shown); header actions and status pill on the case page; merged activity feed with comment box; `device_link` evidence in its own group
- [x] "Related" tab: timeline plus connection graph (React Flow, fixed radial layout) with a Graph / Table switch
- [x] Models page: held-out tiles (labelled training-time, F1 computed), challenger against champion, weekly metrics with the degraded marker and the partial last week marked, a call-out from a fixed template on the latest complete week with a labelled fraud (it says so when that is not the latest complete week). The reliability plot stays in MODEL_CARD (its data is not served)
- [x] Assignee picker (tenant's analysts; escalation rules shown in the UI) and due-time badge
- [x] Clean-up listed in DESIGN.md (one shared error component, type-scale tokens, unused `badge` and `dark:` classes removed, stale screenshots removed); the landing page, outside the console, keeps two `text-[0.8125rem]` and one `rounded-[5px]`
- [x] Playwright: `analyst-flow` (queue, triage, stale 409, escalation then admin assignment, tenant isolation; mobile tabs in view and no analysis fetch at 390 px) and `console-pages` (Models tiles, empty state, partial week never quoted); 45 screenshots at 1440 / 834 / 390

## M15 — Reliability (done 2026-12-10, ADR-053; design agreed 2026-12-10)
Provisional targets: every released `(event type, version)` has a contract test; a dead webhook delivery can be listed and redelivered through the API; the benchmark regression check compares against the M9.1 numbers.

- [x] `backend/tests/contract/`: consumers accept every released schema version (planned in M3, never built). Each released `(type, version)` has a frozen shape and an example in `tests/contract/released/`; a changed released model fails `test_schemas.py`; all four worker consumers handle every example through the inbox, and the app's real outbox events parse as their released version with exactly the example's fields (`test_consumers.py`)
- [x] Webhook delivery log and redelivery endpoint for merchants: `GET /v1/webhook-endpoints/{id}/deliveries` (newest first, keyset cursor, status filter, no payload) and `POST …/deliveries/{delivery_id}/redeliver` (latest attempt of a dead delivery on an active endpoint only, never twice, audited); migration 0017 adds the two log indexes CONCURRENTLY (`test_webhook_delivery_log.py`, plans in `test_worker_query_plans.py`)
- [x] Failure drills extended to the M11–M13 consumers; FAILURE_MATRIX rows F14–F18. F15–F18 verified by tests (`test_failures_m15.py`, `test_model_metrics.py`); F14 by the chaos drill (2026-12-10): shadow-scorer SIGKILLed under 200 RPS, reconciled, 0 decisions without a shadow score, 0 dead-lettered
- [x] Verifier findings on the first two M15 commits, fixed: the frozen schema shape now keeps every constraint (enum, pattern, lengths, `$defs`); a crafted delivery cursor is 400, not 500; redelivery checks "latest" before inserting; 0017 has no IF NOT EXISTS. The plan tests now EXPLAIN the **generic** plan a cached prepared statement gets; that found two M9.1 queries (case lease, LLM spend sum) that lost their partial indexes under it. Their constant predicates are now SQL literals, and so is the delivery-log status
- [x] Benchmark regression script: `scripts/bench_regression.py` (`dev.ps1 bench-check -Runs ...`, `make bench-check RUNS=...`) reads 3+ k6 summaries, reports p50/p93/p97/p99, errors and drops, and compares with `load/benchmarks/baseline.json`, built by the same script from the M9.1 clean re-measure (M12 runs iso1–3, median p99 45.9 ms). Rule fixed beforehand: fail on any failed request or dropped iteration, or a median p99 more than 25 % above the baseline or above 100 ms (`test_bench_regression.py`). **Finding:** on the committed runs of the same commit, iso4–5 + dev1 (20 minutes later, more history) already fail the 25 % rule (median p99 74.5 ms vs limit 57.3 ms)
- [x] Hot path with the investigators on the same host (ADR-050, ADR-053): `LOAD_CUSTOMERS` reaches k6 and a 20,000-customer client gives a realistic profile (flag rate 13 % rising to 48 % over a session); optional `LG_INVESTIGATOR_CPUS` cap (default off). Realistic load: uncapped 1 of 3 and 0 of 3 runs under 100 ms, capped at 1 CPU 3 of 3 (confounded by flag-rate drift); stress load capped: 0 of 3, no drops in the measured runs (p99 147–222 ms) at the cost of a case backlog, but its warm-up (first minute after switching clients) failed 7.5 % of requests, p99 7.35 s. Narrowed, not closed: the target holds with the investigators capped or on separate resources (M10)
- [x] **Decided 2026-12-14 (ADR-054 §5): the baseline is re-measured in the same session as each candidate.** The agreed regression rule (25 % over the M12 iso1–3 median) flags unchanged code (M12 iso4–5 + dev1; M15 iso1–3 at p99 66.5–88.7 ms, target 3 of 3). Keep it, widen the tolerance, or re-measure the baseline in the same session as each candidate (ADR-053)

## M16 — Credibility work (done 2026-12-14, ADR-054; not in plan v2 or the roadmap, approved by the user on 2026-12-14)
Provisional targets: every protocol is in ADR-054 before its first measurement; every number comes from a repository script; a result that disappoints is recorded as it is. No new spend except LLM calls inside the existing caps (estimate $0.21).

Serve the stronger model (ADR-054 §1):
- [x] Thresholds paired with a model (`policy/by-model.yaml`, `policy/v1.2.yaml`), read on every model swap; test: switch and rollback each serve the paired thresholds (`test_risk_engine_provider.py`, gate 4)
- [x] Threshold search for `lgbm-v3` under the ADR-048 protocol (`scripts/search_thresholds.py`, 2026-12-14): **gate 1 failed.** No threshold pair meets both constraints; with thresholds 1.1 it declines 37 legitimate payments against 33 on the judging window (limit: no more than `lr-v2`), while declining 387 frauds against 278 (MODEL_CARD). `lgbm-v3` stays the shadow; no `policy/v1.2.yaml` under this protocol (the second protocol below produced it)
- [x] **Decision for the user:** second protocol with precision at decline (user, 2026-12-14). **Gate 1 passed:** thresholds 1.2 (review 0.05, decline 0.375): 404 frauds declined against 278, 47 legitimate declines against 33, precision at decline 0.896 against 0.894 (`m16-thresholds-v3-precision.json`, MODEL_CARD)
- [x] Registry and admin API allow a tree model to be activated (the `409 model-not-servable` refusal is removed); `/v1/risk/config` returns `intercept: null`, `coefficients: {}` and `trees` for a tree. `register-model` default follows the gate's outcome
- [x] `verify-decisions` with decisions made by `v3`: **1,890,036 decisions replayed, 0 mismatches** (1,890,007 engine decisions reproduced exactly, among them all 42,778 made by `v3` with thresholds 1.2 in gate 2, including the run cut short at 09:26; 29 analyst overrides verified), 1,645 s
- [x] Hot path at 200 RPS with `v3` active, same-session comparison with `lr-v2` (2026-12-14): **gate 2 failed.** `v3` p99 100.6 / 437.9 / 583.2 ms against `v2` 572.4 / 85.4 / 66.0; median p93 70.0 against 24.4 ms (BENCHMARK). `v3` stays the shadow; `v2` active
- [x] Gate outcome recorded (MODEL_CARD, BENCHMARK, ADR-054): gates 1 (second protocol), 3 and 4 passed, **gate 2 failed**; `v2` stays active, `v3` the shadow

Real data (ADR-054 §2):
- [x] **User:** accepted the rules of the Kaggle competition `ieee-fraud-detection` (section 7: non-commercial use including research and education, no redistribution) and put `train_transaction.csv` and `train_identity.csv` in `backend/data/ieee-cis/` (2026-12-14; checked: 590,540 payments, 20,663 fraud, 182 days, 144,233 identity rows)
- [x] `scripts/evaluate_real_data.py`: field mapping, time split, runs A (platform features), B (reference on the dataset's columns), C (synthetic models, unchanged); mapping tested on made-up rows (`test_real_data_mapping.py`). Run once on 2026-12-14: **PR-AUC 0.0995 on the platform's features** (LightGBM; logistic regression 0.0847), **0.5507 on the dataset's own columns**, 0.0767 and 0.0660 for the unchanged synthetic models; chance is about 0.034
- [x] Second run, chosen after the first result (protocol added to ADR-054 before it ran): customer key with the card's start day (`--customer-key card_address_start`, `m16-real-data-run2.json`). **It did not help: PR-AUC 0.0951 (LightGBM), 0.0816 (logistic regression)**; run B reproduced exactly
- [x] Results with bootstrap intervals in MODEL_CARD; README quotes the real-data number next to the synthetic one

Monitoring under label noise (ADR-054 §3):
- [x] Trusted-positive recall and Wilson intervals in `risk/monitoring.py` and `scripts/model_metrics.py`; smallest detectable drop reported (`test_model_monitoring.py`, `test_dataset_cut.py`). On the M13 history: v2 recall 88.2% (78.5–93.9) on 68 trusted positives against 82.6% true and 30.6% on all labels. Printed and written to JSON; not stored in snapshots or shown in the console
- [x] "Degraded v2" beside the ADR-051 rule; judged against the simulation's ground truth: **it fired nowhere, on labels or on the truth.** At 21–31 trusted positives per 4 weeks the smallest drop it could show is 30–38 points (MODEL_CARD)
- [x] Score drift (PSI) and flag rate per week, without labels, including payments too young for labels: at most 0.086, no alarm; the history has no drift, so only the unit test shows it firing
- [x] Retraining on platform labels against true labels, judged on later payments (`scripts/retrain_on_labels.py`, report only): 617 of 878 fraud labels wrong; logistic regression −0.027 PR-AUC, LightGBM not distinguishable; both far behind registered `lgbm-v3` (0.9478). Nothing registered

Real LLM runs and real text (ADR-054 §4):
- [x] Investigator batch on the real provider, run 2026-12-14 with the new key: 297 of 300 cases summarised on `gpt-5.4-nano` (prompt `inv-v4`) before the $0.15 summary cap stopped the run; 0 fallbacks, 293 valid on the first attempt (4 needed a retry); **1,336 of 1,340 citations (99.7 %) name evidence the case holds**; latency per call p50 2.23 / p93 2.98 / p97 3.33 / p99 4.06 s; $0.000499 per case. The judge (`gpt-5.4-mini`, `rag-judge-v1`) checked 49 of the planned 60 before its $0.06 cap stopped it: **109 of 121 risk-factor claims supported (faithfulness 0.901)**, 40 of 49 cases fully supported. 40 claims are in `evals/human_review/m16-investigator-claims.csv` for the user to label. Phase cost $0.204312 (`m16-investigator-real.json`).
- [x] (first attempt, superseded by the run above) Investigator batch on the real provider: 300 cases, 60 judged; announced with its cost estimate first. `scripts/eval_investigator.py` built and dry-run on the mock (12 cases). **Blocked 2026-12-14: the OpenAI key in `.env` is expired** (every call returned HTTP 401 `expired_secret_key`; 187 refused calls, $0 billed). The run was stopped after 85 cases; the script now stops after 5 failures in a row
- [x] **User:** put a valid OpenAI key in `.env` (done 2026-12-14)
- [ ] **User:** label the 40 claims in `backend/evals/human_review/m16-investigator-claims.csv` (judge verdicts are in the separate key file)
- [x] Regulation E and Regulation Z from the eCFR as a second corpus (`fetch_regulations.py`: 85 sections, 163,633 words, own database `ledgerguard_regs`); golden v3 (60 questions) by a separate agent that read only the two files; the shipped retrieval evaluated once, untuned (`eval_real_corpus.py`, 2026-12-14): **recall@6 0.675 (0.558–0.783), hit@6 0.700**, against 0.942 on synthetic golden v2; lexical search 0.375. 18 of 21 misses are vocabulary mismatches (BENCHMARK)

Capacity and the regression rule (ADR-054 §5):
- [x] `bench_regression.py compare --baseline ... --candidate ...` (`dev.ps1 bench-check -Base ... -Runs ...`, `make bench-check BASE=... RUNS=...`): same-session rule, a broken baseline run makes the session invalid (`test_bench_regression.py`); the M15 fixed-file form stays as a record
- [x] Breaking point on the realistic profile: steps of 100 RPS from 200 (2026-12-14, 40,000-customer pool, isolated): **holds at 200 RPS (p99 77.1 ms), breaks at 300 RPS** (p99 676 ms, 75 dropped iterations; idempotency stage p99 614 ms). One run per step (BENCHMARK)
- [x] Cap on case opening measured with the investigators on the same host; kept only if 3 of 3 runs meet the target. **Not kept** (2026-12-14): capped 1 of 3, uncapped 2 of 3; each capped run left ~4,500–4,900 events waiting. `LG_INVESTIGATOR_MAX_CASES_PER_S` stays, default 0 (BENCHMARK)

## Demo merchant and video (ADR-055; asked for by the user on 2026-12-17, before M10)
- [x] `scripts/demo_merchant.py`: `setup` (client, seed-21 history, live stream) and `run` (2 payments/s, three scripted attacks, fraud outcomes via `POST /v1/outcomes`, live scorecard). Retries on dropped Redis/API connections.
- [x] `/v1/demo` (status, start, stop, attacks) for the demo tenant's analysts and admins, 404 for everyone else; 4 unit tests. Checked live: 200 for the demo analyst, 404 for analyst-b, 503 while offline, 409 inside the cooldown.
- [x] Live check: card testing gave 2 reviews of 6 payments; account takeover 1 review and 1 decline; device ring 2 reviews and 4 declines; the stream itself about 5 % flagged.
- [x] `demo-analyst@example.com` (`seed_dashboard_users.py --tenant-demo`), `dev.ps1`/Makefile `demo-setup` and `demo-merchant`.
- [x] Console Demo traffic panel on Overview, live queue (frontend agent). Also fixed: queue splits decision/status columns only from 1800 px (merchant column was squeezed at 1536 px), the "overridden" marker wraps instead of overlapping, the panel tolerates a status without a scorecard.
- [x] `apps/web/scripts/record-demo.mjs` run end to end with the real investigator (2026-12-17: 2 min 42 s, 1920x1080, `docs/design-refs/demo-video/demo.webm`, git-ignored; scene times in `scenes.md`); narration in docs/DEMO_VIDEO.md. Earlier takes failed on low memory (about 1 GB free). Investigator switched back to mock afterwards.

## M10 — Deploy (planned; runs last, ADR-046)
Acceptance (plan v2): public URL; `docker compose up` on a clean box in < 5 min; all docs consistent.

- [ ] Hardened production image (non-root, built and pushed by GitHub Actions); `compose.prod.yml`; Caddy TLS
- [ ] EC2 host (`infra/ec2-bootstrap.sh`), Supabase production Postgres with migrations applied, secrets in SSM
- [ ] Backups with a tested restore
- [ ] README polish, 2–3 minute demo, ECS/Fargate path documented

## Backlog items found during M0 planning (assigned)
- [x] M1: create `ledgerguard_app` DB role (least privilege; needed for `REVOKE UPDATE, DELETE` on append-only tables)
- [x] M1: idempotency janitor (delete expired rows) — runs as `backend/apps/worker janitor`
- [x] M2: API rate limiting (plan A8: Redis-backed, fail-open); the alert comes with M6 (ADR-025)
- [x] M2: API-key lookup cache, in-process (ADR-024). Redis cache of completed idempotent responses: **not needed**. Replays already cost one indexed read; revisit only if a benchmark shows replays matter
- [x] M3: confluent-kafka is blocked on the primary dev PC; workers run in the app image (compose profile `workers`) and Kafka tests in `test-linux` (ADR-022/033)
- [x] M6: stage spans and `decisions_total` / `decision_stage_duration` metrics; fault-injection tests for a stalled DB (F4d)
- [x] M2: pin the `grafana/k6` image tag: `1.7.0` (ADR-010)
- [x] M6: trace backend: Jaeger v2 (ADR-039)
- [x] M6: dependency audit in CI (pip-audit job + Dependabot)
- [x] M9.1: operator command to redeliver a `dead` webhook (FAILURE_MATRIX F11)
- [ ] M10: Alertmanager routing for the M6 alerts; autoscaler (ECS target tracking) on the ADR-029 signals
- [ ] M10: `compose.prod.yml`, `infra/caddy`, `infra/ec2-bootstrap.sh` (intentionally not created in M0)
