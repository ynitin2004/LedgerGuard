# 2026-12-09: M12 re-measure (docs/BENCHMARK.md)

Each `<label>.txt` is the ANSI-stripped k6 summary of one run against the bench API (`./scripts/dev.ps1 bench-up`), followed by
the Postgres counter deltas during the run and the per-stage p50/p99 of `decision_stage_duration` from Prometheus over the
run window. `run.sh` produced them: `LOAD_API_KEY=<key> [LOAD_DEVICES=N] [LOAD_ANALYST_TOKEN=<jwt>] [LOAD_CASES=N] ./run.sh <label> [script.js]` (`related.js` needs the token, and `LOAD_CASES` at least the tenant's case count to sample every case). The `disk_reads` value in the run files counts blocks read from outside shared buffers (`heap_blks_read + idx_blks_read`); some may have come from the OS cache.
`switch1.activation.log` is the output of the two `activate_model.py` commands run during `switch1`.

| Runs (in time order) | Script | Condition |
|---|---|---|
| `iso_warm`, `iso1`–`iso3` | `transactions.js` | API, publisher, feature-updater, shadow-scorer, model watcher (5 s); investigators and webhook sender stopped |
| `off_warm`, `off1`–`off3` | `transactions.js` | as above with the shadow-scorer stopped and `LG_MODEL_REFRESH_S=0` |
| `on_warm`, `switch1` | `transactions.js` | both back on; `switch1` activates v1 at about 22 s and rolls back at about 44 s |
| `dev_warm`, `dev1`–`dev5` | `transactions.js`, `LOAD_DEVICES=1800` | as `iso` |
| `iso4`, `iso5` | `transactions.js` | as `iso`, after the device runs |
| `rel_warm`, `rel1`–`rel3` | `related.js` | as `iso`; analyst token for the m12-shadow tenant; `rel_warm` sampled 1,000 cases, the others all 1,805 |
| `back_warm`, `back1`–`back3` | `transactions.js` | as `iso` plus 4 investigators and the webhook sender (mock LLM) |

The `*.json` k6 exports went to `load/results/` (git-ignored).
