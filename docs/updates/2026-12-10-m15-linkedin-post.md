I wrote a benchmark regression check, fixed its rule before measuring, and it flagged code that hadn't changed.

Milestone 15 of LedgerGuard, my payment-risk side project: reliability. The rule: fail on any error or dropped request, or a median p99 more than 25% above the baseline or above 100 ms. The baseline is three clean runs from an earlier milestone.

Runs of that same commit, 20 minutes later with more history in the database, already fail it. So do this milestone's runs (p50 13.5–14.2, p93 23.0–30.4, p97 33.0–52.9, p99 66.5–88.7 ms), which met the 100 ms target in 3 of 3. A 25% tolerance against one good session is tighter than my machine's run-to-run spread. I kept the rule as written; whether to widen it or re-measure the baseline next to each candidate is still an open decision.

The second finding is also not a clean win. With the AI investigators on the same host as the payment API, I capped them at 1 CPU under a more realistic load. Capped, p99 stayed under 100 ms in 3 of 3 runs; uncapped, 1 of 3 and then 0 of 3. But the share of flagged payments rose from 13% to 48% during the session, as the repeated runs filled the customers' one-hour velocity windows. Three runs per condition with that confound is a direction, not a proof, so the cap stays optional and off. Full percentiles are in BENCHMARK.md.

What did land:
📜 Contract tests: every released event version has a frozen shape, and all four consumers and the producers are checked against it.
🔁 Merchants can list their webhook deliveries and redeliver a dead one through the API. Never twice: 8 concurrent requests schedule exactly one attempt. Every redelivery is audited.
💥 Failure drills for the newer consumers: the shadow scorer killed under 200 requests/s in a chaos drill, every checked event processed exactly once and none dead-lettered; four more failures verified by tests.

The bug I liked most came from a code-review finding. My query-plan tests ran a plain EXPLAIN, which always gets a plan for the given values. A cached prepared statement can end up with a generic plan instead. Testing that plan showed two older queries (the case lease and the LLM spend sum) losing their partial indexes. Their constant filters are now SQL literals.

All data is synthetic.

LLM spend this milestone: $0.000000 (the project total is still $0.183083 of $2).

🔗 github.com/ynitin2004/LedgerGuard

#Reliability #PostgreSQL #Python
