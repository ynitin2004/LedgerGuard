# Model Card: LedgerGuard risk models `v1` and `v2`

> **`v2` (M11, ADR-047) is the active model**; `v1` stays registered so earlier decisions replay with their own versions. The `v2` section comes first; everything from **Intended use** on describes `v1` and still applies to `v2` unless the `v2` section says otherwise.

## Real data: the IEEE-CIS fraud dataset (M16, ADR-054 §2)
> **Status: measured 2026-12-14, two runs, offline only.** Every number is in `backend/evals/results/m16-real-data.json` and `m16-real-data-run2.json`, written by `scripts/evaluate_real_data.py`. The protocol (mapping, split, models, hyperparameters) was fixed in ADR-054 before the first run; nothing was tuned afterwards. The second run changes the customer key only and is labelled as chosen after the first result. The dataset is not in the repository: its rules allow non-commercial use and forbid redistribution. Nothing trained on it is registered or served.

**These are the only numbers in this card measured on real payments, and they are the ones to quote.** Every other section is synthetic data.

**Data.** `train_transaction.csv` and `train_identity.csv` of the Kaggle competition `ieee-fraud-detection`: 590,540 real card-not-present payments over 182 days, **3.50% fraud** (20,663). Split by time: the first 80% of the span trains (485,903 rows), the rest tests (104,637 rows, 3,562 fraud, 3.40%). A model that knows nothing scores a PR-AUC of about 0.034 on this test set.

| Run | Model | PR-AUC (95% bootstrap) | ROC-AUC | Recall at 2% of legitimate flagged |
|---|---|---|---|---|
| A. The platform's 13 features | Logistic regression | 0.0847 (0.0805–0.0891) | 0.7239 | 3.2% |
| A. The platform's 13 features | LightGBM | **0.0995 (0.0943–0.1047)** | 0.7605 | 6.6% |
| B. Reference: the dataset's 431 columns | LightGBM | **0.5507 (0.5339–0.5677)** | 0.9088 | 54.2% |
| C. Synthetic-trained, unchanged | `lr-v2` | 0.0767 (0.0731–0.0807) | 0.6942 | see note |
| C. Synthetic-trained, unchanged | `lgbm-v3` | 0.0660 (0.0629–0.0696) | 0.6898 | 4.7% |

**Reading these numbers.**
- **The platform's features carry little of the signal in real data.** On them the better model reaches a PR-AUC of 0.10, about three times chance, where the same data's own columns give 0.55. The same features score 0.97 on the project's synthetic fraud.
- **LightGBM's gain over logistic regression is +0.0148 (0.0121–0.0174).** It is real but far below ADR-005's 0.05 margin. On synthetic data the gain was +0.13.
- **The synthetic-trained models do not transfer.** Unchanged, both are about twice chance and behind models trained on the real rows. `lr-v2` gives so many payments a score of 1.0 that no threshold flags only 2% of legitimate payments, so its recall at that capacity is not defined (the file records 0).
- **Two causes that the first run cannot separate (the second run, below, rules out the customer key):**
  - *The stand-ins are coarse.* The dataset has no customer, merchant or device identifier. "Customer" is a card at a billing region (43,018 of them; the average test payment has 122 earlier payments by the same "customer" in 30 days, so it is mostly a group of cards, not a person). "Merchant" is `ProductCD`, 5 values. "Device" is a browser and operating-system fingerprint (9,775 values) on the 24% of payments with identity data. Two of the 13 features are always 0, because the dataset has no failed payments.
  - *The features are narrow.* They describe amount, velocity and novelty for one customer. Most of the reference model's signal comes from columns the platform has no equivalent of.
**Second run: a finer customer key (2026-12-14, `m16-real-data-run2.json`).** This run was chosen after seeing the first result, to separate the two causes above; its protocol was added to ADR-054 before it ran. One thing changed: the customer stand-in gained the day the card was first seen (`floor(TransactionDT / 86,400) − D1`), the customer key commonly used for this dataset. That gives 222,493 "customers" against 43,018, and the average test payment has 12 earlier payments by its customer in 30 days against 122.

| Run | Model | First run | Second run (finer customer key) |
|---|---|---|---|
| A | Logistic regression | 0.0847 (0.0805–0.0891) | 0.0816 (0.0778–0.0855) |
| A | LightGBM | 0.0995 (0.0943–0.1047) | **0.0951 (0.0904–0.1001)** |
| B | LightGBM, dataset's columns | 0.5507 | 0.5507 (does not use the key; reproduced exactly) |
| C | `lr-v2`, unchanged | 0.0767 (0.0731–0.0807) | 0.0642 (0.0606–0.0677) |
| C | `lgbm-v3`, unchanged | 0.0660 (0.0629–0.0696) | 0.0636 (0.0603–0.0671) |

**A better customer key did not help.** PR-AUC on the platform's features stayed at about 0.10 (0.0951 against 0.0995, intervals overlapping), and LightGBM's gain over logistic regression stayed small (+0.0135, interval 0.0110–0.0162). So the coarse customer stand-in is not what holds the first result down. What remains is the features themselves, and the merchant and device stand-ins, which this run did not change and the dataset cannot improve.

- One dataset, one split, two runs. It is real data from one processor, 2017–2018, with its own anonymised columns: a result on it says little about any other payment population.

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

### Promotion gate for `lgbm-v3`: thresholds (M16, ADR-054 §1)
> **Status: measured 2026-12-14; gate 1 failed as written, so `lgbm-v3` stays the shadow model.** Numbers in `backend/evals/results/m16-thresholds-v3.json`, written by `scripts/search_thresholds.py`. The rule was fixed in ADR-054 before this run.

The ADR-048 search was run for `lgbm-v3` with rules 1.1. Its decline limit is the legitimate decline rate of the serving system (`lr-v2`, thresholds 1.1) on the same rows. **No threshold pair on the grid met both constraints on the search set**, so the candidate was judged with thresholds 1.1 only.

| Rules 1.1, thresholds 1.1 | Search set (seeds 10–11): `lr-v2` | `lgbm-v3` | Judging window (seed 7): `lr-v2` | `lgbm-v3` |
|---|---|---|---|---|
| Fraud flagged (review or decline) | 827 of 1,006 | 917 | 372 of 478 | 417 |
| Fraud declined | 608 | 857 | 278 | 387 |
| Fraud amount flagged | 90.96% | 92.59% | 83.19% | 88.03% |
| Legitimate flagged (cap 2%) | 1.960% | 1.890% | 1.803% | 1.758% |
| Legitimate declined (limit: the `lr-v2` column) | 0.169% | **0.190%** | 0.114% | **0.128%** |

- **What failed:** the legitimate decline rate. `lgbm-v3` declines 109 legitimate payments on the search set against 97, and 37 against 33 on the judging window. It gives a few legitimate payments a score near 1, so no decline threshold up to the grid's 0.975 brings it under the limit.
- **What it would have gained:** on the judging window, 109 more frauds declined without an analyst and 45 more flagged, with fewer legitimate payments flagged.
- **Outcome under the rule:** not promoted. The rule allows no increase in legitimate declines, whatever the fraud gain; changing it is a new decision, recorded as a second protocol if it is made.

#### Gate 1, second protocol: precision at decline (passed)
> **Status: measured 2026-12-14.** The rule was chosen after the result above (user decision), written into ADR-054 before this run, and both results are kept. Numbers in `backend/evals/results/m16-thresholds-v3-precision.json`, written by `scripts/search_thresholds.py --rule precision`.

One thing changed: a candidate's declines must be at least as precise (frauds declined ÷ all declined) as the serving system's on the same rows, in place of "no higher legitimate decline rate". The search chose **review 0.05, decline 0.375** (released as thresholds 1.2, paired with `v3` in `policy/by-model.yaml`).

| Judging window (seed 7), rules 1.1 | `lr-v2`, thresholds 1.1 | `lgbm-v3`, thresholds 1.1 | `lgbm-v3`, thresholds 1.2 |
|---|---|---|---|
| Fraud flagged (of 478) | 372 | 417 | **424** |
| Fraud declined | 278 | 387 | **404** |
| Fraud amount flagged | 83.19% | 88.03% | **89.36%** |
| Legitimate flagged (cap 2%) | 1.803% | 1.758% | 1.792% |
| Legitimate declined | 33 | 37 | **47** |
| Precision at decline (limit: `lr-v2`) | 0.894 | 0.913 | **0.896** |

- **What it buys:** 52 more frauds flagged and 126 more declined without an analyst, 6.2 points more fraud amount caught.
- **What it costs:** 14 more legitimate payments declined on the judging window (47 against 33, of 28,843). The search spent most of the precision headroom: 0.896 against the limit 0.894. A stricter reading of the cost, the first protocol's, fails.
- **Gate 2 then failed** (hot-path latency, BENCHMARK.md): with `v3` deciding, p99 missed 100 ms in all three runs (median 437.9 ms against 85.4 ms for `v2`). **`lgbm-v3` stays the shadow model.**
- **Caveats:** the review threshold is the lowest value on the grid (0.05), so the search hit its edge; all of this is on synthetic data, where the real-data evaluation above shows these features carry little signal.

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
- **Shadow only.** `lgbm-v3` stays a shadow model: serving decisions with a tree needs its own ADR (ADR-048). That ADR is ADR-054 (M16): a tree may decide since then, but `lgbm-v3` failed its latency gate and stays the shadow.

**Reproduce:** run the stack with `workers-up` and the API, then `uv run --directory backend python scripts/drive_shadow_traffic.py --labels evals/results/m12-shadow-labels.jsonl`, then `uv run --directory backend python scripts/compare_shadow.py --labels evals/results/m12-shadow-labels.jsonl --out evals/results/m12-shadow-live.json`. The data is deterministic for a seed. Transaction IDs and lags differ on every run.

## Metrics over time on platform labels (M13, ADR-051)
**Setup.** `scripts/simulate_outcomes.py history` created a new client with 120 days of device-enabled synthetic payments ending now (seed 13, which no model was trained or evaluated on): **367,533 payments, 939 fraud**. Outcomes whose time had come were inserted as labels: 1,527 chargebacks, 113 fraud confirmations and 6,812 refunds; **995 of the fraud labels are friendly-fraud chargebacks on legitimate payments** (the simulation's 0.3 % rate). 816 outcomes were still in the future and were not inserted. `scripts/model_metrics.py --truth` then cut the data at the run time with the 21-day maturity: **302,165 rows, 1,403 labelled fraud, 300,762 unlabelled and assumed legitimate**, 65,368 payments too young. Each row was decided again with rules 1.1, thresholds 1.1 and each model. Raw output: [`m13-model-metrics.txt`](../backend/evals/results/m13-model-metrics.txt) and `.json`, [`m13-simulate-outcomes.txt`](../backend/evals/results/m13-simulate-outcomes.txt). The ground-truth file stays local (its transaction IDs exist only in that database).

**All weeks together, on the labels the platform has and against the ground truth** (flag = review or decline):
| Model | Measured on | Frauds | Flagged | Precision at flag | Recall at flag | Precision at decline | Recall at decline | PR-AUC |
|---|---|---|---|---|---|---|---|---|
| v2 (active) | labels | 1,403 | 5,835 | 7.4% | 30.6% | 79.5% | 21.0% | 0.253 |
| v2 (active) | ground truth | 540 | 5,835 | 7.6% | 82.6% | 84.6% | 58.1% | 0.733 |
| v3 (shadow) | labels | 1,403 | 5,535 | 8.7% | 34.1% | 77.8% | 31.4% | 0.323 |
| v3 (shadow) | ground truth | 540 | 5,535 | 9.0% | 92.2% | 83.4% | 87.6% | 0.940 |

**Reading these numbers.**
- **Friendly fraud dominates the labels.** The generator's fraud starts in the week of 2026-09-14; the five weeks before have 41–73 fraud labels each and no true fraud. Those labels fall on payments the models rightly approve, so they count as misses: label-based recall is less than half the true recall, while precision barely moves (a wrong label rarely lands on a flagged payment). PR-AUC on labels understates the same way.
- **The ranking of the two models survives the noise:** v3 is ahead of v2 on every all-weeks metric except precision at decline, on labels and on the truth, as in the M12 shadow comparison.
- **"Degraded" (fixed in ADR-051 before this run) did not fire on labels.** Against the truth it fires once, for v2 in the week of 2026-10-12 (recall at flag 75.0 % against a 4-week mean of 87.2 %, 68 frauds). With 56–164 fraud labels a full week, of which a large share are wrong, the rule can miss a real drop (as here) and could as well report a false one. It stays as fixed; a reader of it needs this caveat, and a version that discounts friendly fraud would be a new decision.
- The last week (2026-11-16) is partial: rows stop at the cut-off minus 21 days.
- Simulated data with simulated label noise: no claim about real chargeback mixes.

### Monitoring under label noise (M16, ADR-054 §3)
> **Status: implemented and measured 2026-12-14** (`risk/monitoring.py`, `scripts/model_metrics.py`, `scripts/retrain_on_labels.py`). The rules were fixed in ADR-054 before the run. Same client, cut-off and labels as the table above, so its numbers are reproduced exactly. Raw output: [`m16-model-metrics.txt`](../backend/evals/results/m16-model-metrics.txt) and `.json`, [`m16-retrain-on-labels.json`](../backend/evals/results/m16-retrain-on-labels.json). The new figures are printed and written to the JSON file; they are **not stored in `model_metric_snapshots` or shown in the console yet**.

**Recall on trusted positives.** A trusted positive is a payment whose fraud the customer confirmed (`confirmed_fraud`), a label friendly fraud never produces. Recall at the flag threshold, all weeks, with 95% Wilson intervals:

| Model | On all fraud labels (1,403) | On trusted positives (68) | Ground truth (540) |
|---|---|---|---|
| v2 (active) | 30.6% (28.3–33.1) | **88.2% (78.5–93.9)** | 82.6% (79.2–85.6) |
| v3 (shadow) | 34.1% (31.7–36.7) | **95.6% (87.8–98.5)** | 92.2% (89.7–94.2) |

The trusted estimate's interval contains the true recall for both models; the all-labels figure is wrong by more than 50 points. The cost is volume: 68 cases in the whole history, so the interval is 15 points wide. It also assumes that a customer's report does not depend on the model's score.

**Degraded v2** (the latest 4 weeks against the 8 before; fires when the two intervals do not overlap) **fired in no window, for either model, on labels or against the truth.**
- On platform labels each 4-week window holds 21–31 trusted positives. The report states the smallest drop that volume could show: **30.5 to 38.5 points** for v2. The rule cannot see the drop the truth shows.
- Against the truth (every fraud trusted, 164–269 per window) the smallest visible drop is 10 to 11.5 points. v2's weak weeks of 2026-10-12 and 2026-10-19 (75.0% and 74.7%) give 77.7% (72.2–82.4) against 86.9% (81.7–90.7) for the window to 2026-11-02: the intervals overlap by 0.7 points, so it does not fire even with perfect labels.
- Precision at decline rose in every window (the reference weeks include five weeks without fraud, when every decline is a false positive), so that signal did not fire either.
- **What this means:** at about 8 confirmed frauds a week, no label-based rule can detect a 10-point recall drop within a month. The ADR-051 rule and this one both stay; neither is a working alarm at this volume.

**Score drift without labels.** PSI of the model score per week against the first 4 weeks, over the 14 later weeks, including the three too young for labels: at most 0.086 for v2 and 0.015 for v3, against an alarm level of 0.2. No alarm. The simulated history contains no drift, so this shows only that the check raises no false alarm here; the unit test is the only case where it fires.

**Retraining on platform labels.** Training set as it could have been built on 2026-11-09 (payments up to 2026-10-19): 210,906 rows with **878 fraud labels, 617 of them wrong** (friendly fraud), and 29 of the 290 true frauds unlabelled. Tested on the 92,674 later payments (470 true frauds) against the truth.

| Recipe (ADR-048, untuned) | Trained on platform labels | Trained on true labels | Difference (95% bootstrap) |
|---|---|---|---|
| Logistic regression, PR-AUC | 0.7756 | 0.8023 | −0.0267 (−0.0482 to −0.0029) |
| LightGBM, PR-AUC | 0.8107 | 0.7729 | +0.0378 (−0.0008 to +0.0750) |
| Logistic regression, recall at 2% of legitimate flagged | 81.5% | 88.1% | |
| LightGBM, recall at 2% of legitimate flagged | 86.6% | 91.7% | |

For reference on the same test rows: registered `lr-v2` 0.7803, registered `lgbm-v3` **0.9478** (recall at 2%: 87.5% and 98.7%).
- **Label noise cost little.** With 70% of the fraud labels wrong, logistic regression lost 2.7 points of PR-AUC; LightGBM's difference is not distinguishable from zero. The wrong labels fall on ordinary payments with no pattern to learn.
- **The amount of fraud mattered more.** Both retrained LightGBM models are far behind `lgbm-v3`, which was trained on other synthetic data with about twice the frauds at six times the fraud rate. This is one cut on one simulated history, and the recipes were not tuned for it.
- Nothing was registered: a model trained this way is a candidate under ADR-005.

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
Real payments, real customers, or any claim about real-world fraud performance. **All training data is synthetic**, and so is all evaluation data except the one offline run on the IEEE-CIS dataset at the top of this card.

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
- No served model has been trained on platform labels. M13 brought delayed, noisy labels into the platform; M16 trained two recipes on them once as an experiment (above) and registered nothing. A challenger model is adopted only under ADR-005 and runs in shadow first (ADR-048).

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
