# load/

k6 load tests, run from the pinned `grafana/k6:1.7.0` image (ADR-010); nothing is installed on the host.

```bash
make up migrate register-model
make seed NAME=k6                      # prints an API key; 2,000 customers with 30 days of history
make bench-up                          # API in a Linux container, 4 workers (ADR-022)
LOAD_API_KEY=<key> make load           # 200 RPS for 60 s; LOAD_RATE / LOAD_DURATION override
```
Windows: `./scripts/dev.ps1 seed -Name k6`, `./scripts/dev.ps1 bench-up`, `./scripts/dev.ps1 load -ApiKey <key>`.

The suite (M6); every run reports p50 / p93 / p97 / p99 and saves `results/<scenario>-latest.json`:

| Scenario | Runner | What it does |
|---|---|---|
| `hot` | `make load` / `dev.ps1 load` | `transactions.js`: `POST /v1/transactions`, 200 RPS for 60 s; thresholds p99 < 100 ms, errors < 1 % |
| `mixed` | `make load-mixed` / `dev.ps1 load -Scenario mixed` | `mixed.js`: 160 writes/s + 30 merchant reads/s + 10 analyst queue pages/s (mints a dev analyst JWT for the key's tenant) |
| `soak` | `make load-soak` / `dev.ps1 load -Scenario soak` | `transactions.js` at 100 RPS for 10 min |
| `related` | `docker compose --profile bench run --rm --no-deps k6 run /load/related.js` with `LOAD_ANALYST_TOKEN` (`scripts/mint_dev_jwt.py --role analyst --tenant-id <uuid>`) | `related.js` (M11): pages through the tenant's case queue (up to `LOAD_CASES`, default 1000), then `GET /v1/investigations/{id}/related` at `LOAD_RATE` (default 200/s) |
| chaos | `make chaos` / `dev.ps1 chaos` | `../scripts/chaos.py`: hot-path load while Redis, the publisher, a consumer and DB connections fail; then reconciles (FAILURE_MATRIX) |
| scale | `python scripts/scale_test.py --replicas N --rate R [--pgbouncer]` | N API replicas (`infra/bench/scale.yml`), direct or via PgBouncer; reports peak Postgres connections (ADR-026/029) |

`lib.js` holds the shared payment generator. `LOAD_DEVICES=N` (M11) adds `device_id` `dev_<customer % N>` to 4 of 5 payments, so the hot path runs the device-link query; with N below the customer count some devices are shared. The default 0 sends none, as before M11. `LOAD_CUSTOMERS=N` (M15) sets the pool k6 draws from (`cus_00000..`); seed a client with at least as many customers (`seed_history.py --customers N`). The default 2,000 flags nearly every payment at 200 RPS; 20,000 starts near 13 % and rises as a session fills the one-hour velocity windows (ADR-053). `python scripts/bench_regression.py check <3+ summaries>` compares runs with `load/benchmarks/baseline.json`. `BASE_URLS` (comma-separated) spreads VUs across replicas, because k6 keeps its connections to whichever address it resolved first.

- `results/`: scratch output (git-ignored).
- M3 event drills (stack with `make bench-up`): run a load while `docker compose kill -s SIGKILL outbox-publisher` (and/or `feature-updater`), restart with `docker compose --profile bench start <service>`, then `make reconcile`. For drain rate: stop `feature-updater`, run a 60 s load, start N replicas with `docker compose --profile bench up -d --no-build --scale feature-updater=N feature-updater`, and time until lag is 0.
- `benchmarks/<date>-<milestone>/`: k6 summaries behind every number in docs/BENCHMARK.md.
