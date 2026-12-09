# 2026-12-08: finding the M9.1 hot-path tail regression (ADR-050)

Every `*.txt` here is the ANSI-stripped k6 summary of one 200 RPS / 60 s run of `load/transactions.js`
against the bench API (`./scripts/dev.ps1 bench-up`, 4 uvicorn workers), demo-merchant key. `runload.sh` is the helper
that ran them: one k6 run plus a snapshot of the Postgres counters before and after it. The first four runs (`warmup`,
`base1`, `base2`, and a failed path-conversion attempt) used an earlier version that printed the raw counters instead of
the deltas; the deltas below were computed from those raw values.

## Run map (in time order)

| Runs | Postgres | Workers on the same host | Note |
|---|---|---|---|
| `warmup`, `base1`–`base5` | stock (`shared_buffers` 128 MB, `max_wal_size` 1 GB, `checkpoint_timeout` 5 min) | none (M6 conditions) | |
| `tunewarm`, `tune1`–`tune5` | sized (ADR-050) | none (M6 conditions) | warm-up after the Postgres restart |
| `tuneback1`–`3` | sized | 4 investigators + webhook sender, Kafka catch-up of about 130k events | |
| `fixback1`–`3` | sized + lease and budget indexes | same, catch-up and summary backlog | |
| `fix2backwarm`, `fix2back1`–`3` | sized + all 0011 indexes, `shm_size` 1 GB | same | warm-up after the Postgres restart |
| `statsrun` | as above | same | container CPU sampled during the run |
| `statsiso`, `prof` | as above | none | `prof`: py-spy on two API workers during the run |
| `drain1`–`3` | as above | investigators draining about 220k open cases | |
| `waits` | as above | same | wait events sampled during the run |
| `paced1`–`4` | as above | same, summaries capped at 5 per second per worker (rejected) | |
| `api8w1`–`3` | as above | same | API with 8 uvicorn workers |
| `asyncdiag` | as above + `synchronous_commit = off` for this run only | same | diagnostic, reverted after the run |
| `iso_now`, `only_webhook`, `only_invest` | as above | none / webhook sender only / investigators only | database grown to about 7.7 GB by the runs above |

With workers on the same host (`tuneback`, `fixback`, `fix2back` 1–3, `statsrun`, `drain`, `waits`, `paced`, `api8w`,
`asyncdiag`, `only_invest`: 24 runs), p99 ranged from 184.7 ms (`tuneback2`) to 2,130 ms (`fix2back2`); the target was
met in none of them.

## Postgres counters during each run (deltas, copied from the helper's output)

`backend_writes` = `pg_stat_bgwriter.buffers_backend` (dirty pages written by request backends themselves);
`ckpt_writes` = `buffers_checkpoint`; `checkpoints` = timed + requested; `disk_reads` = heap + index block reads
outside the buffer pool; `wal_fpi`, `wal_MB` from `pg_stat_wal`.

| Run | backend_writes | bgwriter_clean | ckpt_writes | checkpoints | disk_reads | wal_fpi | wal_MB |
|---|---|---|---|---|---|---|---|
| warmup | 77,056 | 29,501 | 0 | 0 | 112,634 | | |
| base1 | 54,998 | 30,323 | 2,144 | 1 | 80,741 | | |
| base2 | 70,052 | 30,529 | 151 | 0 | 95,345 | | |
| base3 | 57,677 | 29,580 | 5 | 0 | 141,574 | 6,234 | 90 |
| base4 | 55,281 | 29,683 | 2,539 | 1 | 81,814 | 37,189 | 273 |
| base5 | 63,958 | 30,340 | 124 | 0 | 132,105 | 18,805 | 167 |
| tunewarm | 0 | 0 | 0 | 0 | 50,443 | 44,141 | 267 |
| tune1 | 0 | 0 | 0 | 0 | 38,371 | 9,103 | 99 |
| tune2 | 0 | 0 | 0 | 0 | 3,185 | 2,800 | 71 |
| tune3 | 0 | 0 | 0 | 0 | 103,138 | 28,727 | 148 |
| tune4 | 0 | 0 | 0 | 0 | 6,625 | 538 | 64 |
| tune5 | 65,536 | 0 | 0 | 0 | 472 | 167 | 62 |

`tune5`'s 65,536 is an exact power of two with no bgwriter or checkpoint activity beside it; it is reported as read.

## The forced checkpoint during the M9.1 re-measure (Postgres log, 2026-12-07)

```
11:58:07.745 UTC LOG:  checkpoint starting: wal
11:59:18.796 UTC LOG:  checkpoint complete: wrote 5915 buffers (36.1%); ... write=70.280 s, sync=0.344 s, total=71.051 s; ... distance=540684 kB
```
The M9.1 isolated run 3 ran from about 11:58:39 to 11:59:39. `pg_stat_user_tables` showed `outbox_events` last
autovacuumed at 11:59:02 and `transactions` at 11:57:41 that day.

## Worker queries before and after migration 0011 (EXPLAIN ANALYZE on the dev database)

| Query | Before | After |
|---|---|---|
| Case lease (`lease()` predicate, `LIMIT 10 FOR UPDATE SKIP LOCKED`) | full scan and sort of the case table (60 sequential scans reading 11.35 M rows in 20 s with a backlog) | Index Scan using `ix_investigation_cases_claimable`, 92 buffers, 0.175 ms |
| Budget total `sum(cost_usd)` | Seq Scan, 1,701 buffers, 15.4 ms (122,041 rows) | Index Only Scan using `ix_llm_usage_paid`, 0.305 ms (367 rows) |
| Budget today `sum(cost_usd) ... created_at >= today` | Seq Scan, as above | Index Only Scan using `ix_llm_usage_paid`, 0.014 ms |
| Merchant baseline (count, median, customer count, 30 days) | Bitmap Heap Scan on `ix_transactions_merchant_id_created_at`, 3,728 buffers, 14.0 ms | Index Only Scan using `ix_transactions_client_merchant_created_at`, 497 buffers, 1.3 ms (before the visibility map was set by VACUUM) |
