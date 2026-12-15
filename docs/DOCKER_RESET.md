# Resetting Docker and rebuilding LedgerGuard

Written 2026-12-14 (during M16), when Docker used about 50 GB on a nearly full C: drive. This
file says what can be deleted, what to save first, and how to bring the stack back. Everything
the project needs to rebuild is in git, except `.env` and the items in "Save first".

## Before you clean
1. **No benchmark, gate or test is running.** Check with `docker compose ps` and ask the Claude
   session. During M16 the promotion gates 2 and 3 need the current database, so clean only
   after they are recorded in TASKS.md.
2. **Save first** (both are small and go into git):
   - LLM spend ledger: `uv run --directory backend python scripts/import_llm_ledger.py --export ../docs/handoff/llm_usage.csv`.
     Without it the $2 budget guard starts again at $0. Last export: 2026-12-14, 718 rows, **$0.388189**.
   - Note which model is active (`GET /v1/risk/config`, or the Models page), so the rebuild can
     restore it.
3. `.env` is not in Docker, so cleaning Docker leaves it alone. The IEEE-CIS data
   (`backend/data/`), the regulation text (`backend/corpus/regulations/`) and the human-review
   CSVs are plain files and are not affected either.

## What uses the space (measured 2026-12-14)
| Item | Size | Ours? | Lost on delete | Comes back with |
|---|---|---|---|---|
| Build cache | 20.6 GB | shared by every project | nothing that matters | any `docker build` (slower first build) |
| Volume `ledgerguard_pg_data` | 14.1 GB | yes | every database row: benchmark pools, decisions, cases, audit, LLM ledger, `ledgerguard_regs` | the steps below; the ledger from the CSV |
| Volume `ledgerguard_redpanda_data` | 2.2 GB | yes | event topics (already applied to Postgres) | `up` |
| Images `ledgerguard-app`, `-rag`, `-ml` | 3.9 GB | yes | nothing | `bench-up`, `rag-up`, `train` |
| Pulled images (postgres/pgvector, redpanda, grafana, k6, …) | about 6 GB | yes | nothing | pulled again by `up` / `bench-up` |
| `ledgerguard-uv-cache`, redis, prometheus, grafana volumes | under 1 GB | yes | caches and dashboards' history | `up` |
| `astra-*`, `sentrilog_*`, `temporalio/*`, `minio/*`, `qdrant/*` | about 5 GB | **no, other projects** | their data | not this repo: leave them unless you mean to |

**Lost for good on a reset** (the result files and docs in git keep the numbers): the seeded
benchmark pools and their API keys, the M9 demo cases and audit trails, the model-metrics
snapshots behind the Models page, and the `m16-*` test clients. A new run makes new ones.

## Clean (LedgerGuard only)
Run from the repo root, in PowerShell:
```powershell
docker compose --profile bench --profile workers --profile rag --profile screenshots down -v --remove-orphans
docker volume rm ledgerguard-uv-cache
docker image rm ledgerguard-app:local ledgerguard-rag:local ledgerguard-ml:local
docker builder prune -af          # build cache of every project; all of it is rebuildable
```
`down -v` deletes only this project's volumes (`ledgerguard_*`). Avoid
`docker system prune -a --volumes` unless the other projects' data can go too.

**If C: does not get its space back:** Docker Desktop keeps its data in a WSL disk file that does
not always shrink. Docker Desktop → Troubleshoot → "Clean / Purge data" empties it (this deletes
**every** project's images and volumes). Or compact the file: quit Docker Desktop, run
`wsl --shutdown`, then compact `docker_data.vhdx` with `diskpart` (`select vdisk file=<path>`,
`compact vdisk`). The file's path depends on the Docker Desktop version; check it under
Settings → Resources → Advanced before compacting.

## Rebuild
In order, from the repo root (Windows: `./scripts/dev.ps1 <target>`; Linux: `make <target>`):
1. `up`. Starts Postgres, Redis, Redpanda and the observability stack. A new `pg_data` volume runs
   the app-role init script itself, so `db-role` is not needed.
2. `migrate`.
3. `uv run --directory backend python scripts/import_llm_ledger.py`. Then
   `uv run --directory backend python -m apps.worker llm-spend` must print the total of the last
   export (**$0.388189** as of 2026-12-14).
4. `register-model`. Registers `lr-v1`, `lr-v2` (active) and `lgbm-v3` (shadow). If `v3` was
   active before the reset, run `activate-model -Version v3 -Operator <name>` afterwards.
5. `ingest-corpus`, then `eval-rag` (must pass), then `rag-up` if the retrieval service is
   needed.
6. `bench-up` (builds `ledgerguard-app:local`) and `workers-up` when benchmarks or workers are
   needed. Each benchmark seeds its own client (`seed`, or the seeding step named in
   BENCHMARK.md for that run).
7. Real-text retrieval only: `scripts/eval_real_corpus.py` recreates `ledgerguard_regs` by itself.
8. Check: `curl http://127.0.0.1:8000/readyz` (host API) or `:8001/readyz` (bench API) returns
   `"status":"ready"`, then `lint`, `typecheck` and `test`.

The first `bench-up` and `rag-up` after `builder prune` take longer, because nothing is cached.
