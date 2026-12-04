LedgerGuard, my payment-risk platform, is at **v0.1.0**. Milestone 6 added no features. It broke things on purpose.

Under 200 requests/second, a chaos script stops Redis, SIGKILLs the event publisher and a consumer, kills every database connection and locks a table for 2 seconds. Then it counts: every event published and processed exactly once, 892,881 events in the last run, 0 lost. 33 of 35,837 requests got a retry-safe 503 while the table was locked. Every row of the failure matrix now has a test or a drill behind it.

The drills found real bugs:
🔌 With Redis down, every request paid for a failing DNS lookup that no socket timeout bounds. p99 went to 2 seconds. A circuit breaker that lets exactly one probe through keeps p99 at ~100 ms while Redis is gone.
📬 A 20-second Redis outage sent healthy events to the dead-letter queue, because the consumer treated "dependency down" like "bad message". Now it pauses instead. Same for "too many DB connections".
🔭 Tracing every request cost 15–25 ms of p99. 10% sampling fixed it; metrics still see everything.

The scaling questions were answered with load tests, not opinions:
✅ PgBouncer: 3 API replicas hit Postgres's connection limit (39% errors at 600 RPS). Through the pooler: 0 errors.
⏸️ Partitioning: at 11× the data, hot-path latency didn't move. Deferred; retention for the event bookkeeping instead.
⏸️ Read replicas: reads cost 13–15 ms at p99 and Postgres had headroom. Deferred, with a trigger written down.

Hot path at 200 RPS on 1M+ rows: p50 ~13 ms, p99 ~50 ms. LLM spend so far: half a cent of a $2 budget.

🔗 github.com/ynitin2004/LedgerGuard

#SystemDesign #ChaosEngineering #BackendEngineering #Postgres #Observability
