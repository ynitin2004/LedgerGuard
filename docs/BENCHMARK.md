# Benchmarks

This file only ever contains numbers produced by scripts in `load/`, with the environment and method recorded next to them. Numbers are never estimated or copied from elsewhere.

## Targets (from the plan)
| Scenario | Target | Milestone | Status |
|---|---|---|---|
| `POST /v1/transactions` hot path, local | 200 RPS, p99 < 100 ms, error rate < 0.1 % | M2 (first run), M6 (suite) | **M16 breaking point (realistic profile, isolated): holds at 200 RPS, breaks at 300 RPS (p99 676 ms); with the investigator on the same host 2 of 3 uncapped, 1 of 3 with a case-opening cap (not kept). Met (M2, M3, M5, M6), 3 of 3 runs each; M12 re-measure 5 of 5 (4 of 5 with device IDs); not met with the investigators on the same host (ADR-050); M15: 3 of 3 isolated, with the investigators 3 of 3 only when they are CPU-capped on a realistic load (ADR-053)** |
| Failure matrix under load: no loss, no double processing, bounded latency | reconciled counts | M6 | **Met (M6 chaos drill; M15 drill with the shadow-scorer killed too)** |
| Event pipeline: no loss, no double processing under publisher/consumer kills | reconciled counts | M3 | **Met (M3)** |
| Retrieval baseline (tsvector) recall@6 | measured, no target | M7 | **Measured (M7): 0.800 (`or`), hit@6 0.933; pgvector not justified (ADR-040)** |
| RAG recall@6 vs baseline | improvement recorded; CI fails on > 3-pt regression | M8 | — |

## Standing rule
Every hot-path run reports **p50, p93, p97 and p99** (plus p90/p95/max), on every milestone that touches the request path.

## Results

### 2026-12-14: M16 breaking point, realistic profile (ADR-054 §5)
**Code:** commit `284ee1a` plus the uncommitted M16 changes (API image built from the working tree at 06:46 UTC); `bench-up` (4 uvicorn workers), sized Postgres (ADR-050). k6 `grafana/k6:1.7.0`, constant arrival rate, 60 s per step. Evidence: `load/benchmarks/2026-12-14-m16/` (`steps.sh`, `run.sh`, one `.txt` per run with the k6 output, decision mix, Postgres counters and per-stage p50/p99).
**Condition:** isolated (investigator and webhook-sender stopped; outbox-publisher, feature-updater, shadow-scorer running). A new client seeded with **40,000 customers** (1,891,409 payments over 30 days, 88 s), used for the warm-up and every step (ADR-054 §5 as amended before the run, when the host had 13 GB of free disk; 9.3 GB were left after this pool was seeded).
**Rule (fixed before the run):** a step breaks at p99 ≥ 100 ms, failed requests ≥ 0.1 %, or any dropped iteration.

| Run | Rate | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max | Flagged | Worst stage p99 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| warm-up | 200 | 11,988 | 0 | 13 | **15.0** | **34.3** | **84.2** | **349.9** | 867 | 12.9 % | persist 11.9 |
| step200 | 200 | 12,002 | 0 | 0 | **14.4** | **26.6** | **37.5** | **77.1** | 375 | 12.7 % | persist 11.6 |
| step300 | 300 | 17,927 | 0 | **75** | **19.7** | **278.3** | **455.9** | **676.2** | 2,476 | 13.2 % | **idempotency 613.5**, persist 179.7 |

**Holds to 200 RPS, breaks at 300 RPS, on this laptop.** One run per step, as the protocol says, so the edge is somewhere between 200 and 300 and could move run to run. At 300 RPS the median barely moved (14.4 → 19.7 ms) while the tail went to 676 ms. The slow stages are the ones that wait on Postgres (idempotency insert, persist, commit), so the database on this machine is the limit, not the Python workers. The flag rate stayed at 13 % across the session: the 40,000-customer pool did not fill the velocity windows. The warm-up (first run on a cold cache: 306,931 reads outside shared buffers against 43,082 in step200) missed the target on its own, as M15's warm-ups did. M10 repeats this on the EC2 host.

### 2026-12-14: M16 promotion gate 2, `lgbm-v3` against `lr-v2` on the hot path (ADR-054 §1)
**Code and pool:** working tree with per-model thresholds and tree activation (API image rebuilt 08:44 UTC); the breaking point's 40,000-customer client. Isolated (investigator and webhook-sender stopped), realistic profile, 200 RPS for 60 s. Evidence: `gate2.sh`, `gate2_*.txt` in `load/benchmarks/2026-12-14-m16/`; each file ends with the rules/model/thresholds triple of every decision made during the run.
**Rule (fixed before the run):** `v3` passes with p99 < 100 ms, no failed request and no dropped iteration in 3 of 3 runs, and `bench_regression.py compare` passing against the `v2` runs of the same session.
**Deviation:** the session stopped during the last run (09:26 UTC) and Docker Desktop then hung. That run (`gate2_v3_3`) was repeated alone at 11:06 UTC, after a Docker restart, without a warm-up. The outcome was already decided by the two earlier `v3` runs.

| Run | Served by | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | Flagged | Model stage p50 / p99 | Worst stage p99 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| warm-up | v2, thr 1.1 | 12,002 | 0 | 0 | **13.2** | **23.9** | **38.8** | **153.7** | 9.7 % | 0.1 / 0.2 | persist 11.6 |
| v2 run 1 | v2, thr 1.1 | 11,975 | 0 | **26** | **13.8** | **54.0** | **284.7** | **572.4** | 9.3 % | 0.1 / 0.4 | idempotency 224.4 |
| v3 run 1 | v3, thr 1.2 | 12,001 | 0 | 0 | **14.0** | **29.6** | **55.3** | **100.6** | 10.3 % | 0.7 / 1.1 | persist 19.5 |
| v2 run 2 | v2, thr 1.1 | 12,001 | 0 | 0 | **13.1** | **24.4** | **38.6** | **85.4** | 11.2 % | 0.2 / 0.2 | persist 13.7 |
| v3 run 2 | v3, thr 1.2 | 12,002 | 0 | 0 | **15.7** | **70.5** | **200.2** | **437.9** | 10.6 % | 0.7 / 1.9 | persist 48.9 |
| v2 run 3 | v2, thr 1.1 | 12,002 | 0 | 0 | **12.5** | **23.0** | **33.3** | **66.0** | 9.9 % | 0.1 / 0.2 | persist 13.7 |
| v3 run 3 (repeated) | v3, thr 1.2 | 11,960 | 0 | **42** | **18.1** | **70.0** | **274.3** | **583.2** | 8.8 % | 0.5 / 1.2 | persist 58.7 |
| **median v2 / v3** | | | | | **13.1 / 15.7** | **24.4 / 70.0** | **38.6 / 200.2** | **85.4 / 437.9** | | | |

**Gate 2 failed, so `lgbm-v3` stays the shadow.** `v3` missed the p99 target in all three runs, and its median p99 is five times `v2`'s. Scoring the trees costs about 0.5–0.7 ms per decision at the median (1–2 ms at p99) against 0.1–0.2 ms for logistic regression. The measured stages of `v3` runs stay under 60 ms at p99, so most of the extra tail is spent outside them, probably as queueing in the four API workers. These runs do not show where. `v2` also missed once (run 1), so this host's database adds its own noise; still, `v3` was slower at p93 and above in two of the three interleaved pairs (pair 1 is the exception, where `v2` had its worst run), and its medians are higher at every percentile. `bench_regression.py compare` with the `v2` runs as the baseline also fails: candidate median p99 437.9 ms against a baseline median of 85.4 ms, and 42 dropped iterations in run 3. Making the tree scorer cheaper (for example, compiled or vectorised scoring), or giving the API more CPU, would come before another attempt.

### 2026-12-14: M16 promotion gate 3, decision replay (ADR-054 §1)
`./scripts/dev.ps1 verify-decisions` on the benchmark database after gate 2, 1,645 s: **1,890,036 decisions replayed, 0 mismatches**. 1,890,007 engine decisions reproduced exactly, among them all 42,778 made by `v3` with thresholds 1.2 in gate 2 (including the run cut short at 09:26), and 29 analyst overrides verified against the decisions they override. This supersedes the M9.1 replay of 1,037,781 below as the latest full replay.

### 2026-12-14: M16 cap on case opening, investigator on the same host (ADR-054 §5)
**Code and pool:** as the breaking point above (same image, same 40,000-customer client). Started at 08:03 UTC, one hour after the last step, so the one-hour velocity windows were empty. Evidence: `cap.sh`, `cap_warm.txt`, `uncapped1-3.txt`, `capped1-3.txt` in `load/benchmarks/2026-12-14-m16/`.
**Condition:** investigator running on the same host with the **mock** LLM and no CPU cap; webhook-sender stopped. Before each run the investigator is restarted in that run's mode and its backlog drained to 0. Order: one uncapped warm-up, then uncapped and capped interleaved three times, 200 RPS for 60 s each. Cap = `LG_INVESTIGATOR_MAX_CASES_PER_S=20`.
**Rule (fixed before the run):** a run meets the target at p99 < 100 ms, errors < 0.1 % and no dropped iteration; the cap is kept only if 3 of 3 capped runs meet it.

| Run | Cap | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max | Flagged | Worst stage p99 | Backlog after |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| warm-up | none | 12,002 | 0 | 0 | **14.0** | **25.0** | **43.5** | **133.5** | 562 | 11.5 % | persist 11.3 | 0 |
| uncapped1 | none | 12,001 | 0 | 0 | **13.9** | **23.5** | **32.7** | **62.7** | 215 | 11.6 % | persist 12.8 | 0 |
| capped1 | 20/s | 12,002 | 0 | 0 | **13.0** | **22.6** | **34.5** | **91.3** | 386 | 12.5 % | persist 11.8 | 4,901 |
| uncapped2 | none | 12,002 | 0 | 0 | **12.8** | **18.9** | **23.1** | **39.9** | 176 | 12.2 % | persist 10.9 | 0 |
| capped2 | 20/s | 11,991 | 0 | **11** | **13.2** | **31.3** | **74.1** | **378.7** | 895 | 12.3 % | **idempotency 150.6**, persist 88.6 | 4,640 |
| uncapped3 | none | 12,001 | 0 | 0 | **14.6** | **36.5** | **76.8** | **189.3** | 385 | 12.5 % | persist 32.9 | 0 |
| capped3 | 20/s | 12,002 | 0 | 0 | **14.6** | **30.9** | **50.9** | **104.3** | 393 | 12.4 % | persist 16.6 | 4,451 |

**The cap is not kept.** Capped runs met the target in **1 of 3** (91.3, 378.7, 104.3 ms), uncapped runs in **2 of 3** (62.7, 39.9, 189.3 ms). The cap did not protect the tail, and it left 4,451–4,901 events waiting after each run (case opening falls minutes behind). Two things this set shows that M15 could not:
- **On the realistic profile the uncapped investigator keeps up.** At a 12 % flag rate its backlog was 0 at the end of every uncapped run, so it is not starved for CPU the way it was at M15's 70–88 % flag rate.
- **The misses come in both arms and sit in the Postgres stages** (idempotency, persist), the same stages that broke at 300 RPS. They look like this host's database tail rather than the investigator.

The investigator ran on the mock LLM; a real LLM adds network waits, not CPU, so this is the CPU side only. `LG_INVESTIGATOR_MAX_CASES_PER_S` stays in the code with default 0 (off); the CPU cap (ADR-053) or separate resources stay the answer, and M10 measures this on a host with its own database disk.

### 2026-12-14: M16 retrieval on real text (Regulation E and Z, golden v3; ADR-054 §4)
**What:** the shipped retrieval configuration (`recursive/hybrid_rerank`: bge-small embeddings, MiniLM reranker over 15 candidates, kind routing on), unchanged and evaluated **once**, on a corpus it was never tuned for. Plain lexical search over the same chunks is reported beside it. Script `scripts/eval_real_corpus.py`; result `backend/evals/results/m16-real-corpus.json`, intervals `m16-real-corpus-intervals.json` (10,000 resamples over questions, seed 44).
**Corpus:** Regulation E (12 CFR 1005) and Regulation Z (12 CFR 1026) from the eCFR as of 2026-12-10 (`scripts/fetch_regulations.py`), sections only: 85 documents, 163,633 words (the longest 11,514 words), 2,830 recursive chunks. US federal text, public domain. It lives in its own database (`ledgerguard_regs`); the synthetic corpus and its CI gate are untouched.
**Questions:** golden v3, 60 questions (30 per regulation, 6 needing two sections), written by a separate agent that read only the two regulation files: no code, configuration or result. 39 of the 60 share less than half their terms with the section that answers them.
**Host:** this laptop, in-process, 3 latency samples per question (180 per configuration), while no load test ran.

| Configuration | recall@6 (95 % interval) | hit@6 | MRR | Misses (vocabulary mismatch) | **p50** | **p93** | **p97** | **p99** ms |
|---|---|---|---|---|---|---|---|---|
| `recursive/hybrid_rerank` (shipped) | **0.675** (0.558–0.783) | 0.700 (0.583–0.817) | 0.523 (0.417–0.630) | 21 (18) | **243.0** | **305.8** | **378.9** | **420.4** |
| `recursive/lexical` (baseline) | 0.375 (0.258–0.492) | 0.400 (0.283–0.533) | 0.249 (0.162–0.344) | 39 (27) | **42.1** | **73.9** | **77.4** | **84.3** |

**Reading it.**
- **On real text the shipped retrieval finds the right section in the top 6 for 70 % of questions, against 96.7 % on the synthetic golden v2** (recall@6 0.675 against 0.942). The two numbers come from different corpora and question sets, so the gap is a direction, not a measured difference. What it shows: the 0.94 was earned on documents averaging about 65 words that the project wrote itself; regulation sections run to thousands of words in legal language.
- **The learned parts earn their cost here more clearly than on the synthetic corpus.** Hybrid with rerank nearly doubles lexical search (0.675 against 0.375; the intervals do not overlap). On the synthetic corpus Postgres full-text search alone already reached 0.80 (M7).
- **18 of the 21 misses are vocabulary mismatches**: the question shares less than half its terms with the answering section (e.g. "sweep the savings" for a set-off rule). Routing had nothing to do (one document kind), as ADR-054 expected.
- Latency is in-process on a laptop with 2,830 chunks loaded (6 times the synthetic corpus's chunk count); the M8.1 service figure (p99 195 ms) was measured differently and is not comparable.
- Nothing was tuned after this run. Improving it (larger embedding model, section-aware chunking, query rewriting) would be new work under a new protocol.

### 2026-12-10: M15 reliability runs (regression check, realistic load, capped investigators, chaos with F14)
**Code:** commit `4360661` (API image built from it; the uncommitted compose change only adds `LOAD_CUSTOMERS` and the optional `LG_INVESTIGATOR_CPUS`), `bench-up` (4 uvicorn workers), sized Postgres (ADR-050). k6 `grafana/k6:1.7.0`, 200 iterations/s for 60 s, one warm-up run before each set (all five in table 5 below; one of them failed badly). Helper and every k6 summary (Postgres counter deltas, per-stage p50/p99, and since M15 the run's decision mix and the cases opened): `load/benchmarks/2026-12-10-m15/`. Default trace sampling 10 %.
**Host:** Docker VM 28 CPUs / 7.6 GiB; Windows host 1.1 GB RAM free, 7.0 GB commit free at the start (the M14 dev API and dashboard stopped). Running: Postgres, Redis, Redpanda, the bench API, outbox-publisher, feature-updater, shadow-scorer, otel-collector, Prometheus, Jaeger; the investigator and webhook-sender only where stated.
**Data:** a new client seeded with 20,000 customers (943,983 payments over 30 days, `seed_history.py --customers 20000`, 47 s) for the realistic profile; 4.08 M transactions, 1.66 M decisions, 9.1 GB database at the end.

**1. Regression check, M9.1 clean-run conditions** (demo client, 2,000 customers, investigators stopped): `bench_regression.py check` against `load/benchmarks/baseline.json` (M12 iso1–3, median p99 45.9 ms).

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max | Flagged | Cases opened | Backend writes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| iso1 | 12,001 | 0 | 0 | **14.2** | **30.4** | **52.9** | **88.7** | 288 | 96.1 % | 0 | 26,203 |
| iso2 | 12,002 | 0 | 0 | **13.5** | **23.0** | **33.0** | **66.5** | 157 | 99.9 % | 0 | 0 |
| iso3 | 12,002 | 0 | 0 | **14.0** | **27.7** | **42.2** | **72.5** | 190 | 100.0 % | 0 | 10,130 |

**Plan target met in 3 of 3; the regression check says REGRESSION** (median p99 72.5 ms, limit 57.3 ms). Not attributed to the code: M12's own later runs of the same commit (iso4–5 + dev1) fail the same rule (median 74.5 ms), two of these three runs had backend writes that the baseline runs did not, and (a hypothesis, not measured per run) the demo client's history is larger than in M12. The 25 % rule against a single good session is tighter than the run-to-run spread of this host; see ADR-053.

**2. Realistic profile, investigators running** (20,000 customers, `LOAD_CUSTOMERS=20000`). Uncapped (`real`), then capped at 1 CPU (`realcap`), then uncapped again as a control (`realb`):

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max | Flagged | Cases opened | Backend writes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| real1 | 12,001 | 0 | 0 | **15.0** | **28.8** | **61.2** | **178.1** | 496 | 13.3 % | 1,597 | 11,134 |
| real2 | 12,002 | 0 | 0 | **14.9** | **32.8** | **65.6** | **134.5** | 425 | 18.2 % | 2,181 | 30,902 |
| real3 | 12,002 | 0 | 0 | **13.5** | **28.5** | **45.0** | **84.0** | 292 | 26.9 % | 3,229 | 37,471 |
| realcap1 | 12,001 | 0 | 0 | **13.0** | **24.3** | **39.8** | **73.3** | 141 | 24.1 % | 2,893 | 19,845 |
| realcap2 | 12,002 | 0 | 0 | **13.1** | **24.0** | **38.4** | **90.2** | 382 | 24.5 % | 2,944 | 20,597 |
| realcap3 | 12,002 | 0 | 0 | **13.5** | **21.8** | **27.6** | **45.2** | 407 | 28.3 % | 3,397 | 22,830 |
| realb1 | 12,002 | 0 | 0 | **14.4** | **30.3** | **56.3** | **119.6** | 340 | 36.0 % | 4,326 | 9,925 |
| realb2 | 12,002 | 0 | 0 | **15.7** | **46.2** | **89.7** | **180.7** | 483 | 41.3 % | 4,959 | 41,090 |
| realb3 | 12,002 | 0 | 0 | **16.4** | **61.1** | **105.4** | **183.7** | 366 | 48.0 % | 5,763 | 22,092 |

Uncapped: target met in 1 of 3 (`real`) and 0 of 3 (`realb`). Capped at 1 CPU: **3 of 3**, with the investigators keeping up (Kafka lag 0 after the set). **The flag rate was not stable:** it rose from 13 % to 48 % over the session, because the repeated runs filled the 20,000 customers' one-hour velocity windows (velocity rules need 8 payments in an hour; about 120,000 payments went to this pool in 30 minutes). So `realb` is not a clean control (more flagged payments, more cases), and the cap's advantage over `real` (13–27 % flagged) rests on 3 runs each. It is a consistent direction, not a proof. A clean comparison needs a fresh pool per set or an hour between sets.

**3. Stress profile, investigators capped at 1 CPU** (demo client, 2,000 customers, every payment flagged):

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max | Flagged | Cases opened | Backend writes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| stresscap1 | 12,002 | 0 | 0 | **22.4** | **62.6** | **112.1** | **222.4** | 907 | 100.0 % | 7,600 | 8,816 |
| stresscap2 | 12,002 | 0 | 0 | **20.8** | **59.0** | **105.9** | **199.2** | 605 | 100.0 % | 7,200 | 24,386 |
| stresscap3 | 12,002 | 0 | 0 | **24.2** | **70.5** | **105.7** | **146.6** | 376 | 100.0 % | 6,600 | 22,392 |

Target met in 0 of 3. Against the uncapped M12 runs at this load (back1–3: p99 120 ms to 1.88 s, 302 and 456 dropped iterations), the three measured capped runs had no drops and no second-long tail, **but the warm-up just before them, the first minute after switching from the 20,000-customer client back to the demo client, had 693 failed requests of 9,210 (7.5 %), 2,791 dropped iterations and p99 7.35 s** (table 5; M12's uncapped warm-up before back1–3: p99 3.17 s, 26 failed, 596 dropped). The cap does not protect that first minute. The measured runs paid with a backlog: 6,600–7,600 cases opened per run (counted over the 60 s run plus 30 s) against 12,000 flagged payments, and 18,519 events behind when the set ended (drained afterwards, mock provider).

**4. Chaos drill with F14** (`scripts/chaos.py`, 200 RPS for 180 s, demo client, investigators stopped): Redis stopped 20 s, outbox-publisher, feature-updater and **shadow-scorer** SIGKILLed for 15 s each, 44 app connections terminated, a 2 s table lock. **RECONCILED**: every checked event published and processed exactly once by the feature-updater and the shadow-scorer; 0 dead-lettered during the drill; **0 decisions of the drill without a v3 shadow score**. k6 under chaos (thresholds fail by design): p50 24.0 / p93 391.9 / p97 1,042.2 / p99 1,955.2 ms, 13 of 35,847 requests failed (0.04 %). Output: `load/benchmarks/2026-12-10-m15/chaos.txt`.

**5. Warm-up runs** (one before each set; same helper, same files):

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | Flagged | Condition |
|---|---|---|---|---|---|---|---|---|---|
| iso_warm | 12,002 | 0 | 0 | **16.0** | **31.1** | **64.8** | **280.3** | 37.3 % | before set 1 |
| real_warm | 11,930 | 0 | 72 | **15.7** | **39.5** | **163.4** | **635.2** | 12.8 % | before `real`, first run on the 20,000-customer client |
| realcap_warm | 12,001 | 0 | 0 | **13.3** | **22.9** | **34.5** | **76.5** | 23.9 % | before `realcap` |
| realb_warm | 12,002 | 0 | 0 | **14.3** | **27.1** | **41.2** | **103.0** | 31.3 % | before `realb` |
| stresscap_warm | 9,210 | **693** | **2,791** | **386.8** | **5,380** | **5,960** | **7,350** | 100.0 % | before `stresscap`, capped, first run back on the demo client |

The worst warm-ups (`real_warm`, `stresscap_warm`) are the first runs after the load switched clients, with the investigators present. Evidence for the session figures that are not in a run file (host memory, seed, Kafka lag, database size): `load/benchmarks/2026-12-10-m15/session.txt`.

**LLM cost of the session:** mock provider, $0.

### 2026-12-09: M12 re-measure (M9.1 clean runs, M11 device IDs and related graph, M12 shadow scoring and hot activation)
**Code:** commit `532f241`; API image built from it, `bench-up` (4 uvicorn workers), sized Postgres (ADR-050: `shared_buffers` 1 GB, `max_wal_size` 4 GB). k6 `grafana/k6:1.7.0`, 200 iterations/s for 60 s, demo-merchant key, 2,000 customers. Helper and every k6 summary (with Postgres counter deltas and per-stage p50/p99 from Prometheus): `load/benchmarks/2026-12-09-m12/`. Default trace sampling 10 %.
**Host:** i7-14700, Docker VM 28 CPUs / 7.6 GiB, Windows 11 with 15.7 GB RAM (2.4 GB free, 6.5 GB commit free at the start; the 2026-12-08 attempt had under 0.8 GB commit free). Running: Postgres, Redis, Redpanda, the bench API, outbox-publisher, feature-updater, shadow-scorer, otel-collector, Prometheus, Jaeger. Stopped: Grafana, the Redpanda console, the renderer, the host dev API.
**Data:** 2.13 M transactions, 1.39 M decisions, 6.6 GB database at the end. Each run adds 12,000 payments to the demo client, so its 30-day history grew from about 80 to about 212 rows per customer over the session: later runs read more history (p50 12 ms early, 15–16 ms late).
**Before the runs:** the investigators caught up on their Kafka backlog and finished every summary (mock provider, $0), so no run started with a backlog.

**1. Hot path, isolated (M9.1 clean re-measure; M6 conditions plus the shadow-scorer and the model watcher, both on by default since M12):**

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| iso1 | 12,002 | 0 | 0 | **12.3** | **22.0** | **36.8** | **71.8** | 168 |
| iso2 | 12,001 | 0 | 0 | **12.1** | **19.1** | **24.8** | **45.9** | 111 |
| iso3 | 12,002 | 0 | 0 | **12.2** | **18.9** | **23.4** | **37.9** | 109 |
| iso4 | 12,002 | 0 | 0 | **15.6** | **32.3** | **50.1** | **84.7** | 155 |
| iso5 | 12,002 | 0 | 0 | **15.4** | **29.4** | **44.0** | **74.5** | 150 |

**Target (p99 < 100 ms) met in 5 of 5.** iso4–5 ran 20 minutes later, on more history and during a timed checkpoint (Postgres log 09:49:36, spread over the next runs). Per-stage p99 in iso1–3: persist 9.4–12.6 ms, idempotency 6.6–10.0, commit 5.2–5.8, history 4.0–4.2, velocity record 4.4–6.2, evaluate 0.2–0.3.

**2. M12 cost: shadow-scorer stopped and the model watcher off (`LG_MODEL_REFRESH_S=0`), right after run set 1:**

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| off1 | 12,002 | 0 | 0 | **13.3** | **23.7** | **35.4** | **76.1** | 281 |
| off2 | 12,001 | 0 | 0 | **12.6** | **19.4** | **24.8** | **41.1** | 97 |
| off3 | 12,002 | 0 | 0 | **12.6** | **19.7** | **25.1** | **37.4** | 116 |

**No measurable cost:** with both on (iso1–3), p99 71.8 / 45.9 / 37.9 ms; with both off, 76.1 / 41.1 / 37.4 ms. The shadow model scores in its own worker, after the decision has been committed; the watcher is one indexed read every 5 s per API process. The conditions were not identical: off1–3 had backend writes (7,825–10,074 per run) and checkpoint writes that iso1–3 did not, so the "off" runs were not the cleaner ones; the comparison bounds the cost, it does not measure it precisely.

**3. Hot activation under load (`switch1`):** at 22 s into a run, `activate_model.py --version v1`; 22 s later `--rollback` (both audited as `operator:bench-m12`). **12,001 requests, 0 errors, 0 dropped, p50 14.4, p93 27.6, p97 40.3, p99 70.8 ms, max 141.** Decisions recorded `model@v1` from 09:41:17 to 09:41:37 (4,011 of them), so all four API workers had switched within about 6 s of each command (including `uv` start-up). The registry ended as it started: v2 active, v3 shadow. This run and the one before it overlapped the shadow-scorer catching up on about 48,000 events from the "off" runs.

**4. Hot path with device IDs (M11; `LOAD_DEVICES=1800`: 4 of 5 payments carry `dev_<customer % 1800>`, so 200 devices are shared by two customers):**

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| dev1 | 12,002 | 0 | 0 | **15.0** | **26.8** | **35.1** | **66.6** | 166 |
| dev2 | 12,002 | 0 | 0 | **15.8** | **31.8** | **51.6** | **124.3** | 679 |
| dev3 | 12,001 | 0 | 0 | **15.7** | **30.5** | **48.2** | **87.3** | 188 |
| dev4 | 12,002 | 0 | 0 | **16.2** | **36.9** | **56.7** | **86.0** | 157 |
| dev5 | 12,002 | 0 | 0 | **16.8** | **33.6** | **49.3** | **82.4** | 156 |

**Target met in 4 of 5.** dev2 overlapped an automatic ANALYZE of `outbox_events` (Postgres log 09:45:55) and read 29,170 blocks from outside shared buffers (some may have come from the OS cache); its idempotency and persist p99 roughly doubled (29.0 and 31.4 ms against 10.9 and 14.7 in dev1), while the device query stayed at 6.4 ms. **The device query itself (`device_history` stage): p50 0.8–0.9 ms, p99 2.9–6.4 ms.** The fair comparison is with iso4–5, run just after on the same history and checkpoint state: p50 15.4–15.6 ms without devices against 16.2–16.8 with (dev4–5), p99 74.5–84.7 against 82.4–86.0.

**5. Related graph (`GET /v1/investigations/{id}/related`, `load/related.js`):** 200 requests/s for 60 s, alone, over the 1,805 cases of the client used for the M12 shadow run (history from seed 12 with 150 device rings). A sample of 201 of these graphs: 163 have a device, 92 link other customers, median 2 nodes, max 15, none truncated.

| Run | Requests | Errors | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|
| rel1 | 12,001 | 0 | **3.6** | **5.5** | **7.4** | **12.0** | 108 |
| rel2 | 12,001 | 0 | **3.5** | **5.1** | **6.5** | **9.9** | 81 |
| rel3 | 12,001 | 0 | **3.6** | **4.9** | **6.2** | **8.7** | 58 |

(The k6 totals also include the 19 setup requests that page through the queue; the latency rows are the related requests only.)

**6. With the 4 investigators and the webhook sender running (the M9.1 "with workers" condition), back to back:**

| Run | Requests | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max | Open cases after |
|---|---|---|---|---|---|---|---|---|---|
| back1 | 11,699 | 0 | 302 | **36.2** | **436** | **791** | **1,880** | 3,520 | 7,007 |
| back2 | 12,002 | 0 | 0 | **25.7** | **63.7** | **92.1** | **120.2** | 209 | 9,447 |
| back3 | 11,546 | 0 | 456 | **35.6** | **544** | **889** | **1,240** | 3,200 | 11,454 |

**Target met in 0 of 3**, as on 2026-12-07 and in the 24 diagnostic runs of 2026-12-08: this load flags most payments, the investigators open and summarise cases beside it, and the request backends write their own dirty pages (backend writes 30,000–211,000 per run against 0 in iso1–3). The worst stages are idempotency (p99 929 ms in back3) and persist (500 ms). This stays the M15 item from ADR-050. (The warm-up run before it, with the investigators starting on fresh load, had p99 3.17 s, 596 dropped iterations and 26 failed requests, 0.22 %, above the 0.1 % error target.)

**LLM cost of the session:** 256,459 mock summaries (209,837 before set 6, the rest during and after it), $0.

### 2026-12-08: M9.1 cause of the tail regression (ADR-050)
**Code:** stock Postgres runs on `a49361d`; tuned runs on the same code with the `docker-compose.yml` Postgres settings of `4d16306` (the indexes of migration 0011 do not touch the payment path). Same host, image, k6 script and demo-merchant key as the M9.1 re-measure; investigators and webhook sender stopped (the M6 conditions); one discarded warm-up run before each set. k6 summaries of these and of every diagnostic run: `load/benchmarks/2026-12-08-m91-cause/`. **Data:** about 1.40–1.45 M transactions; 229 history rows per customer per 30 days for this client (47 at the start of M6).

Stock Postgres settings (`shared_buffers` 128 MB, `max_wal_size` 1 GB, `checkpoint_timeout` 5 min), 5 runs:

| Run | Requests | RPS | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|---|
| base1 | 12,002 | 200 | 0.00 % | 0 | **14.3** | **27.8** | **44.5** | **72.9** | 164 |
| base2 | 12,001 | 200 | 0.00 % | 0 | **14.2** | **25.6** | **35.6** | **81.7** | 157 |
| base3 | 12,002 | 200 | 0.00 % | 0 | **16.1** | **50.1** | **95.5** | **179.2** | 437 |
| base4 | 12,002 | 200 | 0.00 % | 0 | **15.3** | **30.2** | **48.4** | **77.8** | 313 |
| base5 | 12,001 | 200 | 0.00 % | 0 | **15.9** | **28.0** | **37.6** | **66.5** | 259 |

Postgres sized for the data (`shared_buffers` 1 GB, `max_wal_size` 4 GB, `checkpoint_timeout` 15 min, `wal_compression` lz4), 5 runs:

| Run | Requests | RPS | Errors | Dropped | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|---|
| tune1 | 12,002 | 200 | 0.00 % | 0 | **15.4** | **26.6** | **34.6** | **60.9** | 144 |
| tune2 | 12,002 | 200 | 0.00 % | 0 | **15.4** | **29.1** | **46.9** | **89.5** | 202 |
| tune3 | 12,001 | 200 | 0.00 % | 0 | **16.4** | **29.4** | **40.3** | **76.2** | 183 |
| tune4 | 12,002 | 200 | 0.00 % | 0 | **15.5** | **28.4** | **38.3** | **75.5** | 158 |
| tune5 | 12,002 | 200 | 0.00 % | 0 | **15.9** | **28.2** | **39.2** | **69.5** | 147 |

**Reading it:**
- **Target met in 5 of 5 runs after sizing, 4 of 5 before** (and 1 of 3 in the M9.1 re-measure). The median is unchanged; the change is in the tail and the maximum (144–202 ms against 157–437 ms).
- **Why:** on stock settings each run had 55,000–77,000 dirty pages written by the request backends themselves, and the WAL cap forced checkpoints during runs. After sizing, the runs had no backend writes and no checkpoint (one counter read 65,536 in run 5, an exact power of two and probably a counter artefact). The bad stock run (base3) overlapped ANALYZE of `idempotency_records` and `outbox_events`; the worst M9.1 run overlapped a forced checkpoint (36 % of the buffer pool over 71 s) and autovacuum of `outbox_events` and `transactions`. Counters, the checkpoint log line and the worker-query plans: `load/benchmarks/2026-12-08-m91-cause/README.md`.
- **p50 15–16 ms against 12.5–13.4 ms in M6** comes mostly from the benchmark data: k6 reuses 2,000 customers, so each request now reads and scores about 229 history rows instead of 47 (ADR-050).
- **With the investigators on the same host, the target is still missed by far** (24 diagnostic runs, p99 184.7 ms to 2.13 s, target met in none; run map in the folder's README): this load flags 70–88 % of payments, so the investigators open about 160 cases a second beside it. The worker-query indexes, more API workers, asynchronous commit and pacing the summaries did not change that (ADR-050). M15 item.
- **Done on 2026-12-09** (section above: isolated 5 of 5, with the investigators 0 of 3). Before that, it was not yet done: a clean final re-measure of both conditions at `4d16306` or later. The attempt on 2026-12-08 was discarded (p99 0.6–1.2 s) and an earlier attempt on 2026-12-09 was not started, because the Windows host was out of memory both times (free commit under 0.8 GB of 36 GB, fork failures): the runs would measure paging, not the code. The 524,830 load-test payments of 2026-12-08 were deleted afterwards with their decisions, cases, events and $0 mock LLM rows (database 7.9 GB → 3.75 GB).

### 2026-12-07: M9.1 re-measure (hot path at 200 RPS, decision replay)
**Code:** commit `bcd7e4b` (M9.1 fixes), API image built from it with `./scripts/dev.ps1 bench-up` (4 uvicorn workers, profile `bench`). Default trace sampling 10 % (ADR-039). k6 summaries: `load/benchmarks/2026-12-07-m91/`.
**Host:** same machine as M2 to M6 (i7-14700, Docker VM 28 CPUs / 7.6 GiB, everything on one machine). Also running and idle: the dev API on :8000 and `next dev` on :3001.
**Data:** 1.40 M transactions, 1.11 M risk decisions (M6: 1.06 M transactions).
**Differences from M6:** the load used the demo merchant's API key rather than the `k6` client seeded for M6, so the random `cus_00000..cus_01999` customers have no 30-day history for this client. That is less history to read, not more.

**Decision replay** (`./scripts/dev.ps1 verify-decisions`, before the load runs, 936 s): **1,037,781 decisions, 1,037,764 engine decisions reproduced exactly, 17 analyst overrides verified against the decisions they override (ADR-049), 0 mismatches.** The M2 figure (143,464) predates the M6 load tests and the overrides.

**Hot path, `./scripts/dev.ps1 load` (200 iterations/s, 60 s), 3 runs back to back:**

With the four investigator workers draining a backlog of 23,978 open cases (and the webhook sender) on the same Postgres:

| Run | Requests | RPS | Errors | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| run 1 | 12,002 | 200 | 0 | **23.1** | **51.0** | **81.0** | **126.2** | 267 |
| run 2 | 11,981 | 199 | 0 | **31.9** | **229.1** | **444.6** | **627.0** | 1,110 |
| run 3 | 11,968 | 199 | 0 | **40.1** | **400.1** | **584.6** | **784.1** | 1,820 |

k6 dropped 20 (run 2) and 34 (run 3) iterations: the API fell behind the arrival rate.

With the investigators and the webhook sender stopped for the runs (as close to the M6 conditions as this database allows):

| Run | Requests | RPS | Errors | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| run 1 | 12,002 | 200 | 0 | **16.1** | **38.6** | **95.4** | **217.8** | 1,070 |
| run 2 | 12,002 | 200 | 0 | **15.3** | **28.7** | **40.2** | **77.4** | 254 |
| run 3 | 12,002 | 200 | 0 | **18.5** | **84.9** | **157.3** | **255.9** | 482 |

**Reading it:**
- **The plan target (p99 < 100 ms at 200 RPS) is met in 1 of 3 isolated runs and 0 of 3 with the backlog workers.** M6 met it in 3 of 3 at 1.06 M rows. This is a regression in the tail, not in the median (p50 15–18 ms against 12.5–13.4 ms in M6).
- **Where the tail is:** per-stage p99 over the isolated runs (Prometheus `decision_stage_duration`, interpolated from buckets): commit 62.7 ms, persist 48.5 ms, idempotency 45.3 ms, velocity record 23.3 ms, history 10.5 ms, evaluate 0.5 ms. Every slow stage is a Postgres write or round trip; scoring is not involved.
- **The backlog workers make it much worse:** every summary attempt takes the LLM-budget advisory lock and sums `llm_usage` (ADR-035), and each load run adds new cases. The runs got slower one after another while the backlog grew.
- **Cause (found 2026-12-08, ADR-050):** Postgres on stock memory and WAL settings for a 4 GB database, plus three worker queries that scanned far more than they needed; see the 2026-12-08 section above.

### 2026-12-04: M8.1 retrieval optimisation (ADR-044), final run on Golden v2
**Pipeline.** Frozen at `ad0bcd7`:
- recursive chunks
- title-weighted `tsvector`
- dense bge-small
- RRF
- int8 MiniLM-L-6 rerank over 15 candidates
- soft routing by document kind
- 2 ONNX threads

**Test set.** Golden v2 (60 questions written by a separate agent, sha256 `dcdc44c7…`) was evaluated twice: on frozen M8 and on this pipeline. All tuning used v1.

**Latency setup.** Latency is measured through the retrieval service (`apps/rag_service`, compose profile `rag`, 4 CPUs), one request at a time over HTTP from a second container, after a warm-up (`scripts/bench_rag_service.py`).

**Files.** All in `backend/evals/results/`:
- `m8-on-v2.json`
- `m81-final-v2.json`
- `m81-final-service-v2-linux.json`
- `m81-final-faithfulness-v2.json`
- intervals: `m81-intervals.json` (`scripts/bootstrap_intervals.py`, 10,000 resamples over questions)

| Golden v2, all 60 | Frozen M8 | 95 % interval | **M8.1** | 95 % interval | Target |
|---|---|---|---|---|---|
| recall@6 | 0.914 | 0.853–0.964 | **0.942** | 0.886–0.983 | ≥ 0.85 ✅ |
| MRR | 0.901 | 0.831–0.958 | **0.930** | 0.869–0.981 | ≥ 0.93 ✅ (by 0.0002) |
| hit@6 | 0.967 | 0.917–1.000 | 0.967 | 0.917–1.000 | ≥ 0.97 ❌ (58 of 60) |
| Misses (vocabulary mismatch / other kind in top 6) | 12 (5 / 11) | | **8 (4 / 7)** | | |
| Faithfulness, gpt-5.4-mini judge | not run | | **1.000** (143 claims) | 1.000–1.000 (the bootstrap can't go lower when no claim failed; by the rule of three, at most about 2.1 % of claims are unsupported) | ≥ 0.97 ✅ (judge checked by hand on 40 claims: 0.875 agreement, no false passes; 16 of 16 sampled v2 claims agree) |

| Category, Golden v2 | Questions | Frozen M8: recall / hit / MRR | M8.1: recall / hit / MRR |
|---|---|---|---|
| Policy | 25 | 0.880 / 0.92 / 0.872 | 0.900 / 0.92 / 0.899 |
| Definitions | 11 | 0.955 / 1.00 / 1.000 | 1.000 / 1.00 / 1.000 |
| Past cases by pattern | 16 | 0.896 / 1.00 / 0.828 | 0.938 / 1.00 / 0.896 |
| One specific case | 8 | 1.000 / 1.00 / 1.000 | 1.000 / 1.00 / 1.000 |

**Latency, warm (ms).** The three thread-scan rows (1, 2 and 4 threads) are 120 requests each. Every other row is 600 requests.

| Run | p50 | p93 | p97 | **p99** | max |
|---|---|---|---|---|---|
| M8 as shipped, same container, in-process (v1) | 2,596 | 3,005 | 3,198 | **3,499** | 3,809 |
| 1 ONNX thread, in-process (v1) | 591 | 672 | 684 | **690** | 698 |
| 2 ONNX threads, in-process (v1) | 354 | 392 | 405 | **429** | 451 |
| 4 ONNX threads, in-process (v1) | 408 | 487 | 509 | **551** | 570 |
| 2 threads + 15 candidates, fp32, in-process (v1) | 254 | 298 | 308 | **329** | 379 |
| 2 threads + 15 candidates, int8, in-process (v1) | 133 | 155 | 163 | **173** | 193 |
| **M8.1 service over HTTP (v2)** | **147** | **176** | **183** | **195** | 218 |
| M8.1 service over HTTP (v1) | 139 | 164 | 175 | 192 | 216 |

Server-side stage times, v2 service run, p50 / p99 (ms):
- rerank 117.7 / 151.3
- dense cosine 11.8 / 15.6
- query embedding 8.9 / 13.5
- Postgres lexical 7.4 / 15.9
- routing 0.21 / 0.29
- RRF 0.08 / 0.13

Lexical-only search in the same container has p99 9.5 ms.

**Cold start.** Measured with `scripts/rag_cold_start.sh` (`m81-service-cold-start-linux.json`, 3 runs).
- Inside the service, start-up took 850–875 ms. That covers the DB engine, loading the models and the index, and the warm-up search.
- From container start to healthy took 3.3 s. That is an upper bound, because it includes compose and the 2 s healthcheck interval.
- For comparison, M8 as shipped took 6.2 s just to load its models in the same container.

**How the changes were chosen.** All choices were made on v1, using the `m81-latency-*`, `m81-quality-*` and `m81-routing-grid/` files.
1. **Profiling.**
   - Inside a 4-CPU container, `os.cpu_count()` reports 28.
   - ONNX Runtime therefore ran 28 threads per model, and the CPU quota throttled them.
   - The stage timings showed jumps of about 100 ms in every stage, Postgres included.
2. **Threads.**
   - 2 threads was fastest (table above).
   - Thread count does not change results.
3. **Candidates and int8, within the quality guard.**
   - 15 candidates kept every category.
   - 12 candidates cost definitions 4.5 points; 10 cost 9.1.
   - int8 at 20 candidates cost past-case MRR 3.1 points and was rejected.
   - int8 at 15 candidates matched fp32 at 15 exactly.
4. **Weighted titles.** v1 recall 0.853 → 0.867, MRR 0.939 → 0.942.
5. **Routing.**
   - Grid: threshold 0.7 / 0.8 / 0.9 × boost 1 / 2 / 4.
   - Chose 0.8 / 2, the middle of the region with no category loss.
   - v1 recall 0.881, MRR 0.958.
6. **Faithfulness on v1 dev, same mini judge.**

   | Context and prompt | Faithfulness | 95 % interval | Claims | Answers fully supported |
   |---|---|---|---|---|
   | Chunks + M8 prompt | 0.901 | 0.830–0.962 | 81 | 0.767 |
   | Parent documents + extractive prompt | 0.986 | 0.956–1.000 | 72 | 0.967 |

**Still open.**
- hit@6 is unchanged at 58 of 60; both misses are policy questions.

**Judge checked by hand.**
- **Human check of the judge (2026-12-09, `scripts/sample_claims_for_review.py score`):** the user labelled the 40 claims (`backend/evals/human_review/m81-claims.csv`) without seeing the verdicts. Agreement **35 of 40 = 0.875**. Judge yes / human yes 31, judge yes / human no **0**, judge no / human yes 5, judge no / human no 4. All 16 sampled claims from the final v2 run were accepted by both. All 5 disagreements are claims from the v1 dev run that the judge rejected and the human accepted: the judge errs on the strict side. Four claims were labelled partially supported and counted as no; for claim 39 the reviewer's verdict was "partially supported" but their note concluded "the claim is supported"; counting it as yes gives 34 of 40.

### 2026-12-04: M8 retrieval (chunkers × retrievers, rerank, faithfulness; ADR-041)
`scripts/eval_rag.py --out evals/results/m8-matrix.json` (3 latency samples per question, 180 per configuration), same host as M7 with the compose stack running. Same corpus 1.0 (SHA-256 `2cadd6e2…`) and golden set v1 (`479d126e…`) as M7. Chunks per chunker: none 350, fixed 515, recursive 368, semantic 984. Every configuration retrieves 30 chunks, which are rolled up to documents (best chunk wins) and scored with M7's recall@6. Models: `BAAI/bge-small-en-v1.5` embeddings and the `Xenova/ms-marco-MiniLM-L-6-v2` cross-encoder (fastembed, CPU, ADR-042). Dev = odd question IDs, held-out = even IDs; the selection rule (best dev recall@6, then MRR) was fixed in ADR-041 before the run.

Latency (ms) is one full retrieval from the host process: Postgres round trip, query embedding, in-memory cosine, RRF and rerank, as the configuration needs.

| Chunker / retriever | **recall@6 held-out** | recall@6 dev | recall@6 all 60 | hit@6 all | MRR all | Misses | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none/lexical | 0.733 | 0.794 | 0.764 | 0.917 | 0.819 | 26 | 6.24 | 10.89 | 13.82 | 52.55 | 107.12 |
| none/dense | 0.783 | 0.744 | 0.764 | 0.900 | 0.836 | 22 | 12.84 | 14.92 | 15.83 | 19.09 | 35.14 |
| none/hybrid | 0.767 | 0.789 | 0.778 | 0.900 | 0.796 | 24 | 20.77 | 26.47 | 27.91 | 29.18 | 31.37 |
| none/hybrid_rerank | 0.817 | 0.889 | 0.853 | 0.967 | 0.912 | 18 | 731.95 | 848.72 | 868.67 | 894.65 | 928.7 |
| fixed/lexical | 0.728 | 0.767 | 0.747 | 0.867 | 0.762 | 26 | 7.73 | 14.2 | 19.38 | 35.27 | 42.09 |
| fixed/dense | 0.789 | 0.706 | 0.747 | 0.883 | 0.826 | 24 | 17.69 | 19.83 | 21.18 | 21.8 | 22.77 |
| fixed/hybrid | 0.739 | 0.800 | 0.769 | 0.883 | 0.808 | 23 | 26.62 | 34.62 | 37.24 | 44.1 | 52.23 |
| fixed/hybrid_rerank | 0.833 | 0.872 | 0.853 | 0.950 | 0.933 | 18 | 693.18 | 833.78 | 853.58 | 914.99 | 932.68 |
| recursive/lexical | 0.733 | 0.800 | 0.767 | 0.900 | 0.786 | 26 | 6.69 | 17.35 | 20.61 | 48.3 | 69.56 |
| recursive/dense | 0.767 | 0.739 | 0.753 | 0.883 | 0.833 | 24 | 14.56 | 16.82 | 17.22 | 19.43 | 21.75 |
| recursive/hybrid | 0.756 | 0.822 | 0.789 | 0.917 | 0.818 | 24 | 24.31 | 30.16 | 31.57 | 33.37 | 34.67 |
| **recursive/hybrid_rerank** | **0.817** | 0.889 | 0.853 | 0.967 | 0.936 | 17 | 741.92 | 856.43 | 878.23 | 922.03 | 969.03 |
| semantic/lexical | 0.667 | 0.806 | 0.736 | 0.867 | 0.778 | 27 | 12.16 | 22.62 | 24.44 | 50.91 | 118.32 |
| semantic/dense | 0.711 | 0.778 | 0.744 | 0.867 | 0.817 | 23 | 30.3 | 33.18 | 33.89 | 34.56 | 34.95 |
| semantic/hybrid | 0.806 | 0.817 | 0.811 | 0.900 | 0.832 | 18 | 42.31 | 54.88 | 58.44 | 59.92 | 60.57 |
| semantic/hybrid_rerank | 0.806 | 0.883 | 0.844 | 0.933 | 0.908 | 16 | 647.44 | 774.19 | 791.16 | 817.93 | 838.02 |

**M7 baseline on the same splits** (`or` tsvector over whole documents with the title weighted): held-out 0.772, dev 0.828, all 0.800, MRR 0.812.

By question group, all 60 (recall@6):

| Group | Questions | none/lexical | recursive/hybrid | **recursive/hybrid_rerank** |
|---|---|---|---|---|
| Policy (handbook) | 25 | 0.733 | 0.687 | **0.760** |
| Definitions (glossary) | 11 | 0.682 | 0.818 | **0.909** |
| Past cases by pattern | 16 | 0.750 | 0.823 | **0.885** |
| One specific past case | 8 | 1.000 | 1.000 | **1.000** |
| Misses (vocabulary / other kind in top 6) | | 26 (6 / 22) | 24 (6 / 19) | **17 (6 / 15)** |

Reading it:
- **Selected: recursive/hybrid_rerank.** Held-out recall@6 is 0.817 vs 0.772 for M7 (**+4.5 points**), all 60 is 0.853 vs 0.800, and MRR is 0.936 vs 0.812.
- **The cross-encoder is what moves the numbers**, rerank adds +3.3 (semantic) to +8.3 (fixed) points over hybrid on all 60 (none +7.5, recursive +6.4). Dense alone is roughly equal to lexical, and RRF hybrid adds a little.
- **Chunking matters little here** (65 words per document on average). Semantic chunking makes 984 small chunks and is the weakest lexically.
- **Lexical over chunks (0.764) is below M7's 0.800** because chunk text has no separately weighted title field. The header ("Handbook: <title>.") only partly makes up for it.
- **Latency cost:** rerank runs at p50 742 / p93 856 / p97 878 / p99 922 ms, against 6.7 / 17.4 / 20.6 / 48.3 ms for lexical. That's acceptable for analyst questions, which are never on the payment path. Investigations use lexical retrieval (ADR-043).

**CI gate** (`.github/workflows/evals.yml`, `make eval-rag`): ingests the recursive chunks with embeddings, then fails if recall@6 on all 60 drops more than 3 points below `evals/baseline.json` (0.8528; floor 0.823).

**Faithfulness** (`scripts/eval_faithfulness.py --out evals/results/m8-faithfulness.json`, 30 held-out questions, top-6 chunks, gpt-5.4-nano answering and judging, prompts `rag-answer-v1` / `rag-judge-v1`):

| Configuration | Answers | Claims | **Faithfulness** | **Unsupported-claim rate** | Answers fully supported | Citations outside the retrieved set | Abstained | LLM cost |
|---|---|---|---|---|---|---|---|---|
| none/lexical | 30 | 76 | **0.987** | **0.013** (1 claim) | 0.966 | 0.000 | 1 | $0.018679 |
| recursive/hybrid_rerank | 30 | 84 | **0.941** | **0.059** (5 claims) | 0.833 | 0.000 | 0 | $0.019828 |

Both configurations stay grounded. No citation names a chunk outside the context. The difference is 6 unsupported claims across 160, too few to rank the two. One plausible reading is that each claim is judged only against the chunks it cites, and an 80-word chunk gives the judge less supporting text than a whole document. 119 calls in total (60 answers, 59 judgements; one answer abstained), **$0.038507**, recorded in `llm_usage`.

### 2026-12-04: M7 retrieval baseline (Postgres `tsvector`, ADR-040)
`scripts/eval_retrieval.py --repeat 50` at commit `541ebe1`, Postgres 16.10, same host as M6 (the compose stack and the bench API were running). Corpus 1.0: 350 documents (30 handbook sections, 20 glossary entries, 300 generated case notes), one row each in `documents`, with a stored weighted `tsvector` and a GIN index. Golden set: golden_v1.yaml (version 1.0, 60 questions), SHA-256 `479d126ecd3ff7a4…`, written before the first run. Full report: `backend/evals/results/m7-tsvector.json`.

recall@6 = |relevant ∩ top 6| / min(|relevant|, 6). A **miss** is a question with recall@6 < 1. Miss causes:
- **Vocabulary mismatch:** the question shares fewer than half of its stemmed terms with its best relevant document.
- **Other kind in the top 6:** a document of a kind none of the relevant ones has (handbook, glossary or case note) holds a top-6 place.

Latency is one search round trip from the host process to Postgres (Docker Desktop port forward), 3,000 samples per variant (60 questions × 50), in ms.

| Variant | **recall@6** | hit@6 | MRR | Misses | Vocabulary mismatch | Other kind in top 6 | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `and`: `websearch_to_tsquery` (every term must match) | 0.142 | 0.150 | 0.150 | 52 | 7 | 1 | 0.504 | 0.768 | 1.08 | 1.488 | 3.532 |
| `or`: same lexemes joined with `\|` (any term may match) | **0.800** | 0.933 | 0.812 | 22 | 5 | 20 | 2.881 | 6.734 | 7.407 | 9.131 | 11.049 |

By question group:

| Group | Questions | recall@6 `and` | recall@6 `or` | hit@6 `or` |
|---|---|---|---|---|
| Policy (handbook) | 25 | 0.040 | **0.773** | 0.920 |
| Definitions (glossary) | 11 | 0.227 | **1.000** | 1.000 |
| Past cases by pattern (30 relevant notes each) | 16 | 0.000 | **0.604** | 0.875 |
| One specific past case | 8 | 0.625 | **1.000** | 1.000 |

Reading it:
- **`and` fails on natural questions.** Analysts rarely use every word of the answer, so most questions match nothing (policy recall 0.040).
- **`or` is the baseline: recall@6 0.800, hit@6 0.933.** Definitions and named cases are perfect. The weak spot is "past cases like X": 0.604.
- **Why it misses** (ADR-040 decision rule): 22 misses, of which only 5 are vocabulary mismatches. In 20 of them, documents of another kind take top-6 places (handbook sections for case questions, case notes for policy questions). That is a ranking and intent problem for M8's reranker, not a case for embeddings, so **pgvector is not justified**.
- `or` costs more than `and` (p99 9.131 vs 1.488 ms) because it scores every document that shares any term. With 350 documents that is negligible; it grows with matches, which M8 should measure on chunks. On this shared host, latency varies between runs: an earlier run the same day, with less background load, measured `or` at p50 1.86 / p93 3.74 / p97 4.35 / p99 5.09 ms.

### 2026-12-04: M6 (failure matrix, k6 suite, observability, scaling decisions)
Host and method as in the M2 record below (i7-14700, Docker VM 28 CPUs / 7.6 GiB, everything on one machine; API = `infra/api/Dockerfile` image, 4 uvicorn workers per container). Data volume grew during M6 to **1.06 M transactions (11.3× the 93,504 rows of the M2 runs)**. k6 summaries: `load/benchmarks/2026-12-04-m6/`.

**Hot path, 200 RPS, 60 s** (`load/transactions.js`), after adding the stage spans and metrics:

Every span exported (sampling 1.0):

| Run | Requests | RPS | Errors | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| run 1 | 12,002 | 200 | 0 | **13.1** | **27.1** | **40.5** | **70.2** | 129 |
| run 2 | 12,002 | 200 | 0 | **13.7** | **26.3** | **40.6** | **73.7** | 136 |
| run 3 | 12,001 | 200 | 0 | **14.3** | **30.3** | **45.5** | **76.0** | 126 |

10 % trace sampling (the shipped default, ADR-039):

| Run | Requests | RPS | Errors | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| run 1 | 12,002 | 200 | 0 | **12.5** | **20.4** | **26.8** | **49.9** | 192 |
| run 2 | 12,002 | 200 | 0 | **13.4** | **24.2** | **40.0** | **88.0** | 314 |
| run 3 | 12,002 | 200 | 0 | **13.2** | **22.2** | **30.3** | **50.6** | 116 |

Exporting every span cost 15–25 ms of p99 on this host, so sampling became the default; metrics still cover every request. Run 2 of the sampled set is an outlier on this shared host (p97 40 ms, p99 88 ms); runs 1 and 3 match M5 at 11× the data.

**Per-stage latency** (Prometheus histogram of `decision_stage_duration`, explicit buckets, so values are interpolated): see the soak section below; the stage that dominates is `persist` (the five inserts), then `commit`.

**Mixed read/write, 60 s** (`load/mixed.js`; 0 errors of 12,003 requests):

| Endpoint | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|
| `POST /v1/transactions` (160/s) | **13.5** | **19.8** | **23.7** | **43.4** | 105 |
| `GET /v1/transactions/{id}` (30/s) | **4.5** | **9.8** | **11.9** | **15.4** | 61 |
| `GET /v1/investigations` (analyst, 10/s) | **3.8** | **6.8** | **8.4** | **12.7** | 35 |

**Soak, 100 RPS for 10 min** (`load/transactions.js` via `dev.ps1 load -Scenario soak`): 60,002 requests, **0 errors**; p50 **14.5** / p93 **22.7** / p97 **27.5** / p99 **50.7** ms, max 175 ms. No drift over the 10 minutes. Per-stage p50/p93/p97/p99 in ms (Prometheus, interpolated, `soak-stage-quantiles.txt`): persist 3.8/6.2/7.5/9.8, history 4.0/4.9/5.6/7.5, commit 2.0/4.5/6.2/7.6, idempotency 1.7/3.0/4.3/5.7, velocity_record 0.4/3.7/4.6/5.8, velocity 0.4/0.9/1.3/1.9, evaluate 0.3/0.5/0.5/0.5.

**Scale-out and connection pooling** (`scripts/scale_test.py`, 60 s per row; latency in ms; "connections" = peak `ledgerguard_app` connections Postgres saw, sampled every second; `max_connections` = 100). PgBouncer is stopped during direct runs, because its idle server connections would otherwise occupy part of the limit (an earlier batch of direct runs made that mistake and was discarded):

| API replicas | Target RPS | Route | Achieved RPS | Errors | p50 | p93 | p97 | p99 | Connections |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 200 | direct | 200 | 0 of 12,002 (0.0 %) | 16.5 | 30.3 | 42.1 | 72.3 | 27 |
| 1 | 200 | pgbouncer | 200 | 0 of 12,002 (0.0 %) | 20.4 | 41.0 | 67.7 | 121.7 | 23 |
| 3 | 450 | direct | 443 | 848 of 26,727 (3.2 %) | 38.0 | 282.1 | 481.8 | 704.8 | **97 / 100** |
| 3 | 450 | pgbouncer | 439 | 0 of 26,669 (0.0 %) | 469.9 | 965.9 | 1192.4 | 1444.8 | 41 |
| 3 | 600 | direct | 589 | 14,057 of 35,623 (39.5 %) | 306.3 | 549.4 | 637.3 | 739.3 | **97 / 100** |
| 3 | 600 | pgbouncer | 466 | 0 of 28,366 (0.0 %) | 797.4 | 1280.4 | 1579.5 | 1827.1 | 41 |
| 1 | 350 | direct | 284 | 386 of 17,294 (2.2 %) | 613.4 | 3709.5 | 4979.1 | 5195.0 | 82 |
| 2 | 350 | direct | 349 | 0 of 21,003 (0.0 %) | 35.5 | 110.9 | 152.3 | 214.5 | 74 |

Reading the table: (1) the **connection wall** costs errors, not just latency: 3 replicas at 450 RPS lose 3.2 % of requests to `too many clients` while p50 is still 38 ms; (2) **PgBouncer removes it** (0 errors, 41 server connections at any replica count) at the cost of one hop (+4 ms p50 at 200 RPS) and, once the host's CPU is saturated (~450 RPS here), queueing instead of errors; (3) the **API is the first bottleneck** on one host: one replica collapses at 350 RPS (p99 5.2 s) and two replicas serve it at p99 215 ms with 0 errors. CPU snapshot (`docker stats`, from an earlier 3 × 450 RPS run): the three API containers 300–350 % each, Postgres 152 %, k6 42 %.

**Chaos drill, 200 RPS for 180 s** (`scripts/chaos.py`, `m6-chaos-final.json`; DB at ~890 k outbox rows): Redis stopped for 20 s, publisher and feature-updater SIGKILLed, every app DB connection terminated, a 2 s `ACCESS EXCLUSIVE` lock on `outbox_events`. Result: **outbox = topic = inbox (892,881 events), 0 new DLQ, 37 duplicate deliveries absorbed by the inbox**. k6: 35,837 requests, **33 failed (0.09 %)**, all `503 database-unavailable` (retry-safe); p50 **22.6** / p93 **279.3** / p97 **977.6** / p99 **2,096.4** ms, max 5.8 s. Attribution (Prometheus, 10 s steps): during the Redis outage the HTTP p99 stayed at 84–130 ms (circuit breaker); the tail is the lock. The lock request queues behind the publisher's open transaction, and inserts queue behind it, so stage p99 reached 4.9 s in `idempotency` and 3.0 s in `persist`, and 33 requests hit the 5 s `command_timeout`. That is F4d's designed outcome (bounded wait, then 503 with nothing written). An earlier run on a smaller DB (251,545 events) had p99 471 ms and 1 failure of 35,846.

### 2026-12-03: M5 hot path, 200 RPS (body-size + CORS middleware added)
| Run | Requests | RPS | Errors | **p50** | **p93** | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| 1 | 12,002 | 200.0 | 0 | **12.48 ms** | **21.50** | **31.00** | **57.27** | 137.83 |
| 2 | 12,002 | 200.0 | 0 | **12.90 ms** | **26.42** | **39.21** | **62.78** | 189.84 |
| 3 | 12,002 | 200.0 | 0 | **12.19 ms** | **19.23** | **26.02** | **44.62** | 132.82 |

Same method and host as M3, API + outbox-publisher + feature-updater containers. Within run-to-run noise of M3 (p50 ≈ 12.8–13.0, p99 52–56 ms): the middleware is not measurable at this rate. Summaries: `load/benchmarks/2026-12-03-m5/`.

### 2026-11-16: M3 hot path, 200 RPS (outbox write + both workers running)
| Run | Requests | RPS | Errors | **p50** | p90 | **p93** | p95 | **p97** | **p99** | max |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 12,002 | 200.0 | 0 | **12.77 ms** | 19.69 | **22.11** | 24.93 | **31.54** | **55.39** | 111.13 |
| 2 | 12,002 | 200.0 | 0 | **12.99 ms** | 19.88 | **22.33** | 24.80 | **30.75** | **51.84** | 132.48 |
| 3 | 12,001 | 200.0 | 0 | **12.98 ms** | 19.72 | **22.19** | 25.46 | **32.81** | **56.12** | 100.03 |

Same method and host as M2 (below), with `outbox-publisher` and `feature-updater` running as containers, so the hot path now also inserts the outbox event. Compared with M2, p50 rose by about 2 ms (one more insert per request) and p99 stayed within the M2 range. Every event from these runs reconciled (published and consumed exactly once). Summaries: `load/benchmarks/2026-11-16-m3/`.

### 2026-11-16: M3 event pipeline drills (real compose stack)
| Drill | What happened | Result |
|---|---|---|
| Chaos (`m3-chaos3`) | 200 RPS for 60 s; `SIGKILL` outbox-publisher at about 20 s (restarted 10 s later), `SIGKILL` feature-updater at about 40 s (restarted 5 s later) | API: 0 errors, p50 12.61 / p93 20.87 / p97 29.08 / p99 55.18 ms. 1,800 events queued in Postgres while the publisher was dead. Backlog of 2,155 back under 200 within 3 s of restart. **Reconciled: 36,002 outbox = 36,002 on topic = 36,002 consumed, 0 DLQ** |
| Backlog drain, 1 replica (`m3-backlog-1`) | Consumer stopped for a 60 s load (12,001 events), then 1 replica started | **754 events/s** (12,001 in 15.9 s); reconciled |
| Backlog drain, 3 replicas (`m3-backlog-3`) | Same, 3 replicas (`--scale feature-updater=3`) | **1,419 events/s** (12,001 in 8.5 s, including start-up and rebalance); reconciled |

These are cumulative counts across the session, so each drill's reconcile covers every earlier event too. Drills were run with the procedure in `load/README.md` (script `make reconcile` / `apps.worker reconcile --strict`).

**What changed to get there (same day):**
1. The first chaos run reconciled only after about 2 minutes: the consumer did about 80–160 events/s against 200/s of inflow, so lag grew without bound. Per message it paid one thread hop to poll, one synchronous offset commit and one database transaction.
2. Batch polling plus one offset commit per batch was not enough on its own (about 160/s).
3. **Batch inbox** (one multi-row inbox insert, one transaction and one commit per up to 200 messages, with per-message fallback on error) brought it to 754 events/s per replica (ADR-032).
4. The first run also stalled for about 30 s after the consumer was killed (Kafka's 45 s session timeout). With `session.timeout.ms=10000` it fails over in about 10 s.

### 2026-11-16: M2 hot path, 200 RPS (acceptance run)
| Run | Requests | Achieved RPS | Errors | p50 | p90 | p95 | **p99** | max |
|---|---|---|---|---|---|---|---|---|
| 1 | 12,002 | 200.0 | 0 | 10.28 ms | 13.76 ms | 16.51 ms | **44.03 ms** | 202.73 ms |
| 2 | 12,001 | 200.0 | 0 | 10.86 ms | 14.93 ms | 17.90 ms | **41.75 ms** | 80.47 ms |
| 3 | 12,002 | 200.0 | 0 | 11.29 ms | 17.64 ms | 24.03 ms | **59.09 ms** | 156.57 ms |

Raw k6 summaries: `load/benchmarks/2026-11-16-m2/run{1,2,3}.json`.

**What each request does:** API-key check (cached in-process), rate limit (Redis), idempotency claim, read 30 days of customer history, velocity windows (Redis, Lua), features, 7 rules, LR model, policy, then insert the transaction, risk decision and audit event, store the idempotent response, commit, and record the payment in the Redis window. OpenTelemetry export to the collector stays on.

**Method:**
- Script: `load/transactions.js` (k6 `constant-arrival-rate`, 200 iterations/s for 60 s, 100–400 VUs), run as `docker compose --profile bench run --rm --no-deps k6 run --summary-export … /load/transactions.js`. That's what `make load` / `./scripts/dev.ps1 load` do.
- API: `infra/api/Dockerfile` image, uvicorn with **4 workers**, compose profile `bench` (`make bench-up`). Postgres 16, Redis 7.4, Redpanda and the OTel collector come from `docker-compose.yml`. k6, API and data stores share one Docker network, so no host port forwarding is in the path.
- Data: `backend/scripts/seed_history.py --name k6 --customers 2000` seeded 93,504 history rows (30 days); k6 picks random customers `cus_00000..cus_01999`, random merchants, amounts 5.00–99.99 USD and a fresh Idempotency-Key per request.
- Runs back to back on one warm API container, after one warm-up run.
- Code: commit `960d866` plus the M2 changes (committed together with these results).

**Host:** Intel Core i7-14700 (20 cores / 28 threads), 15.7 GB RAM, Windows 11 Pro (build 26200), Docker Desktop 29.9.2 on WSL2 (kernel 5.15.167.4), Docker VM with 28 CPUs and 7.6 GiB RAM. Every service ran on this one machine.

**Afterwards:** `backend/scripts/verify_decisions.py` replayed all 143,464 decisions in the database (benchmark plus earlier runs) with 0 mismatches.

**Caveats:**
- The decision mix under this load is **not representative**: 92% decline. 200 RPS over 2,000 customers gives each customer several payments a minute, which is exactly the velocity pattern the rules flag. This benchmark measures latency and throughput, not fraud rates; see MODEL_CARD.md for those.
- During the runs the API logged 6 rate-limiter Redis timeouts (50 ms budget). Each one failed open as designed.

### What did not work first (same day, kept for the record)
| Attempt | Result | Cause | Fix |
|---|---|---|---|
| API on the Windows host, 1 uvicorn worker | 132 RPS achieved (3,771 iterations dropped), p99 8.9 s, min 72 ms | One process is CPU-bound at about 10 ms of Python per request | Several workers |
| API on the Windows host, 4 uvicorn workers | p99 109 ms; 25 of 12,001 requests hung until k6's 60 s timeout | uvicorn workers on Windows sometimes fail `listen()` on the shared socket (`OSError [WinError 10022]`) and are restarted; killing a parent leaves orphaned workers accepting connections | Benchmark the API in a Linux container (ADR-022). Added bounded DB timeouts (`command_timeout`, `pool_timeout` 5 s) so a stalled query fails fast instead of hanging |
| Linux container, before optimisation | p99 49 / 156 / 67 ms (one run over target) | Each request made about 17 network round trips, including a separate auth transaction | In-process cache for API-key lookups (10 s TTL, ADR-024) and `now()` returned by the idempotency claim: about 5 fewer round trips per request |

## Environment facts (not benchmarks)
- 2026-11-05, Windows 11 dev host: opening a new asyncpg connection to `localhost` took 2.04 s versus 0.01 s for `127.0.0.1` (IPv6-first resolution). This is why all URLs use 127.0.0.1 (ADR-009).
- 2026-11-16, same host: a Postgres `SELECT 1` round trip from the host through Docker Desktop's port forwarding averaged 0.37 ms over 100 calls.

## Required record for every run
- Git commit, date, script path and arguments
- Host: CPU, RAM, OS, Docker resources; which services were co-located
- Warm-up, duration, arrival rate / VUs
- Achieved RPS, p50 / p93 / p97 / p99, error rate; per-stage breakdown from `decision_stage_duration` (M6)
- Anything abnormal
