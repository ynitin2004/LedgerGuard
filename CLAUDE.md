# LedgerGuard AI — instructions for Claude Code (and Codex, via AGENTS.md)

## ⚠ ONE-TIME: new-machine setup (do this first, then delete this whole section)
The first PC had tools blocked or missing. On a new PC, before any milestone work:
1. Check the prerequisites and report the versions: `git`, `uv` (≥0.11), `docker` + `docker compose`. Python 3.12 comes via
   uv (`.python-version`); don't install it system-wide.
2. Tools that weren't installed on the first PC. Offer to install each one, and ask the user first (system install):
   - `gh` (GitHub CLI): watch CI with `gh run watch`. The first PC polled the REST API instead.
   - `make` (Linux/macOS usually have it): optional. `scripts/dev.ps1` has the same targets on Windows.
   - `actionlint`: optional, lints `.github/workflows/*.yml` (`docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint`).
   - **Not** k6: it runs through the `grafana/k6` Docker image from M2 on (ADR-010). Never install `httpx2`; tests use `httpx`.
   - Hypothesis is pinned `<6.156` because newer versions ship a compiled extension the first PC blocks (ADR-019).
     Check that `uv run python -c "import hypothesis"` works; keep the pin while the first PC is still in use.
   - numpy/scikit-learn and confluent-kafka were blocked on the first PC (ADR-021/022; they load there since 2026-12-09). Check that
     `uv run python -c "import numpy, sklearn, confluent_kafka"` works on the new PC. If it does, `make train` and the
     ML test run natively there; keep the Docker paths (`dev.ps1 train`, `bench-up`) for the first PC.
3. Workarounds from the first PC. Keep them, they work everywhere: tools run as `uv run python -m <tool>`, because Windows
   Application Control blocked `.venv\Scripts\*.exe` (os error 4551, ADR-016). Host URLs use `127.0.0.1` (ADR-009).
   Postgres is on 55432, because 5432 was taken.
4. Verify: `uv sync`, `cp .env.example .env` (`dev.ps1 up` does this), `up`, `migrate`, `register-model`, `lint`, `typecheck`,
   `test`. All must pass. Then `curl http://127.0.0.1:8000/readyz` with the API running should return `"status":"ready"`.
5. Set the git identity repo-locally: `user.name=ynitin2004`, `user.email=ynitin2004@users.noreply.github.com`.
6. **Carry over what git doesn't hold.** Read `docs/handoff/README.md` first.
   - **LLM spend:** `uv run --directory backend python scripts/import_llm_ledger.py`. Without this the $2 budget restarts at $0. `python -m apps.worker llm-spend` must then show the total of the last export ($0.433999 as of 2026-12-17).
   - **Retrieval corpus:** `dev.ps1 ingest-corpus`, then `dev.ps1 eval-rag`, which must pass.
   - **Retrieval service:** `dev.ps1 rag-up`, then `curl http://127.0.0.1:8002/readyz` must return ready.
   - **Memory:** save the "Standing rules" from the handoff note into your own memory.
7. When steps 1–6 pass, **delete this section** from CLAUDE.md, the matching line in AGENTS.md and `docs/handoff/`. Commit as
   `chore: complete one-time machine setup`.

## Identity
Simulated payment-risk platform. Financial state is **deterministic**: rules + versioned ML + explicit policy
decide each transaction in one atomic Postgres transaction with a transactional outbox and idempotent
consumers. AI (investigation summaries, later RAG) is **advisory only**; it never changes a decision or sits on the hot path.

## Source of truth
- *Final Project Plan v2* supersedes v1. Its settled decisions are not revisited without a written proposal.
- Docs live in `docs/`: start with TASKS.md (status), ARCHITECTURE.md, DECISIONS.md (ADRs), DATA_MODEL.md, API_SPEC.md.
- Plan v2 ends at M10. Work after M9 follows `docs/ROADMAP.md` (ADR-046): M9.1, M11–M15, M16 (ADR-054), then M10. Console design direction: `docs/DESIGN.md`.
- Work only on the current milestone in TASKS.md. Do not start the next one without the user's approval.

## Stack
Python 3.12 (uv workspace) · FastAPI · SQLAlchemy 2 async + asyncpg · Alembic · Postgres 16 (pgvector image;
Supabase hosted) · Redis · Redpanda (confluent-kafka) · scikit-learn · OpenAI LLM (budget-capped, mock by default, ADR-035) · fastembed (local embeddings + rerank, ADR-042) ·
pytest/Hypothesis/Testcontainers/k6 (Docker) · OpenTelemetry → Collector → Prometheus → Grafana · Docker Compose ·
GitHub Actions · Next.js dashboard (M9) · AWS EC2 (M10).

## Architectural boundaries
- `domain/` is pure: no I/O, no framework or infrastructure imports.
- `application/` use cases depend on repository **protocols**; infrastructure implements them.
- Routers translate HTTP ↔ use cases only. Resources are wired in `create_app()` lifespan / `backend/apps/api/deps.py`.
- Meaningful abstractions only. No DI frameworks, no speculative layers, no placeholder modules.

## Engineering standards
- Full type hints; `mypy --strict` must pass. Pydantic validates every external input.
- SQLAlchemy 2.x style (`select()`, `Mapped[]`), explicit transactions and Unit of Work; never autocommit business writes.
- Money = `amount_minor BIGINT` + `currency CHAR(3)`. Never floats for authoritative amounts.
- Persist rules, model and thresholds versions on every decision. Events are at-least-once; consumers dedupe via inbox.
- Migrations: reviewed autogenerate, expand → contract, `upgrade`/`downgrade` round trip must pass.
- Structured logs (structlog) with `correlation_id`; never log secrets, keys or prompts with evidence.
- No hardcoded secrets (`.env` only, git-ignored). Use `127.0.0.1`, not `localhost`, in host URLs (ADR-009).
- Runtime code connects as `ledgerguard_app` (`LG_DATABASE_URL`); backend/migrations/admin as the owner. Every new table needs an
  explicit GRANT in its migration (ADR-017). Errors are problem+json via `backend/apps/api/problems.py`.
- Risk assets are immutable once released: change backend/rules/policy => new `v<x.y>.yaml`; new model => new `vN` (ADR-020).
  `risk/` stays pure; features come from one function shared by serving, training and replay.
- Never fabricate results: BENCHMARK.md and MODEL_CARD.md only hold numbers produced by repo scripts.
- LLM: provider `mock` by default; real calls only when asked, announced with a cost estimate. Hard caps: $2 all-time,
  $0.25/day (`llm_usage` ledger). Report phase + cumulative LLM cost after every phase (docs/LLM_COSTS.md).
- Every benchmark reports **p50, p93, p97, p99** (user's standing rule). Events are at-least-once: every consumer
  handler must be idempotent and go through the inbox (`process_batch`/`process_once`).

## Workflow
1. Read the relevant docs and the TASKS.md item; restate the task and acceptance before coding.
2. Implement in small steps; add or adjust tests for meaningful behaviour.
3. Run lint, typecheck and tests; fix what you broke. Report actual output, including failures.
4. Update docs (mark Planned vs Implemented) and TASKS.md. Record new decisions as ADRs.
5. Ask before system installs, deleting data, changing settled architecture or adding paid services.

## Commands (verified on Windows 11; `make <target>` is equivalent on Linux/CI)
```powershell
uv sync --directory backend                # install locked deps into backend/.venv
./scripts/dev.ps1 up                       # docker compose up -d --wait (creates .env if missing)
./scripts/dev.ps1 db-role                  # app-role login for volumes created before M1 (once)
./scripts/dev.ps1 migrate                  # alembic upgrade head, as the schema owner
./scripts/dev.ps1 api                      # uvicorn --factory apps.api.main:create_app --reload :8000
./scripts/dev.ps1 register-model           # register backend/models/lr-v2.json and activate it (needed for /readyz; lr-v1 stays registered for replay; lgbm-v3 as shadow, M12)
./scripts/dev.ps1 api-client -Name demo    # create an API client, prints its key once
./scripts/dev.ps1 seed -Name demo          # new client + 30 days of synthetic history (prints its key)
./scripts/dev.ps1 train                    # retrain the model (Linux container on Windows, ADR-021)
./scripts/dev.ps1 train-v2                 # M11: lr-v2 (device features) + with/without comparison
./scripts/dev.ps1 evaluate-models          # M12: challengers, calibration, cohorts, threshold search (ADR-048)
./scripts/dev.ps1 train-challenger         # M12: LightGBM -> models/lgbm-v3.json (pure-Python trees, shadow only)
./scripts/dev.ps1 activate-model -Version v2 -Operator <name>   # M12: switch model, all API processes within 5 s (audited)
./scripts/dev.ps1 rollback-model -Operator <name>                # M12: back to the most recently active other model (a toggle; audited)
./scripts/dev.ps1 verify-decisions         # replay every stored decision; fails on any mismatch
./scripts/dev.ps1 bench-up                 # API in a Linux container (4 workers) on 127.0.0.1:8001
./scripts/dev.ps1 load -ApiKey <key>       # k6 200 RPS / 60 s against the bench API (ADR-022)
./scripts/dev.ps1 workers-up               # outbox-publisher, feature-updater, shadow-scorer (M12) containers (Kafka)
./scripts/dev.ps1 reconcile                # every outbox event in each consumer's inbox; fails on any unpublished or missing
./scripts/dev.ps1 bench-check -Base b1.txt,b2.txt,b3.txt -Runs c1.txt,c2.txt,c3.txt   # M16 (ADR-054): candidate vs a baseline of the SAME session, interleaved (p50/p93/p97/p99); without -Base: the M15 fixed file, a record only
uv run --directory backend python -I scripts/evaluate_real_data.py --data data/ieee-cis [--customer-key card_address_start]   # M16: IEEE-CIS real-data evaluation (data downloaded by the user, git-ignored, never committed; ADR-054)
uv run --directory backend python scripts/eval_investigator.py   # M16: investigator on a new client, mock by default; real: LG_LLM_PROVIDER=openai + --judge-model gpt-5.4-mini --judge-price-in 0.75 --judge-price-out 4.50 (~$0.21; stop the investigator worker first)
uv run --directory backend python -I scripts/fetch_regulations.py --date 2026-12-10   # M16: Regulation E and Z from the eCFR -> backend/corpus/regulations/
uv run --directory backend python scripts/eval_real_corpus.py --out evals/results/m16-real-corpus.json   # M16: shipped retrieval on the regulations (own database ledgerguard_regs) vs golden_v3
uv run --directory backend python scripts/search_thresholds.py [--rule precision]   # M16: threshold search for lgbm-v3 against the serving system (gate 1; --rule precision = second protocol, produced thresholds 1.2)
uv run --directory backend python scripts/model_metrics.py --client-id <uuid> [--truth FILE] [--json FILE]   # M13 weekly metrics; M16 adds intervals, trusted-positive recall, degraded v2, score drift
uv run --directory backend python scripts/retrain_on_labels.py --client-id <uuid> --end <iso time> --truth FILE   # M16: recipes trained on platform labels vs true labels (report only)
./scripts/dev.ps1 replay-dlq -EventId <id> # re-send a dead-lettered event (or -EventId all)
./scripts/dev.ps1 webhook-redeliver -DeliveryId <id> -Operator <name>   # one more attempt for a dead webhook delivery (or all; audited, M9.1)
./scripts/dev.ps1 ingest-corpus            # rag-ingest: corpus + chunks + embeddings for every chunker (idempotent)
./scripts/dev.ps1 eval-rag                 # M8 gate: recursive/hybrid_rerank recall@6 vs backend/evals/baseline.json
./scripts/dev.ps1 eval-rag-matrix          # 16 chunker x retriever configs -> evals/results/m8-matrix.json
uv run --directory backend python scripts/eval_faithfulness.py   # faithfulness (mock $0; real: LG_LLM_PROVIDER=openai + --judge-model/--judge-price-in/out, ~$0.06 per 60 questions)
cd backend/apps/web; npm run dev -- -H 127.0.0.1 -p 3001   # M9 dashboard (see docs/M9_WALKTHROUGH.md)
cd backend/apps/web; npx playwright test                    # M9 end-to-end flow, recorded (needs the stack + seeded users)
uv run --directory backend python scripts/seed_dashboard_users.py --tenant-a <uuid>   # Supabase users (.env.supabase-admin)
uv run --directory backend python scripts/demo_payments.py --api-key <key>           # risky payments -> cases
./scripts/dev.ps1 demo-setup               # ADR-055: demo merchant client + synthetic history + live stream (once; prints LG_DEMO_TENANT_ID)
./scripts/dev.ps1 demo-merchant            # ADR-055: live demo traffic + attacks, switched from the console's Overview (demo-analyst@example.com)
cd backend/apps/web; node scripts/record-demo.mjs   # ADR-055: scripted 1080p demo recording + scenes.md (docs/DEMO_VIDEO.md)
uv run --directory backend python scripts/show_case_trail.py <case-id>               # decisions, actions, audit, events
./scripts/dev.ps1 rag-up                   # M8.1 retrieval service (models loaded once) on 127.0.0.1:8002
./scripts/dev.ps1 rag-bench                # service latency over HTTP on golden v1, p50/p93/p97/p99 (needs rag-up);
                                           # other sets: docker compose --profile rag run --rm rag-bench /opt/venv/bin/python scripts/bench_rag_service.py --url http://rag:8000 --golden evals/golden_v2.yaml --out evals/results/FILE.json
./scripts/dev.ps1 rag-cold-start           # service cold start, 3 runs
uv run --directory backend python scripts/bootstrap_intervals.py <result.json...>       # 95 % bootstrap intervals
uv run --directory backend python scripts/sample_claims_for_review.py score             # judge vs human labels
uv run --directory backend python -m apps.worker llm-spend          # cumulative LLM spend (budget: $2 total)
uv run --directory backend python scripts/import_llm_ledger.py      # import docs/handoff/llm_usage.csv (new machine; --export FILE to write)
uv run --directory backend python scripts/demo_investigation.py      # M4 demo; --real uses OpenAI (costs money)
uv run --directory backend python scripts/mint_dev_jwt.py --role analyst --tenant-id <uuid>   # dev analyst token
uv run --directory backend python scripts/webhook_receiver.py --secret <whsec_...>         # webhook stub :9009
./scripts/dev.ps1 test-linux               # FULL suite in Linux (pinned; the Kafka + sklearn tests also run natively on this PC since 2026-12-09, ADR-021)
./scripts/dev.ps1 worker-janitor           # purge expired idempotency keys (loop; --once via python -m)
./scripts/dev.ps1 test                     # pytest (unit + Testcontainers integration; needs Docker)
./scripts/dev.ps1 test-unit                # pytest -m "not integration"
./scripts/dev.ps1 lint                     # ruff check + ruff format --check
./scripts/dev.ps1 typecheck                # mypy (strict)
./scripts/dev.ps1 down                     # stop stack (data kept); down-volumes deletes data
# Docker reset / rebuild after cleaning disk space: docs/DOCKER_RESET.md (export the LLM ledger first)
```
New migration: `uv run --directory backend python -m alembic -c migrations/alembic.ini revision --autogenerate -m "msg"`, then review it.
Python lives in `backend/` (run `uv` with `--directory backend`; `dev.ps1`/`make` do this for you). Map of the code: `docs/CODEBASE_MAP.md`.

## Supabase (MCP + skills, committed so every machine gets them)
- `.mcp.json` configures the Supabase MCP server for this project; `.claude/skills/` holds the `supabase`,
  `supabase-server` and `supabase-postgres-best-practices` skills. On a new machine: run `claude` in a regular terminal,
  `/mcp` -> supabase -> Authenticate (one-time browser login). Never put Supabase keys or passwords in the repo.

## Local ports
API 8000 · Dashboard 3001 · Postgres **55432** · Redis 6379 · Redpanda 19092 · Console 8080 · Prometheus 9090 · Grafana 3000 · OTLP 4317/4318
