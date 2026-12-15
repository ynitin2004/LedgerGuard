# Testing Strategy

## Layers
| Suite | Location | Needs | Status |
|---|---|---|---|
| Unit | `backend/tests/unit/` | nothing | **M0: health/readiness, correlation IDs. M1: validation, problem+json** |
| Integration | `backend/tests/integration/` (marker `integration`) | Docker (Testcontainers) | **M0: migrations gate readiness. M1: transactions API as the app role** |
| Property | Hypothesis, in unit/ | nothing | **M1: canonical hashing, amount invariants. M2: feature invariants, replay from JSON snapshots** |
| ML | `backend/tests/unit/test_model_training.py` | numpy (CI) | **M2: retraining reproduces the committed artifact and metrics; pure-Python scoring = scikit-learn** (skipped where numpy cannot load) |
| Concurrency | `backend/tests/concurrency/` (marker `integration`) | Docker | **M1: 50 concurrent same-key → 1 row; 20 different bodies → 1×201 + 19×409** |
| Failure | `backend/tests/integration/test_failures.py`, `test_kafka_pipeline.py`, `scripts/chaos.py` | Docker | **M6: every FAILURE_MATRIX row has a test or the chaos drill** |
| Contract | `backend/tests/contract/` | nothing | Planned (M15). First planned for M3 and not built; the directory does not exist. Schema versions are covered by `backend/tests/unit/test_events.py` |
| Evals | `backend/scripts/eval_retrieval.py`, `eval_rag.py`, `eval_faithfulness.py` + `backend/evals/golden_v1.yaml` | Postgres + ingested corpus (+ fastembed models for dense/rerank) | **M7: tsvector baseline runs in the CI stack job. M8: `evals.yml` fails if recall@6 of the shipped pipeline drops > 3 points below `evals/baseline.json`; faithfulness is run on demand (real LLM, costs money; mock = $0)** |
| Load | `load/` (k6 via Docker), `scripts/scale_test.py` | stack | **M2: hot path. M6: hot, mixed, soak, chaos, scale (p50/p93/p97/p99)** |

## Principles
- Test behaviour at boundaries, not implementation details. Inject dependencies through `create_app(settings, probes=...)` and constructor arguments, not monkeypatching.
- Integration tests use the **same Postgres image as compose** (`pgvector/pgvector:0.8.0-pg16`).
- Tests never read the developer's `.env`. `backend/tests/helpers.py:make_settings()` builds isolated settings and points optional dependencies at closed ports.
- Integration tests connect the API as the least-privilege `ledgerguard_app` role, exactly as deployed; fixtures and assertions use the owner (`backend/tests/pg.py`). Each test creates its own API client, so tests sharing a module-scoped container stay independent.
- Async scenarios run with `asyncio.run()` inside plain tests (no pytest-asyncio): every scenario owns its event loop, engine and app lifespan.
- No production credentials anywhere. The LLM is mocked in tests (M4).
- Report real results; a skipped or failing test is never reported as passing.

## Commands (verified 2026-11-06 on Windows 11, Docker Desktop)
```powershell
uv run python -m pytest                       # all (2026-12-04): 210 passed (~2.5 min)
uv run python -m pytest -m "not integration"  # unit + property: 85 passed, 1 skipped (~8 s)
# A skip there was the scikit-learn test: numpy could not load on the first PC until 2026-12-09 (ADR-021 update); it runs in CI.
./scripts/dev.ps1 test              # same as `make test`
```
Test counts on this page and in TASKS.md are the counts on the dates shown (210 on 2026-12-04 for M6; 251 for M8). The suite has not been re-counted since; M9.1 re-runs it and records the result.

## Planned test work (ADR-046)
- **M11:** link features, replay of new-version decisions, no link across tenants.
- **M12:** shadow scoring changes no decision; activation reaches every API process.
- **M15:** contract tests for every released `(event type, version)`.

## M0 test inventory
- `backend/tests/unit/test_health.py`: `/healthz` is 200 with every dependency down; `/readyz` ready, degraded (optional failing → 200), not_ready (required failing → 503), and probe timeout.
- `backend/tests/unit/test_correlation.py`: valid IDs are echoed, missing IDs get a UUID, unsafe IDs (CRLF injection, spaces, >128 chars, markup) are replaced.
- `backend/tests/integration/test_db_readiness.py`: a fresh DB → 503 "migrations not applied"; `upgrade head` → 200 with `revision=0001`; `downgrade base` → 503; re-upgrade → 200.

## M1 test inventory
- `backend/tests/unit/test_idempotency_hash.py` (Hypothesis): key order never changes the hash; canonical JSON round-trips; currency case and field order do not change the request hash; any amount change does; digests are SHA-256 hex.
- `backend/tests/unit/test_transaction_validation.py`: floats, numeric strings and booleans rejected as `amount_minor`; range 1..2^63−1 (property-tested in the domain); currency, MCC and token formats; unknown fields rejected; API key generation and hashing.
- `backend/tests/unit/test_problems.py`: 404/405/500 are problem+json with the correlation ID (exactly once, including on unhandled 500s); no exception text leaks; 401 without touching the DB; OpenAPI documents the error responses.
- `backend/tests/integration/test_transactions_api.py`: create + get; audit row and stored response written in the same transaction; replay (field order, currency case); 409; per-client key scoping and cross-client 404; 401 for missing, unknown and revoked keys; 422 for missing or invalid Idempotency-Key; expired key treated as new + janitor purge; app role cannot UPDATE/DELETE/TRUNCATE audit events, INSERT API clients or run DDL.
- `backend/tests/concurrency/test_idempotency_race.py`: 50 concurrent identical requests → 50×201 with identical bodies, 49 `Idempotent-Replayed`, 1 transaction row, 1 audit event; 20 concurrent different bodies on one key → 1×201 + 19×409, 1 row.
- `backend/tests/integration/test_db_readiness.py` now round-trips `0002` too (downgrade to base, upgrade head).

## M15 test inventory (in progress)
- `backend/tests/contract/test_schemas.py` (unit): the released set equals the files in `tests/contract/released/`; each released version keeps its frozen shape (field names, types, formats, required, extra forbidden); each example covers every field and survives the Kafka round trip; an extra or missing field and an unreleased version are poison. Adding a version: `uv run --directory backend python -m tests.contract.released` writes the missing shape file and never overwrites one.
- `backend/tests/contract/test_consumers.py` (integration): feature-updater, shadow-scorer, investigator and webhook-sender handle each released example (ids swapped for real rows) through the inbox; `transaction.evaluated` v1 does each consumer's work, a redelivery is dropped by every inbox, `transaction.decision_overridden` v1 is acted on only by the webhook sender; the outbox events of a real payment and a real analyst override parse as their released version with exactly the example's fields.

- `backend/tests/integration/test_webhook_delivery_log.py`: the log is the merchant's only (404 for another), newest first over cursor pages with no repeats, `status=dead` filter, 400 bad cursor, 422 bad status; redelivery is 404 for another merchant, 409 for a non-dead attempt, 202 with attempt 6 for the dead one, 409 on repeat, audited as the merchant, and succeeds when the receiver is back; 8 concurrent requests schedule exactly one attempt; a disabled endpoint keeps its log and refuses redelivery.
- `test_worker_query_plans.py::test_the_merchant_delivery_log_pages_on_its_index`: the repository's log query uses `ix_webhook_deliveries_endpoint_created_at` (or the dead partial index) with no Sort. Since M15 every plan test uses `PREPARE` + `EXPLAIN EXECUTE` under `plan_cache_mode = force_generic_plan`, the plan a cached asyncpg statement ends up with; a plain `EXPLAIN` with values always gets a custom plan and hid two lost partial indexes.
- `backend/tests/integration/test_failures_m15.py` (FAILURE_MATRIX F15–F17): shadow model switched v3 → v2 → none mid-stream (each score names its version, none scored without a shadow model, redelivery not re-scored, decisions unchanged); the model watcher with real connection-refused errors keeps serving v1, then picks up v2; an outcome whose connection is killed mid-request is 503 with nothing written and records once on retry, and 20 concurrent reports of one reference give one 201 and 19 × 409.
- `test_model_metrics.py::test_a_run_that_dies_before_commit_writes_nothing` (F18).
- `backend/tests/unit/test_bench_regression.py`: the regression check parses the committed M12 k6 summaries, the committed baseline is what the script builds, and the rule passes iso1–3, fails iso4–5 + dev1 (25 %), fails the investigator runs (drops, 100 ms) and refuses fewer than 3 runs.

## M14 test inventory (done)
- `backend/apps/web/e2e/analyst-flow.spec.ts` and `console-pages.spec.ts` (Playwright, needs the stack and seeded users): the flows listed in TASKS.md M14; `screenshots.spec.ts` writes the review screenshots at 1440, 834 and 390 px (`SCREENSHOTS=1`).
- `backend/tests/unit/test_case_duties.py`: due time by priority (4 h, 24 h); no restriction outside escalation for any status and action; an admin may do anything on an escalated case; an analyst may close an escalated case only as its assignee, may never reassign it, and may always add a note.
- `backend/tests/integration/test_console_v2.py`: queue items carry score, current decision, due time (created + 4 h / 24 h), customer, payment time and tenant; after an approve the case appears only under `current_decision=approve`, and the stored resolution equals the latest risk decision; `/v1/overview` `previous` counts the window before; the analyst directory (recorded on first request, listed per tenant, admin sees tenants and no admins), assignee 422 for unknown, other-tenant analysts and admins, also when an admin assigns; escalation clears the assignee: take, escalate, then close is 403, reassigning is 403, an admin assigns, the assignee declines (resolution `decline`), refused actions leave no trace; `/v1/models` scoped to the tenant's clients (other tenant 404, admin sees all). `test_analyst_api.py`'s state-machine walk now has an admin reassign after the escalation.

## M13 test inventory (done)
- `backend/tests/unit/test_model_monitoring.py`: simulated outcome rates and delays on 200,000 payments (chargeback 80 %, confirmation 15 %, 5 % unlabelled; 0.3 % friendly fraud, 2 % refunds; chargeback delay 3–25 days with median 10); same seed, same outcomes; `decide` gives exactly `RiskEngine.evaluate`'s decision and model score with lr-v2; weekly precision, recall and PR-AUC computed by hand, weeks split at Monday 00:00 UTC, undefined metrics are None; the "degraded" rule: more than 10 points below the previous 4 weeks' mean (exactly 10 is not), at least 30 frauds, needs 4 consecutive weeks each with a recall, baseline is the 4 weeks just before.
- `backend/tests/integration/test_model_metrics.py`: `simulate_outcomes.history` on a small client (only generator labels, none after now or before its payment); two metric runs as the app role append one row per model and week each; `GET /v1/admin/model-metrics` returns the newest run first, grouped by model (v1 active, v3 shadow), with the stored numbers; analyst 403, `runs=51` 422. `live` mode posts every planned outcome through `POST /v1/outcomes` (201), and a second run gets 409 and records nothing. Snapshot CHECKs (role, counts, metric range) and append-only grants.
- `backend/tests/unit/test_labels.py`: the kind implies the label (a chargeback is never legitimate); only an analyst disposition brings its own; `occurred_at` between the payment and now, with a time zone; `occurred_at` within the 5-minute skew is clamped, beyond it refused; the label as of a time uses only what had arrived, priority beats recency, recency then recording order break ties, analyst labels only when asked; Hypothesis: labels arriving after a cut-off never change the label as of it.
- `backend/tests/integration/test_outcomes.py` (API as the app role): a chargeback is recorded once with server time and audited; a replay returns the stored response; a changed body under the same key is 409; the same reference under a new key is 409 `outcome-reference-exists`; each kind gets its implied label; future, pre-payment, naive and analyst-kind outcomes, a client-sent label, and another merchant's or an unknown transaction are rejected and leave no row; valid retries under the keys of a 422 and a 404 succeed (no key kept); payment and outcome keys do not collide, even a payment key shaped like a prefixed outcome key; the same instant in another UTC offset replays; the app role cannot UPDATE or DELETE labels; the CHECKs reject a label that contradicts its kind (NULL-safe) and analyst rows from other sources.
- `backend/tests/unit/test_dataset_cut.py`: Hypothesis: the set built from everything equals the set built from only the payments and labels known at the cut-off (with and without analyst labels); every row is at least 21 days old at the cut-off, the counts add up, and an earlier cut-off never has a row a later one lacks. Examples: a chargeback counts only once it has arrived, a young payment is left out, analyst labels only when asked, `since` drops rows but keeps their history; the cut-off builder and the synthetic `build_rows` compute identical features. The properties were checked against three deliberate leaks (labels after the cut-off, payments after it as history, unmatured rows): each fails them.
- `backend/tests/integration/test_outcomes.py::test_the_dataset_is_cut_at_a_time_as_the_app_role`: `load_dataset` as the app role over backdated payments and labels: a chargeback that arrived after the cut-off is not in the set, another client's payment never is, analyst labels only when asked, a 5-day-old payment is excluded, `since` narrows the rows but the first row keeps its features (history is read from 30 days before `since`).
- `backend/tests/integration/test_analyst_api.py::test_approve_and_decline_record_analyst_labels`: approve and decline append one analyst label each (keyed by the override's decision ID, actor recorded, `available_at = occurred_at` = the action's transaction time, linked from the audit event); assign and note append none.

## M12 test inventory (done)
- `backend/tests/unit/test_model_evaluation.py` (Linux/CI and the ML container): device rings and customers never straddle the customer-disjoint split; the threshold search's vectorised policy gives exactly `Policy.decide`'s decision on every row, at thresholds 1.0, 1.1 and an extreme pair.
- `backend/tests/unit/test_risk_engine.py`: `policy/v1.1.yaml` pinned by SHA-256, and its thresholds are exactly the ones the evaluation's ship rule chose (`thresholds.decision` in `m12-model-eval.json`, raw scores, `ship` true).
- `backend/tests/integration/test_model_registry.py`: the shadow model loads as a tree and replay's `get` loads it too (ADR-054); activating an unknown version is a 404 on the admin endpoint, with nothing audited; activating the tree makes it decide and ends its shadowing; an unknown version (activate, shadow) and shadowing the active model raise and keep the current shadow; at most one shadow and never active and shadow at once (index, CHECK); activating a shadow LR ends its shadowing and `previously_active` follows activation order (on its own database); the app role cannot UPDATE, DELETE or TRUNCATE shadow scores.
- `backend/tests/integration/test_hot_activation.py`: two API processes on one database (refresh 0.2 s) both decide with v1; after an admin activation of v2 through one, both decide with v2 without a restart; a rollback through the other returns both to v1; since ADR-054 the shadow tree can be activated: both processes switch to v3 and a rollback returns both to v1; the audit log has exactly the activation and the rollback, each with the replaced version; every stored decision names the model that made it. Rollback with no earlier version is a 404. Three concurrent activations all succeed (role lock), and the audit rows form one serial chain ending at the active model.
- `backend/tests/unit/test_risk_engine_provider.py`: the provider swaps on a new active version and not otherwise; an engine a request already holds keeps its model; with nothing active it keeps the last model; a model that cannot load leaves the current engine serving; the watch loop keeps polling after failures, swaps once loading works, and stops when asked; a refresh interval between 0 and 0.1 s is refused; (M16, gate 4) a switch to the tree model `v3` serves thresholds 1.2 from `policy/by-model.yaml`, and a rollback to `v2` serves 1.1 again.
- `backend/tests/unit/test_real_data_mapping.py` (M16): the IEEE-CIS field mapping on made-up rows, both customer keys (card + address, and + the card's start day), the time split.
- `backend/tests/integration/test_shadow_scoring.py` (each test uses its own API client's events): payments decided by the API, then their `transaction.evaluated` events consumed by `ShadowScorer` through `process_batch` as the app role (so the INSERT grant is exercised): every decision gets exactly the score the tree gives its stored snapshot, and a second pass is all inbox duplicates. Identical payments decided with the shadow model registered and scored, then with no shadow model, get identical decisions, scores, reason codes, versions and snapshots; without a shadow model the events are consumed and nothing is scored.
- `backend/tests/unit/test_shadow_scorer.py`: the scorer writes the snapshot's score; it skips without writing when there is no shadow model, no decision row, or a snapshot missing the model's features (pre-M11); an override event is not scored; the model cache re-reads after 30 s, picks up a removed and then a new shadow, keeps the cached model when a refresh fails and raises when the first load fails.
- `backend/tests/unit/test_compare_shadow.py`: the comparison's pure-Python metrics (average precision, ROC-AUC with ties, Spearman, percentiles) on hand-checked values, and against scikit-learn/scipy where they load.
- `backend/tests/integration/test_reconcile_coverage.py`: `reconcile`'s set-inclusion query, run as the app role: a complete consumer, one that never ran (every event missing), one added late (only events past retention and before its first event are not checked), one with a gap after its first event (a real miss), and inbox rows whose outbox row was purged (not counted).
- `backend/tests/unit/test_tree_model.py`: the tree scorer goes left on `<=`; the probability is the sigmoid of the summed leaves; malformed trees (empty, misaligned, a child before its parent, a child out of range), unknown features and out-of-range splits are refused; LightGBM's nested dump flattens in pre-order; categorical and zero-as-missing splits are refused; `parse_model` picks the class by `algo` and loads the committed `lgbm-v3.json`.
- `backend/tests/unit/test_challenger_training.py` (Linux/CI and the ML container): retraining reproduces `lgbm-v3.json` tree for tree and metric for metric, and the pure-Python probability matches LightGBM's `predict_proba` within 1e-12 on all 29,321 held-out rows.

## M11 test inventory
- `backend/tests/unit/test_payment_identifiers.py`: identifiers are optional; a request without them has exactly the pre-M11 canonical fields (idempotent retries of old requests still match); with them they are part of the request identity; bad tokens, raw emails, upper-case hex, invalid IPs, IPv6 zone IDs and JSON numbers or booleans as IPs are rejected at the edge; the domain rejects the same bad values and, in addition, non-canonical IPs (the edge canonicalises them instead).
- `backend/tests/integration/test_payment_identifiers.py`: identifiers are stored (INET round trip) and echoed by POST and GET; an old-style request gets no identifier keys; a different `device_id` under the same Idempotency-Key is a `409`; a raw email is a `422` and writes nothing.
- `backend/tests/unit/test_device_features.py`: no device gives five zeros and leaves every other feature as before; customers per device count the payer and respect the 30-day window; device failures count every customer in 24 hours; devices per customer and the new-device flag, which stays 0 when a tenant starts sending devices to customers with device-less history; the default generator output hashes to the pre-M11 generator's (pinned sha256); rings are 5–15 new tokens on one device; rings reach `SHARED_DEVICE` and households do not; rules 1.1 = 1.0 + two rules, deciding exactly like 1.0 without a device; rule thresholds at 3/4 and 4/5; a pre-M11 snapshot (no device keys) still replays under 1.0.
- `backend/tests/integration/test_device_signals.py`: four customers on one device in tenant A give counts 1, 2, 3, 4 and `SHARED_DEVICE` on the fourth (rules 1.1); the same `device_id` in tenant B counts 1; a payment without a device gets all five device features at 0.
- `backend/tests/integration/test_worker_query_plans.py::test_the_hot_path_device_lookup_uses_the_partial_device_index`: the SQL the repository's `device_history` actually sends, EXPLAINed with sequential scans off, can use `ix_transactions_client_device_created_at` (it proves query and index match; the table is too small to prove the planner's free choice).
- `backend/tests/integration/test_device_cases.py`: a ring payment (4th customer on a device) fires `SHARED_DEVICE`, opens a case whose `device_link` item has the decision's `:DEVICE` ID, 4 customers and the 3 others by name; the related graph has the 4 customers, the ring device and the payer's own second device, and none of tenant B's customers on the same device string (B pays first, inside A's window, so only the API-client filter keeps them out: removing it makes the test fail); with one customer allowed per device the payer's edges survive and `truncated` is set; tenant B's analyst gets 404 and a merchant key 401; a payment without a device has no `device_link` and a one-node graph.
- `backend/tests/integration/test_worker_query_plans.py::test_the_related_graph_reads_devices_through_the_device_index`: with 20,000 device-less payments for the client and fresh statistics (sequential scans off, as in the other plan tests), the graph's second hop uses `ix_transactions_client_device_created_at` rather than the customer index.
- `backend/tests/unit/test_model_training.py::test_retraining_reproduces_lr_v2_and_its_comparison` (Linux/CI): `lr-v2` reproduces: features, coefficients, intercept and every stored metric (comparison, slices, gradient boosting).

## M9.1 test inventory
Each defect test failed before its fix (FAILURE_MATRIX D1–D3, ADR-049).
- `backend/tests/integration/test_investigation.py::test_an_analyst_action_during_summarising_is_not_overwritten` (D1): the analyst closes one case and escalates another while the worker holds the lease; both statuses stand and the summaries are stored.
- `backend/tests/unit/test_replay_overrides.py` (D2): an override passes verification and its engine row is still replayed; a tampered engine row still fails; an override that differs from its original (score, snapshot, model version, missing marker, no reference) or whose original is in another transaction fails.
- `backend/tests/integration/test_webhooks_admin.py`:
  - `test_a_disabled_endpoint_gets_no_more_retries` (D3)
  - `test_merchants_cannot_reach_each_others_decisions_or_endpoints`: merchant B gets 404 and no decision data for A's transaction, sees none of A's endpoints, and cannot delete one
  - `test_an_operator_can_redeliver_a_dead_webhook_once` and `test_dead_deliveries_of_a_disabled_endpoint_are_not_redelivered` (F11): attempt 6 is sent and succeeds, a second run schedules nothing, the action is audited; a disabled endpoint is skipped
- `backend/tests/unit/test_production_settings.py`: with `LG_ENV=production` the `.env.example` secrets and insecure webhooks are refused; real or unset secrets are accepted; other environments keep the dev values.
- `backend/tests/unit/test_m5_security.py::test_a_slow_jwks_fetch_does_not_block_the_event_loop`: a key fetch that blocks for 300 ms leaves the event loop responsive.
- `backend/tests/integration/test_worker_query_plans.py` (ADR-050): captures the SQL the repositories send for the case lease, the LLM budget sum and the merchant baseline, EXPLAINs it with sequential scans off, and asserts the planner can use `ix_investigation_cases_claimable`, `ix_llm_usage_paid` and an index-only scan on `ix_transactions_client_merchant_created_at`. Checked by removing the `cost_usd > 0` predicate: the budget test then fails.

## M9 test inventory
`backend/apps/web/e2e/analyst-flow.spec.ts` (Playwright, real stack, hosted Supabase Auth, video on) has 3 tests:
1. **Signed-out visitors:** redirected to /login, and a wrong password gets the generic message.
2. **Analyst A:** assign → note → approve (confirm dialog) → the case is closed. A second tab opened on the case before it closed gets the API's 409 when it approves. Signing out ends the session.
3. **Analyst B (another tenant):** sees the not-found UI, and none of A's case data (no case ID, no AI summary or evidence).

**How to run it:** locally only, with `npx playwright test` in `backend/apps/web`. It needs the API, the workers and the users from `seed_dashboard_users.py`.

**Results (2026-12-07):** 3 passed on the production build and 3 passed on `next dev`.

**Every run approves one open case.** Top up with `scripts/demo_payments.py`.

**CI** runs lint, type check, build and `npm audit` for the web app.

**Added in M9.1 (console work):**
- `e2e/console-pages.spec.ts`: the landing page is public and offers sign-in; analyst A sees the Overview with KPI numbers and the Rules table.
- `e2e/screenshots.spec.ts` (`SCREENSHOTS=1`): review screenshots of every page at 1440×900, 834×1112 and 390×844 into `e2e/screenshots/`. Skipped otherwise.
- `e2e/landing-assets.spec.ts` (`LANDING_ASSETS=1`): recaptures the console images used on the landing page (`public/landing/`). Skipped otherwise.
- `backend/tests/integration/test_analyst_api.py::test_overview_is_tenant_scoped_and_risk_config_shows_the_served_engine`: an analyst's overview counts only their tenant; `GET /v1/risk/config` returns the served rules, thresholds and model versions.
- **Result on 2026-12-07 (`npx playwright test`, `next dev`):** `5 passed, 4 skipped` (the skipped ones are the two opt-in capture specs).

## M8.1 test inventory
- `backend/tests/unit/test_rag_m8.py`:
  - Golden v2 is pinned by its sha256 and validates against the corpus.
  - The router picks the nearest document kind, along with a confidence.
  - The router boosts only when it is confident, and never drops a hit.
  - The router's descriptions cover every kind.
  - The parent context lists each parent document once, in rank order.
- `backend/tests/integration/test_chunks.py` (Postgres):
  - `search` reports the time of every stage.
  - The routed pipeline runs and reports its route stage.
  - Chunks carry their document title, and a title match ranks above a body match.
  - The retrieval service answers `/v1/retrieve` with ranked chunks and stage timings, using a pipeline built from fakes.

## M8 test inventory
- `backend/tests/unit/test_rag_m8.py`: every chunk carries its header and a stable `<source_key>#<n>` ID. Fixed windows overlap and cover the text. Recursive keeps paragraphs within 80 words. Semantic splits at the least similar sentence boundary. The dense index is exact cosine. RRF rewards agreement. Documents rank at their best chunk. Answer and judgement parsing: invalid JSON, wrong shape, missing verdicts. Claims citing unretrieved chunks are unsupported and are not sent to the judge. Faithfulness metrics, mock LLM answers for both RAG schemas, and `kb:` policy items in the evidence pack (truncated to 400 characters).
- `backend/tests/integration/test_chunks.py` (Postgres, deterministic fake embedder and reranker, so no model download): chunk sync is idempotent and re-embeds only edited chunks. All four retrievers run as the app role; the reranker sees the top 20. The lexical kind filter works. The app role cannot update or delete chunks. Faithfulness calls are reserved and settled in `llm_usage` (`case_id` NULL), and an exhausted budget stops the run before a call. Deleting a document deletes its chunks.
- `backend/tests/integration/test_investigation.py::test_cases_carry_citable_handbook_excerpts`: with the corpus ingested, every case gets 2 `kb:handbook/...` items and a valid summary cites one.
- CI: `evals.yml` (ingest recursive chunks with embeddings, then the recall gate). The stack job ingests lexical-only (`--no-embed --chunkers none`).

## M7 test inventory
- `backend/tests/unit/test_rag.py`: the corpus has 30 handbook sections, 20 glossary entries and 300 case notes (30 per scenario) and is reproducible from its seed; the golden set is pinned to the corpus digest, so any corpus change forces a re-check; the glossary defines every released reason code; no card-number-like digits or email addresses in any document (handbook H-18); malformed handbook/glossary sections are rejected; golden-set validation (wrong corpus, unknown document, both or neither label fields, duplicate IDs); recall@k (capped at k), hit@k, reciprocal rank, miss accounting, percentiles.
- `backend/tests/integration/test_retrieval.py` (Postgres): corpus sync is idempotent and tracks edits and removals (the generated `tsvector` follows the text); search as the app role: `and` needs every term, `or` ranks partial matches; stop-word-only queries return nothing; the app role cannot insert, update or delete documents.
- CI stack job: `make ingest-corpus` twice (the second must change nothing), then `make eval-retrieval`.

## M6 test inventory
- `backend/tests/integration/test_failures.py` (Postgres container): a stalled query and an exhausted pool fail fast with 503 `database-unavailable` and write nothing (F4d); a connection killed mid-request returns 503 and the retry with the same key succeeds once; idle pooled connections killed are replaced without an error (F12).
- `backend/tests/integration/test_retention.py`: the janitor deletes only published outbox rows and processed inbox rows older than the retention (unpublished and recent rows stay); the app role's new DELETE grant does not extend to financial or audit tables.
- `backend/tests/integration/test_kafka_pipeline.py` (Linux): a dependency outage pauses the consumer (offsets uncommitted) and nothing is dead-lettered (F8c).
- `backend/tests/unit/test_redis_breaker.py`: opens on failure, fails fast while open, exactly one half-open probe, the whole-call deadline.
- `backend/tests/unit/test_db_errors.py`: timeouts, dropped connections and `TooManyConnections` (including wrapped by SQLAlchemy) are classified as unavailable; constraint errors are not.
- Drills on the compose stack (not pytest): `scripts/chaos.py`, `scripts/scale_test.py`, `load/mixed.js`; results in BENCHMARK.md.

## M5 test inventory
- `backend/tests/unit/test_m5_security.py`: case state machine (allowed and rejected transitions); webhook signature (tamper, wrong secret, replay window), derived secrets, fixed retry schedule; cursor round trip and garbage; SSRF guard (http, credentials, loopback, private, metadata IP, IPv6 loopback, unspecified); JWT (valid, expired, wrong aud/iss, forged, no/unknown role, analyst without tenant, role in user_metadata ignored, alg=none); 413 body limit; analyst endpoints need a token.
- `backend/tests/integration/test_analyst_api.py`: merchant key rejected, analyst on admin = 403, other tenant's case invisible and 404 (and unchanged), expired token; cursor pages without repeats, priority order and filters, bad cursor 400; full action sequence with 409s, override row appended, audit row per action, override event in the outbox.
- `backend/tests/integration/test_webhooks_admin.py`: unsafe URLs refused; signed delivery verified with the secret returned once; failing receiver → attempts 1–5 at 10 s / 1 min / 5 min / 30 min then dead; admin creates a client whose key works, revokes it (401), lists models, unknown model 404, audited.

## M4 test inventory
- `backend/tests/unit/test_investigation.py`: evidence IDs stable and unique; valid output accepted; fabricated IDs, empty or uncited factors, unknown actions, extra fields, over-long text and non-JSON rejected; JSON schema meets OpenAI strict-mode rules; prompt is compact and the cost estimate conservative; mock modes.
- `backend/tests/integration/test_investigation.py` (real Postgres, mock LLM): cases only for review/decline and only once; valid summary cites real evidence and leaves the transaction and decision byte-identical; fabricated evidence rejected twice → `needs_review`; timeout → `needs_review`, payment untouched; total budget and daily cap block calls before they are made; billed errors recorded at real cost; abandoned leases reclaimed.
- Real-LLM demo (not part of pytest): `backend/scripts/demo_investigation.py --real`, cost in docs/LLM_COSTS.md.

## M3 test inventory
- `backend/tests/unit/test_events.py`: envelope round trip through a Kafka message; malformed headers, unknown schema, invalid or extra fields are poison; canonical JSON; poison → DLQ; retries up to 5 then DLQ; property: backoff is bounded full jitter.
- `backend/tests/integration/test_outbox.py` (Postgres, in-memory broker, **runs on Windows**): the event commits with the payment and replays add none; 4 parallel publishers send each event exactly once (SKIP LOCKED); a publisher killed after send re-sends 10 of 50 events and the inbox turns 60 deliveries into 50 effects; failed deliveries stay unpublished with the error; handler failure rolls back the inbox row; batch processing dedupes within and across batches and rolls back on failure.
- `backend/tests/integration/test_kafka_pipeline.py` (real Redpanda + Postgres + Redis, **Linux only**): the M3 acceptance test (payments under concurrent load, publisher killed mid-batch, restarted: topic has > N messages, inbox exactly N, Redis has every payment, consumer lag metric present and back to 0); poison and exhausted retries reach the DLQ, and `replay-dlq` recovers the event.
- Chaos and throughput drills on the real compose stack: BENCHMARK.md (M3).

## M2 test inventory
- `backend/tests/unit/test_risk_features.py`: half-open velocity windows, cold start, z-score rules (5 same-currency payments, cap), merchant/category/failure features; properties: counts consistent, features finite and rounded.
- `backend/tests/unit/test_risk_engine.py`: released backend/rules/policy files are byte-pinned; rules drive decisions (velocity → review, repeated failures / high amount → decline, history guards); policy thresholds and clamping; invalid rule sets rejected; file name must match version; model sha256 changes with any coefficient; stable sigmoid; property: a snapshot round-tripped through JSON reproduces the outcome.
- `backend/tests/unit/test_synthetic.py`: same seed, same data; labels and patterns consistent; features use strictly earlier history.
- `backend/tests/unit/test_auth_cache.py`: hits cached for the TTL, misses never cached, LRU bound, TTL 0 disables.
- `backend/tests/integration/test_risk_api.py` (Postgres + Redis containers): a burst reaches review with `VELOCITY_5M` and evidence refs; decisions endpoint; Redis window marked ready; Redis down gives identical snapshots; a lost window is rebuilt; tenant-scoped history; every stored decision replays exactly; rate limit 429 and fail-open; no active model → 503 without writes, then ready after registration without a restart.
- `backend/tests/integration/test_db_readiness.py`: also requires an active model for readiness.
- `backend/tests/integration/test_transactions_api.py`: the app role also cannot update or delete decisions, or write `model_registry`.
- Load (not part of pytest): `load/transactions.js` via `make load`, results in BENCHMARK.md.

## Windows notes
- Windows Application Control on the primary PC blocked compiled wheels **inconsistently over time** (since 2026-12-09 numpy, scikit-learn, LightGBM and confluent-kafka all load; ADR-021 update): on 2026-11-16 confluent-kafka and numpy were blocked in the morning and loaded in the afternoon, while scikit-learn stayed blocked. Tests that need them skip when they cannot load, and `./scripts/dev.ps1 test-linux` always runs the complete suite (ADR-033). Last full runs recorded in this note (2026-11-16): Linux 130 passed; Windows 129 passed, 1 skipped (scikit-learn).
- Hypothesis is pinned `<6.156`: newer releases ship a compiled extension that this PC's Application Control blocks (ADR-019).
- Testcontainers works with Docker Desktop as-is. If the Ryuk reaper fails on a machine, set `TESTCONTAINERS_RYUK_DISABLED=true` for that run only and clean up containers manually.
