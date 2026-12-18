# LedgerGuard AI

A payment-risk platform that decides every payment in milliseconds and gives fraud analysts a console to review the ones that need a person.

Each payment is scored by versioned rules, an ML model and an explicit policy, and the decision is written in one Postgres transaction together with an outbox event. Consumers process the events idempotently. An AI investigator writes evidence-cited summaries for flagged cases. It is **advisory only**: it never changes a decision and never sits on the payment path.

> **All data is synthetic** except one offline evaluation on the public IEEE-CIS dataset (below). No result here is a claim about real-world fraud performance. The project runs locally; a hosted deployment (M10) is planned, not built.

## Demo video

**[Watch the 2½-minute walkthrough (MP4, 8 MB)](https://github.com/ynitin2004/LedgerGuard/releases/download/demo-v1/ledgerguard-demo.mp4)** ([release page](https://github.com/ynitin2004/LedgerGuard/releases/tag/demo-v1)).
Live synthetic traffic, an account-takeover attack landing in the case queue, the case with a real GPT summary and its citations, the analyst's decline and audit trail, and a live scorecard against the simulator's ground truth.

## What it does

| Area | What is built |
|---|---|
| **Payment decisions** | `POST /v1/transactions` decides approve, review or decline before it answers. Idempotency keys make retries safe (same key, same answer; changed body, `409`). Every decision stores the rules, model and threshold versions that made it, so it can be replayed exactly. |
| **Risk engine** | Nine rules (velocity, unusual amount, new merchant, shared device and others), a logistic-regression model (`lr-v2`) and thresholds 1.1 (review ≥ 0.125, decline ≥ 0.80). Features come from one function shared by serving, training and replay. |
| **Events** | Transactional outbox → Redpanda → consumers that deduplicate through an inbox; retries, a dead-letter queue with replay, and a reconciliation check that every event reached every consumer. |
| **Case investigation** | Review and decline payments open a case. An investigator worker writes a summary whose claims cite evidence IDs; citations to evidence the case doesn't hold are rejected. LLM spend has hard caps ($2 all-time, $0.25 a day); on timeout or budget exhaustion the case falls back to human review. |
| **Retrieval** | Hybrid search (Postgres full-text + local embeddings, fused) with a cross-encoder rerank over a policy handbook, served by its own service; the investigator cites handbook chunks. |
| **Analyst console** | Next.js with Supabase Auth. Case queue with a preview panel, case pages with Summary / Evidence / Related (shared-device graph) / Activity tabs, actions (assign, escalate, approve, decline) that are appended and audited, an Overview, and Models and Rules pages. Tenant isolation is tested end to end. |
| **Merchant integration** | API keys per client, signed webhooks with a fixed retry schedule, an SSRF guard, a delivery log and redelivery; `POST /v1/outcomes` for chargebacks and confirmed fraud. |
| **Model lifecycle** | Model registry with checksums, hot activation and rollback within 5 s without restarts, a LightGBM challenger scored in shadow on live traffic, weekly metrics from delayed labels, and promotion gates. |
| **Demo merchant** | A simulator with its own API key that streams synthetic payments and, from the console, card-testing, account-takeover and device-ring attacks, then reports the true labels back. |
| **Operations** | Structured logs with correlation IDs, OpenTelemetry traces (Jaeger), Prometheus metrics, Grafana dashboards, and a failure matrix where every row has a test or a chaos drill. |

## Measured results

Every figure links to the document that records the run and the script behind it.

**Payment path ([benchmarks](docs/BENCHMARK.md))**

| Measurement | Result |
|---|---|
| Hot path, realistic load, 200 req/s (M16, this laptop) | p50 **14.4 ms**, p93 **26.6 ms**, p97 **37.5 ms**, p99 **77.1 ms**, 0 errors |
| Breaking point (M16) | Holds at 200 req/s, breaks at 300 req/s (p99 676 ms; Postgres stages) |
| With the AI investigator on the same host | The p99 target (< 100 ms) is missed in some runs; the misses sit in the Postgres stages |
| Replay of every stored decision (M16) | **1,890,036 decisions, 0 mismatches**, including 42,778 made by the LightGBM challenger |
| Chaos drill (M6): Redis down, publisher and consumer killed, DB connections cut, 2 s table lock, under 200 req/s | **892,881 events reconciled exactly, 0 lost**; 33 of 35,837 requests got a retry-safe 503 |
| Idempotency under concurrency (M1) | 50 concurrent requests with the same key → **1 row** |

**Fraud models ([model card](docs/MODEL_CARD.md))**

| Measurement | Result |
|---|---|
| Active model `lr-v2`, held-out synthetic data | PR-AUC **0.8658** (0.6713 without the device features) |
| Same method on real payments: IEEE-CIS, offline (M16) | PR-AUC **0.0995** on the platform's features, against **0.5507** on the dataset's own 431 columns; chance is about 0.034 |
| LightGBM challenger | Better at catching synthetic fraud, but failed the latency gate (median p99 437.9 ms against 85.4 ms), so it stays in shadow |
| Label noise (M13, simulated) | With friendly-fraud chargebacks, label-based recall reads 30.6 % where the true recall is 82.6 % |

The gap between 0.87 and 0.10 is the honest headline: the features and the synthetic generator were written together, and they carry little of the signal in real payments.

**AI investigator and retrieval ([benchmarks](docs/BENCHMARK.md), [LLM costs](docs/LLM_COSTS.md))**

| Measurement | Result |
|---|---|
| Real investigator, 297 cases on `gpt-5.4-nano` (M16) | **99.7 %** of citations point to evidence the case holds; judged faithfulness **0.90**; about $0.0005 a case |
| Retrieval, synthetic handbook (M8.1) | recall@6 **0.942**, MRR 0.930, service p99 195 ms |
| Retrieval, real regulation text (Regulation E and Z, M16) | recall@6 **0.675** |
| Total LLM spend for the whole project | **$0.434** of the $2 budget |

## Quick start (Windows, PowerShell)

Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), git, Node.js (for the console). uv provides Python 3.12.
```powershell
git clone https://github.com/ynitin2004/LedgerGuard.git ledgerguard; cd ledgerguard
uv sync --directory backend
./scripts/dev.ps1 up               # starts the stack; copies .env.example -> .env if missing
./scripts/dev.ps1 migrate
./scripts/dev.ps1 register-model   # activates the risk model (lr-v2)
./scripts/dev.ps1 api              # http://127.0.0.1:8000/docs
./scripts/dev.ps1 api-client -Name demo   # prints an API key once
```
Linux/macOS: the same targets through `make` (`make up`, `make migrate`, `make api`, `make api-client NAME=demo`).

Send a payment (Git Bash / Linux; replace `$KEY`):
```bash
curl -s -X POST http://127.0.0.1:8000/v1/transactions -H "X-API-Key: $KEY" -H "Idempotency-Key: order-1" \
  -H "content-type: application/json" \
  -d '{"merchant_id":"m_1","merchant_category":"5411","customer_token":"cus_1","amount_minor":1250,"currency":"usd"}'
```
Send it twice and the second response is identical, with `Idempotent-Replayed: true`. Change the amount but keep the key, and you get `409`.

**Console and live demo.** The console needs a Supabase project for login (see [docs/M9_WALKTHROUGH.md](docs/M9_WALKTHROUGH.md)). Then:
```powershell
./scripts/dev.ps1 workers-up       # outbox publisher and consumers
./scripts/dev.ps1 demo-setup       # demo merchant + synthetic history; prints LG_DEMO_TENANT_ID for .env
./scripts/dev.ps1 demo-merchant    # waits for the console's Start button
cd backend/apps/web; npm install; npm run dev -- -H 127.0.0.1 -p 3001   # http://127.0.0.1:3001
```
The demo script, scenes and narration are in [docs/DEMO_VIDEO.md](docs/DEMO_VIDEO.md).

| URL | What |
|---|---|
| http://127.0.0.1:3001 | Analyst console and landing page |
| http://127.0.0.1:8000/docs | API reference (interactive) |
| http://127.0.0.1:8000/readyz | Readiness (Postgres and schema required; Redis and Redpanda reported) |
| http://127.0.0.1:3000 | Grafana (credentials from `.env`) |
| http://127.0.0.1:16686 | Jaeger traces |
| http://127.0.0.1:8080 | Redpanda Console |

Tests: `./scripts/dev.ps1 test` (unit and Testcontainers integration; needs Docker), `lint`, `typecheck`. CI runs them on every push.

## Repository layout

```
backend/                 all Python: one uv project (pyproject.toml, uv.lock)
  apps/api/                the payment and analyst API (FastAPI)
  apps/worker/             workers: outbox publisher, consumers, investigator, shadow scorer, janitor
  apps/web/                Next.js analyst console and landing page
  packages/ledgerguard/    shared library: domain, risk engine, events, database, Redis, Kafka
  migrations/ rules/ policy/ models/ corpus/ scripts/ tests/ evals/
infra/                   Dockerfiles and config for Postgres, OTel, Prometheus, Grafana
load/                    k6 load tests and committed benchmark evidence
docs/                    architecture, decisions (ADRs), benchmarks, model card, tasks
scripts/dev.ps1          Windows task runner (same targets as the Makefile)
```
Start with **[docs/CODEBASE_MAP.md](docs/CODEBASE_MAP.md)**: how one payment moves through the files, and how the console talks to the API.

## Known limits

- **Fraud detection on real data is weak** (PR-AUC 0.10 on IEEE-CIS). The platform has no account-takeover login signals and no onboarding or synthetic-identity checks.
- **Latency numbers come from one Windows laptop** with everything on the same host; no cloud measurement exists yet.
- **No hosted demo yet**; deployment to AWS EC2 is the next milestone (M10).
- The console's login depends on a free Supabase project, which pauses after a week without use.

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Decisions (ADRs)](docs/DECISIONS.md) · [Data model](docs/DATA_MODEL.md) · [API](docs/API_SPEC.md) · [Benchmarks](docs/BENCHMARK.md) · [Model card](docs/MODEL_CARD.md) · [LLM costs](docs/LLM_COSTS.md) · [Failure matrix](docs/FAILURE_MATRIX.md) · [Security](docs/SECURITY.md) · [Observability](docs/OBSERVABILITY.md) · [Testing](docs/TESTING.md) · [Console design](docs/DESIGN.md) · [Roadmap](docs/ROADMAP.md) · [Tasks and milestone history](docs/TASKS.md)
