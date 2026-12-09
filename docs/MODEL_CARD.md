# Model Card: LedgerGuard risk models `v1` and `v2`

> **`v2` (M11, ADR-047) is the active model**; `v1` stays registered so earlier decisions replay with their own versions. The `v2` section comes first; everything from **Intended use** on describes `v1` and still applies to `v2` unless the `v2` section says otherwise.

## M12 evaluation (ADR-048 protocol, fixed before any challenger ran)
> **Status: implemented (M12).** Every number here is in `backend/evals/results/m12-model-eval.json`, written by `scripts/evaluate_models.py` (`make evaluate-models`; on Windows `./scripts/dev.ps1 evaluate-models`). Two runs gave byte-identical output. scikit-learn 1.9.1, LightGBM 4.7.0, numpy 2.5.5; seeds 7–11 of the device-enabled synthetic data.

**Challengers.** Mean over 5 seeds; *customer-disjoint* = the test customers (and whole device rings) never appear in training.

| Model (features) | PR-AUC disjoint | PR-AUC temporal | ROC-AUC disjoint | Brier disjoint |
|---|---|---|---|---|
| Logistic regression, `v1` features | 0.6959 | 0.6623 | 0.9508 | 0.010856 |
| Logistic regression, `v2` features (incumbent recipe) | 0.8413 | 0.8327 | 0.9807 | 0.006008 |
| HistGradientBoosting, `v2` | 0.9680 | 0.9584 | 0.9991 | 0.002799 |
| LightGBM, `v2` | **0.9729** | 0.9687 | 0.9993 | 0.002790 |

- **Gain over the incumbent, customer-disjoint** (1,000 bootstrap resamples of the 5-seed mean):
  - HistGradientBoosting: +0.1267 (95% CI 0.1028–0.1513).
  - LightGBM: **+0.1317 (95% CI 0.1092–0.1559)**.
- **Both pass ADR-005's margin with an interval above 0.** Under ADR-048, adoption means **shadow scoring** of the stronger one, LightGBM. It does not mean serving: real decisions with a tree need their own ADR.
- The customer-disjoint numbers are a little *higher* than the temporal ones. Removing known customers did not make the task harder. On this data the patterns, not the customers, carry the signal.

**Cohorts** (customer-disjoint, 5 seeds pooled; PR-AUC, logistic regression → LightGBM):
- **Account takeover:** 0.1048 → 0.8374 (40 frauds). This is the incumbent's weakest pattern by far. Fail-then-success: 0.5754 → 0.7430 (28). Card testing: 0.7098 → 0.9547 (174). Device rings: 0.8823 → 0.9694 (276).
- **Payments without a device:** 0.5718 → 0.8970 (55 frauds); with a device: 0.8708 → 0.9816 (463).
- **New customers:** 0.9587 → 0.9609 (337 rows, 138 frauds, mostly ring members). Returning customers: 0.8052 → 0.9781.
- **By amount** (minor units, mixed currencies): < 2,000: 0.8466 → 0.9862; 2,000–10,000: 0.7975 → 0.9454; 10,000–50,000: 0.9462 → 0.9845; ≥ 50,000: 0.9268 → 0.9833.

**Calibration.**
- **Reliability:** 10 quantile bins, plotted on log axes in [docs/m12/reliability.svg](m12/reliability.svg). Bins with no observed fraud, or a mean prediction below 1e-5, cannot sit on a log axis and are left out (the legend counts them): that is 9 of 10 bins for LightGBM and 8 for HistGradientBoosting, whose scores for most rows are near 0 with no fraud observed, so the plot mostly describes logistic regression. Logistic regression is **under-confident at the top**: the highest bin predicts 0.131 on average and observes 0.170, and the two bins below it observe about 2–3× their prediction.
- **Isotonic calibration test:** fitted on seeds 8–9, it lowers the Brier score on seed 7 from 0.005749 to 0.004850. It **lost** the threshold test, though: after its own threshold search it flagged 82.9% of the fraud amount, against 83.2% for raw scores. So calibrated scores are not used (ADR-048: only if they beat the raw scores on the judging window).

**Threshold search → thresholds 1.1.** Active engine (rules 1.1 + `lr-v2`), searched on seeds 10–11, judged on seed 7's last 9 days. Constraints: at most 2% of legitimate payments flagged, and legitimate declines no higher than under 1.0 (0.169% on the search set).

| On seed 7 (478 frauds) | Thresholds 1.0 (review 0.30, decline 0.80) | **Thresholds 1.1 (review 0.125, decline 0.80)** |
|---|---|---|
| Fraud flagged (review or decline) | 351 | **372** |
| Fraud amount flagged | 81.72% | **83.19%** |
| Fraud declined | 278 | 278 |
| Legitimate flagged | 1.734% | 1.803% |
| Legitimate declined | 0.114% | 0.114% |

**Caveats.**
- The judging window (seed 7, last 9 days) was already used in M11 to report `lr-v2` and compare rules 1.0 and 1.1; here it decides raw vs calibrated and 1.0 vs 1.1. It is out of sample for the model, not an untouched holdout.
- The bootstrap resamples rows, not customers or rings. Ring rows are correlated, so the intervals are probably somewhat narrow.
- 1.1 flags 1.960% of legitimate payments on the search set, close to the 2% cap.
- 1.1 was tuned for `lr-v2`. It is the default for whatever model is active, so a deployment still running `v1` (some integration tests do) uses a pairing the search never evaluated.

`policy/v1.1.yaml` is now the default (`thresholds@1.1`). The decline threshold did not move. A decline is also a flag, so the decline threshold never changes what is flagged: every value from 0.80 to 0.975 tied on the objective. The search breaks that tie explicitly (ADR-048, `_search`): first more fraud amount declined automatically, then fewer legitimate declines. 0.80 is the lowest decline threshold within the legitimate-decline limit, so it declines the most fraud without an analyst. The script applies the ship rule itself on unrounded values (`thresholds.decision` in the JSON: raw scores, ship = true): on seed 7 both the calibrated variant and 1.1 must meet the 2% cap and 1.0's legitimate decline rate on those same rows (0.114%; 1.1 is exactly at it), and a unit test checks that `policy/v1.1.yaml` holds exactly those thresholds.

### Shadow vs active on live decisions (M12)
> **Status: implemented (M12), one local run.** Numbers in `backend/evals/results/m12-shadow-live.json`, written by `scripts/compare_shadow.py` after `scripts/drive_shadow_traffic.py` sent the traffic. Local stack: host API, Postgres, Redis, Redpanda, outbox-publisher, feature-updater and shadow-scorer containers. Active `v2` (`lr-v2`), shadow `v3` (`lgbm-v3`), `rules@1.1+thresholds@1.1`.

**Traffic.** Synthetic seed 12, which no model was trained or evaluated on (training and the evaluation above used 7–11): 10,000 customers, 150 device rings. Everything before the last 24 hours went in as a new client's history (457,420 rows). The last 24 hours, **17,597 payments (352 fraud)**, were posted one at a time to `POST /v1/transactions`. Every one got a real decision and a shadow score. Ground truth stays in a local labels file, outside the platform, until M13 adds label ingestion. That file is not committed: its transaction IDs exist only in that database.

**Scores** (same 17,597 decisions):

| | Active `lr-v2` | Shadow `lgbm-v3` |
|---|---|---|
| PR-AUC | 0.6388 | **0.8963** |
| ROC-AUC | 0.9494 | **0.9916** |
| Brier | 0.011387 | **0.005086** |

Mean score by pattern (active → shadow): device ring 0.646 → 0.828 (225 frauds), card testing 0.258 → 0.640 (101), account takeover 0.321 → 0.633 (21), fail-then-success 0.003 → 0.055 (5), legitimate 0.0086 → 0.0015. Spearman rank correlation over all rows: 0.5086.

**What-if decisions.** The same rules and thresholds, with the shadow score in place of the active one:

| | Actual (active) | What-if (shadow) |
|---|---|---|
| Fraud flagged (review or decline) | 270 of 352 | 294 |
| Fraud declined | 172 | 259 |
| Fraud amount flagged | 83.07% | 89.72% |
| Legitimate flagged | 8.901% | 8.681% |
| Legitimate declined | 0.470% | 0.093% |

255 decisions would have been different. **Shadow lag** (decision to shadow score): p50 1,776 ms, p93 4,209 ms, p97 4,589 ms, p99 4,886 ms.

**Caveats.**
- **Time is compressed.** A day of payments was sent in about 7 minutes, so the velocity windows saw far more payments than they would in real time. That is why 8.9% of legitimate payments were flagged here, against 1.8% offline. Of the 1,535 legitimate payments flagged, `VELOCITY_5M` fired on 1,226, `VELOCITY_1H` on 123, `AMOUNT_ZSCORE` on 119, `NEW_MERCHANT` on 108; 54 were flagged by the model score alone. The flag and decline *rates* are therefore not comparable with the offline table above. The comparison between the two models is fair, because both scored the same inflated features.
- **Live outcomes are unknown.** Each live payment stays `evaluated` when the next one is decided, so the failure features only see the seeded history. That probably weakens the fail-then-success pattern for both models.
- **Synthetic data, one seed, one run, no confidence intervals.** The shadow model's lead matches the offline evaluation (PR-AUC +0.26 here, +0.13 offline). The absolute values are lower than offline for both models, probably mostly because of the compression; the data is also at a different scale (10,000 customers and 150 rings here, 2,000 and 30 offline).
- **Shadow only.** `lgbm-v3` stays a shadow model: serving decisions with a tree needs its own ADR (ADR-048).

**Reproduce:** run the stack with `workers-up` and the API, then `uv run --directory backend python scripts/drive_shadow_traffic.py --labels evals/results/m12-shadow-labels.jsonl`, then `uv run --directory backend python scripts/compare_shadow.py --labels evals/results/m12-shadow-labels.jsonl --out evals/results/m12-shadow-live.json`. The data is deterministic for a seed. Transaction IDs and lags differ on every run.

## Metrics over time on platform labels (M13, ADR-051)
**Setup.** `scripts/simulate_outcomes.py history` created a new client with 120 days of device-enabled synthetic payments ending now (seed 13, which no model was trained or evaluated on): **367,533 payments, 939 fraud**. Outcomes whose time had come were inserted as labels: 1,527 chargebacks, 113 fraud confirmations and 6,812 refunds; **995 of the fraud labels are friendly-fraud chargebacks on legitimate payments** (the simulation's 0.3 % rate). 816 outcomes were still in the future and were not inserted. `scripts/model_metrics.py --truth` then cut the data at the run time with the 21-day maturity: **302,143 rows, 1,403 labelled fraud, 300,740 unlabelled and assumed legitimate**, 65,390 payments too young. Each row was decided again with rules 1.1, thresholds 1.1 and each model. Raw output: [`m13-model-metrics.txt`](../backend/evals/results/m13-model-metrics.txt) and `.json`, [`m13-simulate-outcomes.txt`](../backend/evals/results/m13-simulate-outcomes.txt). The ground-truth file stays local (its transaction IDs exist only in that database).

**All weeks together, on the labels the platform has and against the ground truth** (flag = review or decline):
| Model | Measured on | Frauds | Flagged | Precision at flag | Recall at flag | Precision at decline | Recall at decline | PR-AUC |
|---|---|---|---|---|---|---|---|---|
| v2 (active) | labels | 1,403 | 5,834 | 7.4% | 30.6% | 79.5% | 21.0% | 0.253 |
| v2 (active) | ground truth | 540 | 5,834 | 7.6% | 82.6% | 84.6% | 58.1% | 0.733 |
| v3 (shadow) | labels | 1,403 | 5,534 | 8.7% | 34.1% | 77.8% | 31.4% | 0.323 |
| v3 (shadow) | ground truth | 540 | 5,534 | 9.0% | 92.2% | 83.4% | 87.6% | 0.940 |

**Reading these numbers.**
- **Friendly fraud dominates the labels.** The generator's fraud starts in the week of 2026-09-14; the five weeks before have 41–73 fraud labels each and no true fraud. Those labels fall on payments the models rightly approve, so they count as misses: label-based recall is less than half the true recall, while precision barely moves (a wrong label rarely lands on a flagged payment). PR-AUC on labels understates the same way.
- **The ranking of the two models survives the noise:** v3 is ahead of v2 on every all-weeks metric except precision at decline, on labels and on the truth, as in the M12 shadow comparison.
- **"Degraded" (fixed in ADR-051 before this run) did not fire on labels.** Against the truth it fires once, for v2 in the week of 2026-10-12 (recall at flag 75.0 % against a 4-week mean of 87.2 %, 68 frauds). An earlier run on another client seeded the same way flagged a different week (2026-10-19) on labels. With 50–160 fraud labels a week, of which a large share are wrong, the rule can miss a real drop and report a false one. It stays as fixed; a reader of it needs this caveat, and a version that discounts friendly fraud would be a new decision.
- The last week (2026-11-16) is partial: rows stop at the cut-off minus 21 days.
- Simulated data with simulated label noise: no claim about real chargeback mixes.

## Model `v2`: `v1`'s features plus device features (M11)
> **Status: implemented (M11).** Numbers from `scripts/train_model.py --model-version v2 --rules-version 1.1` (stored in `backend/models/lr-v2.json`, `metrics`) and `scripts/compare_device_policy.py`. A CI test retrains it and fails if the coefficients, the intercept or any stored metric differ.

- **Data:** `SyntheticConfig(seed=7, devices=True)`: the `v1` data unchanged, plus a `device_id` on payments from 80% of customers (the other 20% never send one, as an old client would), households of 2–3 customers sharing a device (legitimate noise), and 30 `device_ring` incidents: one device, 5–15 never-seen customer tokens within hours, mostly risky merchants, 40% failures. 94,959 payments, 1.11% fraud. Train 65,638 rows (0.876% fraud), test 29,321 rows (1.63% fraud), same 21/9-day time split.
- **Features:** the 8 `v1` features plus `has_device`, `device_customers_30d`, `customer_devices_30d`, `device_new_for_customer`, `device_failed_24h`, from the same `compute_features` (all 0 when a payment has no device).
- **Adoption (ADR-005's 0.05 margin, applied to a feature family by ADR-047), same rows and split:** PR-AUC **0.8658** with the device features against **0.6713** without: gain **0.1945** ≥ 0.05, adopted. ROC-AUC 0.9826. Parity with scikit-learn: 6.1e-16. sha256 `c9abb4d8…ec33`.
- **By slice (PR-AUC without → with):** device rings 0.6111 → 0.8853; card testing 0.5571 → 0.7714; account takeover 0.0511 → 0.1350; fail-then-success 0.2720 → 0.4155; payments **without** a device 0.5535 → 0.5077 (21 fraud rows: within noise, but not a gain).
- **Full policy, old (`rules@1.0+model@v1`) against new (`rules@1.1+model@v2`), thresholds 1.0, test rows:**

| Slice | Fraud caught (review or decline), old → new | Fraud declined | Legitimate flagged |
|---|---|---|---|
| All (478 fraud, 28,843 legitimate) | 134 → **351** | 86 → 278 | 507 → 500 |
| With a device (457 / 22,374) | 121 → 340 | 77 → 270 | 415 → 409 |
| Without a device (21 / 6,469) | 13 → 11 | 9 → 8 | 92 → 91 |

  Rule hits (new policy): SHARED_DEVICE 194, DEVICE_FAIL_BURST 105, the `v1` rules as before.
- **Caveats, read these first.**
  - The gain is largely **by construction**: the ring generator and the device features were designed together. The account-takeover and card-testing gains come from the generator giving each fraudster a device the customer never used, which `device_new_for_customer` sees. Real fraud shares devices less tidily.
  - `has_device` has a coefficient of −1.85: on this data a payment *without* a device is scored a little riskier. On the no-device slice that changed no legitimate outcome (92 → 91 flagged) and caught 2 fewer of 21 frauds. This is a training-data artefact (the share of customers without a device is a generator parameter), to be revisited in M12.
  - **Gradient boosting** reaches PR-AUC 0.9577 on this data, 0.09 above `v2`, which passes plan §7's 0.05 bar; the artifact records this as `"gradient_boosting_adopted": true`. That field only records the margin test. The serving model is not switched in M11: the API scores JSON logistic regression in pure Python (ADR-020/021), so a switch is an architecture decision, left open for the M12 challenger (ADR-048).
  - Rule 1.1's `SHARED_DEVICE` starts at 4 customers because on the held-out legitimate payments with a device, 3.64% see 3 or more customers on it (households) and none see 4 (`compare_device_policy.py`, `legit_with_device_customers_share`).

## Model `v1` (M2)

> **Status: implemented (M2).** Every number below is copied from the output of `backend/scripts/train_model.py`, which also stores it in `backend/models/lr-v1.json` (`metrics`). A CI test retrains the model and fails if the coefficients or these metrics differ from the committed artifact (`backend/tests/unit/test_model_training.py`).

## Intended use
Score a simulated payment's fraud probability as **one input** to the decision policy, together with rules and explicit thresholds. The model never decides alone: `combined = clamp(model_score + Σ soft-rule weights, 0, 1)`, and hard rules decline regardless of the score.

## Not intended for
Real payments, real customers, or any claim about real-world fraud performance. **All training and evaluation data is synthetic.**

## Data
- **Source:** `ledgerguard.synthetic.generate(SyntheticConfig(seed=7))`: 2,000 customers, 400 merchants, 30 days ending 2026-01-31, 94,345 transactions. Customers have home categories, favourite merchants, log-normal amounts and a daily rhythm. Legitimate noise is deliberate: new merchants, occasional big purchases, a 3% failure rate, and short bursts of several purchases. About 4% of customers suffer one fraud incident of one of three kinds:
  - `card_testing`: a burst of small payments at new merchants, many of them failing;
  - `account_takeover`: a few payments of 8–30× the customer's usual amount at risky merchant categories;
  - `fail_then_success`: repeated failures at one merchant, then a larger success.
- **Labels:** every incident payment is fraud (0.47% of all payments).
- **Split:** by time. Train on the first 21 days (65,293 rows, 0.352% fraud) and test on the last 9 days (29,052 rows, 0.719% fraud). No future data leaks into training.
- **Features:** each row's features come from `compute_features` over only the customer's strictly earlier payments (`ledgerguard.risk.dataset.build_rows`). The API uses the same function, so training and serving use one definition.

## Model
- **Logistic regression** (scikit-learn 1.9.1, lbfgs, C=1.0, no class weights) on standardised features: `log_amount`, `velocity_5m`, `velocity_1h`, `history_count_30d`, `amount_zscore`, `is_new_merchant`, `category_share_30d`, `failed_24h`. The raw `amount_minor` feeds rules only.
- **Exported as JSON:** feature order, means, scales, coefficients and intercept. The API scores with a dot product and a sigmoid in pure Python (`ledgerguard.risk.model`). There is no pickle and no numpy at runtime (ADR-020, ADR-021).
- **Parity:** the largest difference between the pure-Python score and scikit-learn's `predict_proba` on the test set is **4.4e-16**.
- **Challenger:** `HistGradientBoostingClassifier` reached a test PR-AUC of **0.5344** against **0.5358** for logistic regression. It is **not adopted**, because the plan requires an improvement of at least 0.05.
- **Registry:** `model_registry` holds `v1` with its full artifact and sha256 (`6fec2bfb…052d`). At most one model is active.

## Results (held-out last 9 days, synthetic)
| Metric | Value |
|---|---|
| PR-AUC (average precision) | **0.5358** |
| ROC-AUC | 0.9238 |
| Model alone at p ≥ 0.5: precision / recall / FPR | 0.889 / 0.383 / 0.035% (90 flagged) |

### Full decision policy (`rules@1.0+model@v1+thresholds@1.0`) on the same rows
| Outcome | Count | Precision | Recall (of fraud) | FPR |
|---|---|---|---|---|
| `decline` | 120 | 0.717 | 0.412 | 0.118% |
| `review` or `decline` | 641 | 0.209 | 0.641 | 1.758% |
| `approve` | 28,411 | — | — | — |

Rule hits on the test set: AMOUNT_ZSCORE 248, NEW_MERCHANT 202, CATEGORY_SHIFT 101, REPEAT_FAIL_24H 87, VELOCITY_5M 82, VELOCITY_1H 30. HIGH_AMOUNT_ABS never fires on this data: it is a business limit at 10,000.00, not a pattern detector.

**Reading these numbers:** the policy declines about 4 in 10 fraudulent payments, and 7 in 10 of its declines are fraud. Adding the review queue catches 64% of fraud, at the cost of sending 1.8% of legitimate payments to review. Thresholds (`backend/policy/v1.0.yaml`: review 0.30, decline 0.80) and rule cut-offs were set from a profile of the generated data, not tuned on the test window.

## Limitations and risks
- Synthetic patterns are cleaner than real fraud, so expect optimistic metrics. No concept drift and no adversarial adaptation.
- **Calibration** was measured in M12 (above): the LR is under-confident at the top, and isotonic calibration improves the Brier score but not the decisions, so it is not used.
- Amount features are per currency but thresholds assume 2-decimal currencies (no FX; out of MVP scope).
- **The `v1`/`v2` artifacts were judged on a time split only.** M12 adds a customer-disjoint split (above); on this data it changes little.
- **Training labels are perfect and immediate.** Every incident payment is labelled by the generator at once. M13 simulates delayed, incomplete and partly wrong labels for monitoring (below); the models were not trained on them.
- **The features were designed alongside the fraud patterns** they detect, which also makes these metrics optimistic.
- PR curves, cohorts and the threshold search are in the M12 section; thresholds 1.0 were set by hand, 1.1 by that search.
- Retraining was out of MVP scope and is still not done: M13 brought delayed, noisy labels into the platform and measures the models on them, but no model has been trained on them ([ROADMAP.md](ROADMAP.md)). A challenger model is adopted only under ADR-005 and runs in shadow first (ADR-048).

## Reproduce
```bash
make train                    # Linux/macOS/CI (needs numpy)
./scripts/dev.ps1 train       # Windows: runs in a Linux container (numpy was blocked on the first dev PC, ADR-021)
make train-v2                 # lr-v2 and its with/without comparison (Windows: ./scripts/dev.ps1 train-v2)
make register-model           # register lr-v1 (replay) and lr-v2, and activate lr-v2 (M11)
uv run --directory backend python scripts/compare_device_policy.py   # the v1/v2 policy table above
make evaluate-models          # M12 challengers, calibration, cohorts, threshold search (Windows: ./scripts/dev.ps1 evaluate-models)
make train-challenger         # M12 LightGBM shadow challenger -> models/lgbm-v3.json (Windows: ./scripts/dev.ps1 train-challenger)
```
Training is deterministic: the same seed and locked dependency versions give the same coefficients and metrics. Only `training.trained_at` changes. A changed artifact must ship as a new version (`v2`): versions are immutable in the registry.

## Versioning
`policy_version = rules@x.y+model@vN+thresholds@z` is stored on every decision. Replaying a stored feature snapshot with the same versions reproduces the decision. `backend/scripts/verify_decisions.py` replayed all 143,464 decisions made during the M2 benchmark with **0 mismatches**. In M9.1 it replayed **1,037,781 decisions on the current database with 0 mismatches**; the 17 analyst overrides among them are checked against the decisions they override instead of being replayed (ADR-049, BENCHMARK.md). In M11 (2026-12-09) it replayed **1,109,912 decisions with 0 mismatches**, among them 180 made by the running API with `rules@1.1+model@v2+thresholds@1.0` (30 on 5 device rings, 100 on customers' own devices, 50 without a device) next to 1,109,715 made with `v1`: each decision replays with its own versions.
