# LedgerGuard AI

A simulated payment-risk intelligence platform. Each payment is decided by a deterministic, versioned pipeline (rules + ML model + explicit policy) and written in one atomic Postgres transaction with a transactional outbox. Idempotent consumers process the events. An AI investigator, which is **advisory only**, writes evidence-grounded case summaries for analysts.

> **Status: Milestone 5 (analyst API + webhooks)**: analysts log in with Supabase, work a tenant-isolated case queue, and approve/decline/escalate with a full audit trail; merchants receive signed webhooks with retries. Before that, **Milestone 4 (AI investigator)**: every review/decline payment gets an evidence-linked case summarised by `gpt-5.4-nano`; output that cites evidence which doesn't exist is rejected, and the AI can never change a decision. Total LLM spend so far: **$0.005 of a $2 project budget** ([ledger](docs/LLM_COSTS.md)). Before that, **Milestone 3 (event backbone)**: every decision also emits an event through a transactional outbox to Redpanda; consumers process each event exactly once, even when publishers and consumers are killed under load. Previously, **Milestone 2 (risk decisioning)**: Every payment is decided in the same database transaction by versioned rules + a logistic-regression model + an explicit policy, and every decision can be replayed exactly. Builds on M0/M1: API-key auth, concurrency-safe idempotency, append-only audit trail, RFC 9457 errors. All data is synthetic. See [docs/TASKS.md](docs/TASKS.md). All data is synthetic.

## What this project demonstrates (target, by milestone)
| Capability | Milestone |
|---|---|
| Concurrency-safe idempotency (PG unique key, no app locks): **50 concurrent same-key requests → 1 row**, [test](backend/tests/concurrency/test_idempotency_race.py) | M1 ✅ |
| Reproducible, versioned risk decisions (rules + LR model + policy): **143,464 of 143,464 replayed exactly** ([script](backend/scripts/verify_decisions.py)); PR-AUC 0.536 on held-out synthetic data ([model card](docs/MODEL_CARD.md)) | M2 ✅ |
| Hot path at **200 RPS, p99 42–59 ms** over 3 runs ([k6 script](load/transactions.js), [results](docs/BENCHMARK.md)) | M2 ✅ |
| Transactional outbox → Redpanda → inbox-deduplicated consumers, retry/DLQ/replay: **publisher and consumer SIGKILLed under 200 RPS, 36,002 events reconciled exactly**; consumer 754 → 1,419 events/s from 1 → 3 replicas ([results](docs/BENCHMARK.md)) | M3 ✅ |
| LLM investigations with structured output and evidence-ID validation: fabricated citations rejected, timeouts and budget exhaustion fall back to human review, ≈ $0.0005 per case ([tests](backend/tests/integration/test_investigation.py), [costs](docs/LLM_COSTS.md)) | M4 ✅ |
| Analyst auth (Supabase JWT), tenant-isolated case queue, audited actions, signed webhooks with a fixed retry schedule and SSRF guard ([tests](backend/tests/integration/test_analyst_api.py), [webhooks](backend/tests/integration/test_webhooks_admin.py)) | M5 ✅ |
| Failure matrix tests, k6 load results, Grafana dashboards → `v0.1.0` | M6 |
| Measured RAG (tsvector baseline → pgvector hybrid + rerank, CI eval gate) | M7–8 |

## Quick start (Windows, PowerShell)
Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), git. uv uses Python 3.12 (`uv python install 3.12` if you don't have it).
```powershell
git clone <repo> ledgerguard; cd ledgerguard
uv sync --directory backend
./scripts/dev.ps1 up        # starts the stack; copies .env.example -> .env if missing
./scripts/dev.ps1 migrate
./scripts/dev.ps1 register-model   # activates the risk model (backend/models/lr-v1.json)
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
  migrations/  rules/  policy/  models/  scripts/  tests/
frontend/           Next.js analyst dashboard (M9)
infra/              Dockerfiles and config for Postgres, OTel, Prometheus, Grafana
load/               k6 load test + committed benchmark results
docs/               architecture, ADRs, tasks, benchmarks
scripts/dev.ps1     Windows task runner (same targets as the Makefile)
```
Start with **[docs/CODEBASE_MAP.md](docs/CODEBASE_MAP.md)**: the two programs you run, the folder map, how one payment moves through the files, and how the frontend talks to the backend.

## Documentation
[PRD](docs/PRD.md) · [Architecture](docs/ARCHITECTURE.md) · [Data model](docs/DATA_MODEL.md) · [API](docs/API_SPEC.md) · [Decisions](docs/DECISIONS.md) · [Testing](docs/TESTING.md) · [Security](docs/SECURITY.md) · [Observability](docs/OBSERVABILITY.md) · [Failure matrix](docs/FAILURE_MATRIX.md) · [Benchmarks](docs/BENCHMARK.md) · [Model card](docs/MODEL_CARD.md) · [Tasks](docs/TASKS.md)

Every performance or model claim in this README links to the script that produced it.
