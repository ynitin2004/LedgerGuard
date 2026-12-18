# LedgerGuard AI

A simulated payment-risk intelligence platform. Each payment is decided by a deterministic, versioned pipeline (rules + ML model + explicit policy) and written in one atomic Postgres transaction with a transactional outbox. Idempotent consumers process the events. An AI investigator, which is **advisory only**, writes evidence-grounded case summaries for analysts.

> **Status: Milestones 0–9 and M11–M16 done; M9.1 done except the Supabase key rotation (user); the tag `v0.1.0` marks the MVP (Milestones 0–6).** A payment API that decides every transaction deterministically (versioned rules + ML model + policy) in one Postgres transaction with a transactional outbox, publishes events to Redpanda for exactly-once consumers, has an advisory AI investigator on a hard $2 budget (**$0.388 spent**, [ledger](docs/LLM_COSTS.md)), and an analyst API with signed merchant webhooks. **M6** proved it: every row of the [failure matrix](docs/FAILURE_MATRIX.md) has a test or a chaos drill, the k6 suite reports p50/p93/p97/p99, Grafana and Jaeger show every stage of a decision, and the scaling choices (PgBouncer, partitioning, replicas, autoscaling, sharding) were made from measurements ([decisions](docs/DECISIONS.md)). **M7** measured retrieval before building it: Postgres full-text search on a 350-document policy corpus reaches recall@6 0.80, and the misses show pgvector is not justified yet ([ADR-040](docs/DECISIONS.md)). **M8** built hybrid retrieval with a cross-encoder rerank on local models: held-out recall@6 rose from 0.772 to 0.817, a CI gate blocks regressions, answers cite chunk IDs with faithfulness 0.941, and the investigator cites handbook chunks. **M8.1** optimised retrieval against targets fixed in advance, using a second golden set written by a separate agent that was evaluated only twice: recall@6 0.914 → 0.942, MRR 0.901 → 0.930, p99 3.5 s → 195 ms in a 4-CPU container (M8 in-process vs the M8.1 service over HTTP), and judge-reported faithfulness 1.000 (judge later checked by hand: 0.875 agreement, no false passes). hit@6 stayed at 0.967, just short of its 0.97 target ([ADR-044](docs/DECISIONS.md)). **M9** added the analyst dashboard: Next.js with Supabase Auth, where analysts work the case queue, follow the AI's citations to the evidence and override decisions. Overrides are appended, audited and published to the merchant. A recorded end-to-end test also checks tenant isolation ([walkthrough](docs/M9_WALKTHROUGH.md)). **M9.1** fixed three defects found in a review, re-ran the evidence, found the cause of a hot-path tail regression (Postgres sized for the data, ADR-050) and had the faithfulness judge checked by hand (0.875 agreement with the user's labels, no false passes). **M12** evaluated challengers under a protocol fixed in advance: LightGBM beats the logistic model on customer-disjoint synthetic data (mean PR-AUC 0.973 vs 0.841, gain interval 0.109–0.156) and now scores every live decision in shadow (live PR-AUC 0.896 vs 0.639 on one synthetic run); a threshold search under a 2% review cap produced thresholds 1.1; models switch and roll back without a restart; the hot path met p99 < 100 ms in 5 of 5 isolated runs ([benchmarks](docs/BENCHMARK.md)). **M13** brought delayed, noisy labels into the platform: merchants report chargebacks through an idempotent endpoint, every training set and metric can be rebuilt as of a past moment, and weekly metrics showed that friendly-fraud chargebacks hide most of the model's real recall. **M14** rebuilt the console and **M15** added contract tests, the webhook delivery log and more failure drills. **M16** measured the method on real payments for the first time: on the public IEEE-CIS dataset the platform's 13 features reach **PR-AUC 0.10** (chance 0.034), where the dataset's own columns reach 0.55 and the same features score 0.97 on the project's synthetic fraud; a second run with a finer customer key gave the same 0.10 ([model card](docs/MODEL_CARD.md)). On real regulation text (Regulation E and Z) the shipped retrieval finds the answering section in the top 6 for 70 % of questions written blind, against 96.7 % on its synthetic corpus, and the hot path holds at 200 RPS and breaks at 300 on this laptop ([benchmarks](docs/BENCHMARK.md)). LightGBM passed the fraud gate on a second rule but failed the latency gate and stays in shadow; the real investigator cites held evidence 99.7 % of the time. **Next:** deployment (M10) ([roadmap](docs/ROADMAP.md)). Every other number here is on synthetic data, and no result is a claim about real-world fraud performance. See [docs/TASKS.md](docs/TASKS.md).

## Demo video
**[Watch the 2½-minute walkthrough (MP4, 8 MB)](https://github.com/ynitin2004/LedgerGuard/releases/download/demo-v1/ledgerguard-demo.mp4)** ([release page](https://github.com/ynitin2004/LedgerGuard/releases/tag/demo-v1)). Live synthetic traffic, an account-takeover attack landing in the queue, the case with a real GPT summary (advisory only) and its citations, the analyst decline and audit trail, the live scorecard, and the measured results. All data shown is synthetic; the narration script is in [docs/DEMO_VIDEO.md](docs/DEMO_VIDEO.md).

## What this project demonstrates (by milestone)
| Capability | Milestone |
|---|---|
| Concurrency-safe idempotency (PG unique key, no app locks): **50 concurrent same-key requests → 1 row**, [test](backend/tests/concurrency/test_idempotency_race.py) | M1 ✅ |
| Reproducible, versioned risk decisions (rules + LR model + policy): **143,464 of 143,464 replayed exactly** in M2, **1,037,781 with 0 mismatches** in M9.1 (17 analyst overrides checked against their originals), and **1,890,036 with 0 mismatches** in M16, including 42,778 decisions made by the LightGBM challenger ([script](backend/scripts/verify_decisions.py)); PR-AUC 0.536 on held-out synthetic data ([model card](docs/MODEL_CARD.md)) | M2 ✅ |
| Hot path at **200 RPS, p99 42–59 ms** over 3 runs ([k6 script](load/transactions.js), [results](docs/BENCHMARK.md)). Re-measured in M9.1: the target was met in 1 of 3 runs; the cause was Postgres on stock memory and WAL settings, and after sizing it **p99 61–90 ms, target met in 5 of 5** ([ADR-050](docs/DECISIONS.md)); the clean re-measure was done on 2026-12-09. With the investigators on the same host the tail is still far above target (M15) | M2 ✅ · M9.1 🟡 |
| Transactional outbox → Redpanda → inbox-deduplicated consumers, retry/DLQ/replay: **publisher and consumer SIGKILLed under 200 RPS, 36,002 events reconciled exactly**; consumer 754 → 1,419 events/s from 1 → 3 replicas ([results](docs/BENCHMARK.md)) | M3 ✅ |
| LLM investigations with structured output and evidence-ID validation: fabricated citations rejected, timeouts and budget exhaustion fall back to human review, ≈ $0.0005 per case ([tests](backend/tests/integration/test_investigation.py), [costs](docs/LLM_COSTS.md)) | M4 ✅ |
| Analyst auth (Supabase JWT), tenant-isolated case queue, audited actions, signed webhooks with a fixed retry schedule and SSRF guard ([tests](backend/tests/integration/test_analyst_api.py), [webhooks](backend/tests/integration/test_webhooks_admin.py)) | M5 ✅ |
| Failure matrix proven: **Redis down, publisher and consumer SIGKILLed, every DB connection terminated and a 2 s table stall, all under 200 RPS → 892,881 events reconciled exactly, 0 lost; 33 of 35,837 requests got a retry-safe 503 during the lock** ([chaos drill](scripts/chaos.py)); PgBouncer removes the connection wall (**39 % → 0 % errors** with 3 replicas, [scale test](scripts/scale_test.py)); dashboards, alerts, traces ([observability](docs/OBSERVABILITY.md)) → `v0.1.0` | M6 ✅ |
| Retrieval baseline measured before building RAG: Postgres `tsvector` on a 350-document policy corpus, **recall@6 0.800** on a 60-question golden set; the misses are ranking, not vocabulary, so **pgvector is not justified** ([ADR-040](docs/DECISIONS.md), [eval](backend/scripts/eval_retrieval.py)) | M7 ✅ |
| Hybrid retrieval (BM25-style `tsvector` + local embeddings, RRF) with a cross-encoder rerank, 16 chunker × retriever configurations compared on the same golden set: **held-out recall@6 0.772 → 0.817**, the selection rule fixed before measuring; a CI gate fails on a > 3-point drop ([evals.yml](.github/workflows/evals.yml)); grounded answers **faithfulness 0.941, 0 citations outside the retrieved set** ([ADR-041](docs/DECISIONS.md), [results](docs/BENCHMARK.md)) | M8 ✅ |
| Retrieval optimised against targets fixed in advance, judged on a second golden set written by a separate agent: **recall@6 0.942, MRR 0.930, p99 195 ms** (was 3.5 s in a 4-CPU container, from ONNX thread oversubscription), int8 rerank, weighted titles, soft routing by document kind; answers from parent documents with **judge-reported faithfulness 1.000** (judge checked by hand in M9.1: 0.875 agreement, no false passes); hit@6 0.967 misses its 0.97 target ([ADR-044](docs/DECISIONS.md), [results](docs/BENCHMARK.md)) | M8.1 ✅ |
| Analyst dashboard: Next.js 16 server-side BFF with Supabase Auth (ES256 tokens verified by the API against the project's JWKS; role and tenant from `app_metadata`). The case queue and case view link AI citations to evidence. Overrides are appended as new decision rows, audited and published as events. A Playwright end-to-end flow (recorded) covers the 409 on a stale second approve and tenant isolation ([ADR-045](docs/DECISIONS.md), [walkthrough](docs/M9_WALKTHROUGH.md)) | M9 ✅ |
| Device signals (M11): optional device / IP / email-hash / card-fingerprint identifiers; five device features; rules 1.1 and `lr-v2` (synthetic PR-AUC **0.8658 vs 0.6713** without the device features, same split; caveats in the [model card](docs/MODEL_CARD.md)); `device_link` case evidence and a two-hop related-entities endpoint scoped to the API client. 1,109,912 decisions replayed, 0 mismatches. Hot-path benchmark with devices pending (host memory) | 🟡 |
| Model evaluation (M12): a protocol fixed before any challenger ran (5 seeds, customer-disjoint split, bootstrap intervals), calibration and cohort reports, thresholds 1.1 from a constrained search ([model card](docs/MODEL_CARD.md), ADR-048). LightGBM scored in shadow by a worker (live comparison in the model card), hot activation and rollback without restarts | ✅ |
| Outcomes feedback (M13): an append-only labels table fed by `POST /v1/outcomes`, analyst dispositions and a chargeback simulator; training sets cut at any past time (Hypothesis leakage tests); weekly model metrics from arrived labels with a "degraded" rule fixed in advance. On simulated history, friendly-fraud chargebacks make label-based recall **30.6 % against 82.6 %** true for the active model ([model card](docs/MODEL_CARD.md), ADR-051) | ✅ |
| Console v2 (M14, ADR-052): sidebar, queue with risk score and analysis panel, connection graph, Models page with weekly metrics | M14 ✅ |
| Reliability (M15, ADR-053): contract tests for every released event version, merchant webhook delivery log and redelivery, failure drills F14–F18, benchmark regression check | M15 ✅ |
| Credibility work (M16, ADR-054): the first evaluation on real payments (IEEE-CIS, offline): **PR-AUC 0.0995 on the platform's features against 0.5507 on the dataset's own columns**, and the synthetic-trained models do not transfer (0.077, 0.066). Recall measured on customer-confirmed frauds reads **88.2% against 82.6% true** where all labels gave 30.6%. LightGBM passed a second fraud gate (126 more frauds declined, 14 more genuine declines) but failed the latency gate (p99 438 ms against 85 ms) and stays in shadow ([model card](docs/MODEL_CARD.md)). The real investigator (297 cases on `gpt-5.4-nano`) cites held evidence **99.7%** of the time with **0.90 judged faithfulness**, at $0.0005 a case. Retrieval on Regulation E and Z: **recall@6 0.675** against 0.942 on synthetic text; breaking point **200 RPS holds, 300 breaks**; a cap on case opening did not protect the p99 and was not kept ([benchmarks](docs/BENCHMARK.md)) | M16 ✅ |
| Planned: EC2 deploy (M10) ([roadmap](docs/ROADMAP.md), [console design](docs/DESIGN.md)) | ⬜ |

## What it looks like
![LedgerGuard overview dashboard in Grafana: hot-path p50/p93/p97/p99, p99 per decision stage, decisions by outcome, Redis fallbacks, outbox backlog, consumer lag](docs/img/grafana-overview.png)

The provisioned Grafana dashboard during the final M6 chaos drill (200 RPS, 04:51–04:58 UTC). The two Redis fallback bursts barely move latency; the spike at 04:54 is the 2 s table lock queueing behind the publisher, visible as the `idempotency` stage, which ends in 33 retry-safe 503s. Open it at http://127.0.0.1:3000; traces per decision stage are in Jaeger at http://127.0.0.1:16686.

## Quick start (Windows, PowerShell)
Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), git. uv uses Python 3.12 (`uv python install 3.12` if you don't have it).
```powershell
git clone <repo> ledgerguard; cd ledgerguard
uv sync --directory backend
./scripts/dev.ps1 up        # starts the stack; copies .env.example -> .env if missing
./scripts/dev.ps1 migrate
./scripts/dev.ps1 register-model   # activates the risk model (backend/models/lr-v2.json, M11)
./scripts/dev.ps1 test
./scripts/dev.ps1 api       # http://127.0.0.1:8000/docs
./scripts/dev.ps1 api-client -Name demo   # prints an API key once
```
Linux/macOS: the same targets via `make up`, `make migrate`, `make test`, `make api`, `make api-client NAME=demo`.

Try it (Git Bash / Linux; replace `$KEY`):
```bash
curl -s -X POST http://127.0.0.1:8000/v1/transactions -H "X-API-Key: $KEY" -H "Idempotency-Key: order-1" \
  -H "content-type: application/json" \
  -d '{"merchant_id":"m_1","merchant_category":"5411","customer_token":"cus_1","amount_minor":1250,"currency":"usd"}'
```
Send it twice: the second response is identical and carries `Idempotent-Replayed: true`. Change the amount but keep the key, and you get `409`.

| URL | What |
|---|---|
| http://127.0.0.1:8000/healthz | Liveness (process up) |
| http://127.0.0.1:8000/readyz | Readiness (Postgres + schema head required; Redis/Redpanda reported) |
| http://127.0.0.1:8080 | Redpanda Console |
| http://127.0.0.1:9090 | Prometheus |
| http://127.0.0.1:3000 | Grafana (credentials from `.env`) |

## Repository layout
```
backend/            all Python: one uv project (pyproject.toml, uv.lock)
  apps/api/main.py    the API server (FastAPI)  <- `./scripts/dev.ps1 api`
  apps/worker/        background workers (outbox publisher, consumers, janitor)
  packages/ledgerguard/  shared library: domain, risk engine, events, database, Redis, Kafka
  apps/web/           Next.js analyst dashboard (M9)
  migrations/  rules/  policy/  models/  scripts/  tests/
infra/              Dockerfiles and config for Postgres, OTel, Prometheus, Grafana
load/               k6 load test + committed benchmark results
docs/               architecture, ADRs, tasks, benchmarks
scripts/dev.ps1     Windows task runner (same targets as the Makefile)
```
Start with **[docs/CODEBASE_MAP.md](docs/CODEBASE_MAP.md)**: the two programs you run, the folder map, how one payment moves through the files, and how the frontend talks to the backend.

## Documentation
[PRD](docs/PRD.md) · [Architecture](docs/ARCHITECTURE.md) · [Data model](docs/DATA_MODEL.md) · [API](docs/API_SPEC.md) · [Decisions](docs/DECISIONS.md) · [Testing](docs/TESTING.md) · [Security](docs/SECURITY.md) · [Observability](docs/OBSERVABILITY.md) · [Failure matrix](docs/FAILURE_MATRIX.md) · [Benchmarks](docs/BENCHMARK.md) · [Model card](docs/MODEL_CARD.md) · [Tasks](docs/TASKS.md) · [Roadmap](docs/ROADMAP.md) · [Console design](docs/DESIGN.md)

Every performance or model claim in this README links to the script that produced it.
