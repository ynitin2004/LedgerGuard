# apps/worker/

One entrypoint, `python -m apps.worker <role>`, whose role is chosen on the command line. Kafka roles run in the app image (`docker compose --profile workers up -d`), because confluent-kafka cannot load on the primary Windows PC (ADR-022).

| Role | What | Status |
|---|---|---|
| `janitor` | Purge expired idempotency records in batches (`--once`, `--interval`, `--batch-size`) | **Implemented (M1)** |
| `outbox-publisher` | Outbox → `txn.events` (SKIP LOCKED batches, idempotent producer; run as many as needed) | **Implemented (M3)** |
| `feature-updater` | `txn.events` → Redis velocity windows; batch inbox, retry/DLQ; scale up to 6 replicas | **Implemented (M3)** |
| `shadow-scorer` | `transaction.evaluated` → the shadow model's score of the stored snapshot, appended to `shadow_scores`; inbox, retry/DLQ like every consumer; re-reads the shadow model every 30 s (events processed without one, including up to 30 s after one is registered, are not scored later); never writes a decision (ADR-048); started by `workers-up`/`bench-up` and checked by `reconcile`. On a stack that ran before M12, `reconcile` lists events older than both the topic retention (7 days) and the scorer's first event as not checked: the scorer could never read them | **Implemented (M12)** |
| `replay-dlq` | `--event-id <id>` or `--all`: send dead-lettered events back through the retry topic | **Implemented (M3)** |
| `reconcile` | Every published outbox event must be in each consumer's inbox (feature-updater, shadow-scorer), counted as missing events, not compared counts (M12: the janitor purges old outbox rows, inbox rows stay); events a consumer could never read (published before the 7-day topic retention and before its first event) are listed as not checked, and the RECONCILED line then says *every checked event*; the inbox primary key rules out double processing; `--strict` exits 1 unless nothing is unpublished or missing | **Implemented (M3; set inclusion M12)** |
| `investigator` | Opens a case per review/decline event (inbox) and summarises open cases with the LLM (leases, budget caps) | **Implemented (M4)** |
| `investigate-once` / `case` / `llm-spend` | Summarise N open cases and exit / print a case / print cumulative LLM spend | **Implemented (M4)** |
| `webhook-sender` | Fans out `transaction.*` events to endpoints (inbox) and delivers signed requests with retries (10 s, 1 min, 5 min, 30 min, then dead) | **Implemented (M5)** |
| `rag-ingest` | Corpus ingestion | Planned (M7) |
