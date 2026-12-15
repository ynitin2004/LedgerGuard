# Roadmap after M9

> **Status: M9.1 implemented (Supabase key rotation pending, user); M11, M12 and M13 done (2026-12-09); M14 done (2026-12-10, ADR-052); M15 done (2026-12-10, ADR-053); M16 done (2026-12-14, ADR-054, added after this roadmap); M10 planned.** The "State on 2026-12-07" table below is a snapshot from before M9.1; [TASKS.md](TASKS.md) has the current state of each item. Milestone checklists live in
> [TASKS.md](TASKS.md); the decisions behind this roadmap are ADR-046, ADR-047 and ADR-048 in [DECISIONS.md](DECISIONS.md);
> the console design direction is [DESIGN.md](DESIGN.md).

## Where this comes from
*Final Project Plan v2* ends at M10 (deploy). On 2026-12-07 the user supplied an external review, "Repository-Level Gap
Assessment & Redesign Roadmap", and four reference designs for the analyst console. That review was a static read of the
repository: it ran no tests and no benchmarks. This file is that review after checking each point against the code and
the docs on 2026-12-07. Where the review and the repository disagree, the repository wins and the difference is noted.

The objective is unchanged: a portfolio-grade AI and backend engineering project on synthetic data. It is not a
commercial fraud product.

## The review's points, checked against the repository
| Review item | State on 2026-12-07 | Goes to |
|---|---|---|
| Reconcile README, TASKS and milestone status | Was stale (status table, README headline, ADR index, several banners). Fixed in the docs on 2026-12-07 | done |
| Re-run benchmarks, record commit and configuration | Done in M9.1: replay 1,037,781 decisions with 0 mismatches; hot path p99 77–256 ms at 1.40 M transactions, target met in 1 of 3 runs; cause found and fixed (ADR-050): p99 60.9–89.5 ms, target met in 5 of 5. Clean re-measure done 2026-12-09: target met in 5 of 5 isolated runs, 0 of 3 with the investigators on the same host (BENCHMARK.md) | M9.1 ✅ |
| Human review of RAG claims | Done 2026-12-09: 40 of 40 labelled, judge-human agreement 0.875, no false passes (BENCHMARK.md) | M9.1 ✅ |
| Secrets review | No secret is tracked in git (pattern search over tracked files and history of the ignored files). Open: rotate the Supabase secret key that was pasted in chat; disable public sign-up; the dev secrets from `.env.example` are not refused in production | M9.1 |
| Device, IP, email, card signals; entity relationships | Absent. A payment carries 5 fields (`merchant_id`, `merchant_category`, `customer_token`, `amount_minor`, `currency`). Of the 9 features, 2 describe the payment's amount and 7 the same customer's history; none links customers to each other. No linkage table or query exists | M11 |
| Behavioural features | Partly there: velocity (5 min, 1 h), amount z-score, new merchant, category share, failures in 24 h | M11 |
| LightGBM challenger | Absent. `HistGradientBoostingClassifier` was compared once and not adopted (PR-AUC 0.5344 against 0.5358, ADR-005) | M12 |
| Calibration, Brier score, PR curves, cohort metrics, threshold optimisation | Absent (MODEL_CARD: "Calibration is not measured yet"). Thresholds are set by hand in `backend/policy/v1.0.yaml` | M12 |
| Model artifact checksums | **Built** in M2: sha256 stored in `model_registry` and re-checked on every load; versions are immutable (ADR-020) | — |
| Shadow evaluation, controlled promotion and rollback | Was absent (activation took effect per process on restart, so 4 API workers could serve different versions). M12 implemented shadow scoring, activation within 5 s in every process and audited rollback (ADR-048) | M12 |
| Outcomes: disputes, chargebacks, confirmed fraud, label provenance | Absent. Analyst overrides are stored as decisions and actions but never used as labels | M13 |
| Leakage-safe training data | Partly: the split is by time, but the same customers are on both sides and labels arrive with no delay | M12, M13 |
| Risk overview; model and rule visibility | **Built** (committed in M9.1): `/v1/overview`, `/v1/risk/config`, console pages Overview and Rules | M9.1 ✅ |
| Case timeline | **Built** in M9 (case actions). No customer or transaction timeline | M14 |
| Entity graph view, related entities | Absent; needs M11 data first | M14 |
| Case SLA and priority | Priority exists (1 decline, 2 review). No due time, no assignee list (due time and assignee directory added in M14, ADR-052) | M14 |
| Live case updates (SSE) | Absent. Pages revalidate after each action | M14, only if justified |
| Event replay, DLQ operations, reconciliation, failure drills | **Built** in M3 and M6 (`replay-dlq`, `reconcile --strict`, `scripts/chaos.py`) | — |
| Webhook redelivery | Operator command added in M9.1 (`webhook-redeliver`, ADR-049); no delivery-log endpoint | M9.1 ✅ (command), M15 ✅ (endpoint) |
| Event schema compatibility tests | Schema registry with versions is built; consumer contract tests are not (`backend/tests/contract/` was planned in M3 and never created; built in M15) | M15 ✅ |
| Production Compose, TLS, backups, image build in CI, deployment checks | Absent | M10 |
| Tenant isolation tests incl. graph links and events | Isolation is by query filters (no RLS). Tested for cases, transactions, feature history, overview. Not tested: `/decisions` across clients, webhook endpoint list and delete | M9.1, M11 |

## Defects found while checking
Found by reading the code on 2026-12-07. Each one still needs a failing test before its fix (M9.1).

1. **The summariser can overwrite an analyst's decision.** `SqlCaseRepository.finish()` updates a case by id with no
   condition on its status (`infrastructure/db/repositories.py`), while the state machine allows approve, decline and
   escalate while a case is `summarizing` (`domain/cases.py`). A case closed during summarisation is set back to
   `summarized` or `needs_review`.
2. **`verify-decisions` fails after any analyst override.** The script replays every `risk_decisions` row, including
   override rows whose `policy_version` ends in `+analyst_override`; `application/replay.py` compares `policy_version`,
   so those rows can never match. CI does not see it because it runs the check before any override exists.
3. **A disabled webhook endpoint still receives its pending retries.** `lease_due` does not look at the endpoint's
   status, although the `DELETE` endpoint documents that "pending retries stop".

Weaknesses that are not bugs but belong on the list:
- Nothing refuses the dev values of `LG_JWT_SECRET` and `LG_WEBHOOK_MASTER_KEY` from `.env.example`, or `webhook_allow_insecure` set to true, when `LG_ENV=production`.
- `JwtVerifier.verify` is synchronous and fetches the JWKS over the network on a cache miss, inside the event loop.
- `assigned_to` is free text; any analyst can approve or decline an escalated case (no role gate on escalation). (Fixed in M14, ADR-052.)
- The model evaluation is optimistic: synthetic labels the features were designed to catch, no customer-disjoint
  split, no label delay or noise.

## Milestones, in the order they run
Plan v2 gives no acceptance criteria for these, so each has **provisional targets**, fixed before the work starts, as
M8.1 did (ADR-044). The design of each milestone is agreed in chat first, then recorded as an ADR.

| M | Name | Why now | Provisional targets |
|---|---|---|---|
| 9.1 | Evidence hygiene and fixes | Later numbers are only credible on a correct base | The 3 defects have regression tests and are fixed. `verify-decisions` passes on the current database, overrides included. Hot path re-measured at 200 RPS with p50/p93/p97/p99, commit and configuration recorded. Human review scored. Supabase key rotated |
| 11 | Fraud signals | Every later milestone needs richer data | Synthetic device, IP, email and card-fingerprint identifiers on payments; shared-device and shared-IP fraud scenarios; identifier columns on the payment row and link queries in Postgres (ADR-047); one scenario works end to end (payment → features → rule or model → case evidence) before a second is added. Model compared with and without the new feature family on the same split. No cross-tenant link, proven by tests. Hot path still p99 < 100 ms at 200 RPS **Outcome (2026-12-09):** the device scenario end to end; shared-IP not built; benchmark 2026-12-09: target met in 4 of 5 runs with device IDs, related graph p99 8.7–12.0 ms |
| 12 | ML evaluation and governance | Honest measurement before any claim | Customer-disjoint temporal split; Brier score and reliability plot; PR curves; cohort metrics (by scenario, amount band, new and returning customers); threshold search with the chosen operating point justified; LightGBM challenger report; shadow scoring of a challenger on live traffic without changing any decision; activation that all API processes pick up without a restart, and a rollback command |
| 13 | Outcomes feedback | Labels are what a fraud system learns from | Simulated disputes and chargebacks arriving days after the payment; every label has a source and an "available at" time; training sets built only from labels available at the cut-off, proven by a test; analyst dispositions recorded as one label source; model metrics over time from arrived labels |
| 14 | Analyst console v2 | The UI follows the data, never ahead of it | The four reference layouts in [DESIGN.md](DESIGN.md), dark palette kept; no screen shows a value the backend does not produce; Playwright flows and screenshots at 1440, 834 and 390 px |
| 15 | Reliability | Close the gaps the failure matrix still lists | Event contract tests for every `(type, version)`; webhook delivery log and redelivery endpoint; failure drills extended to the new consumers; benchmark regression check against the M9.1 numbers |
| 10 | Deploy | Last, so the public demo shows the finished system | Unchanged from plan v2: public URL on one EC2 host, `docker compose up` on a clean box in < 5 min, all docs consistent. Adds backups with a tested restore |

M10 keeps its number from plan v2 and its EC2 target (user decision, 2026-12-07). Only its position changes.

## What will not be built
Recorded in ADR-046. Each needs a measured reason and a new ADR to change.
- No Kubernetes. One host with Compose; the ECS path stays documentation.
- No split of the monolith into services (ADR-001).
- No graph database before a Postgres link query shows a measured limit (ADR-047).
- No replacement of the retrieval stack (ADR-040 to ADR-044). Golden v2 is spent; new tuning needs a v3 set.
- No LLM in the decision path. The investigator stays advisory.
- No real card data: synthetic identifiers only, never a PAN or CVV.
- No map view in the console: no geographic data is planned.

## Models and their licences
| Use | Model or library | Licence | Cost |
|---|---|---|---|
| Risk scoring (serving) | Logistic regression, trained with scikit-learn 1.9.1, scored in pure Python | BSD-3-Clause (package metadata) | free |
| Challenger (measured in M2) | scikit-learn `HistGradientBoostingClassifier` | BSD-3-Clause | free |
| Challenger (M12) | LightGBM 4.7.0, ML container only; served in shadow by a pure-Python tree scorer | MIT (package metadata) | free |
| Embeddings | `BAAI/bge-small-en-v1.5` through fastembed 0.9.1, local | fastembed: Apache-2.0 (package metadata). Model: MIT per its model card (not re-checked here) | free |
| Reranker | `Xenova/ms-marco-MiniLM-L-6-v2-int8` (the int8 file of `Xenova/ms-marco-MiniLM-L-6-v2`), local | Apache-2.0 per its model card (not re-checked here) | free |
| Case summaries, faithfulness judge | OpenAI `gpt-5.4-nano`, `gpt-5.4-mini` | **Proprietary, paid** | inside the $2 cap; mock by default |

The OpenAI model is the only closed component, and the system runs without it (`LG_LLM_PROVIDER=mock`).

## How far this can go, and what it costs
**Cost.** M9.1 to M15 need no new spend: every tool is open source, the data is synthetic and the work runs on the
development machine and in GitHub Actions. LLM spend stays inside the remaining budget ($1.816917 of $2.00 on
2026-12-07, [LLM_COSTS.md](LLM_COSTS.md)). The one planned cost is the EC2 host for M10.

**Reachable.** The engineering depth expected of the core of an early-stage risk startup: correct money handling under
concurrency and failure, replayable decisions, an event backbone that reconciles exactly, entity-link features, an
honest model evaluation with calibration and delayed labels, shadow deployment, an investigation console, and evidence
for every claim.

**Not reachable, at any budget available to this project.** The fraud *performance* of a card network or a large issuer.
That comes from things a solo synthetic project cannot have:
- real labelled transactions, in the billions, with real chargebacks;
- data shared across many merchants and issuers, so one bank's fraud protects the next;
- real device and network intelligence collected from customers' browsers and phones;
- audited compliance (PCI DSS, SOC 2) and round-the-clock operations;
- throughput in the tens of thousands of decisions per second across regions.

So the claims stay inside what is measured: every model and retrieval number in this repository is on synthetic data
and says so. Nothing here should be presented as comparable to a production fraud system's accuracy.

## Rules for numbers
- A number goes into BENCHMARK.md or MODEL_CARD.md only if a repository script produced it (CLAUDE.md).
- Every benchmark reports p50, p93, p97 and p99, with the commit, the hardware and the configuration.
- A README or post may quote only numbers that can be reproduced from a published commit.
