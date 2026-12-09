# Model Card: LedgerGuard risk models `v1` and `v2`

> **`v2` (M11, ADR-047) is the active model**; `v1` stays registered so earlier decisions replay with their own versions. The `v2` section comes first; everything from **Intended use** on describes `v1` and still applies to `v2` unless the `v2` section says otherwise.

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
- **Calibration is not measured yet** (no Brier score). Probabilities come from an unweighted LR on 0.35% positives, so they are small; the policy compensates with rule weights.
- Amount features are per currency but thresholds assume 2-decimal currencies (no FX; out of MVP scope).
- **The split is by time only.** The same customers appear in training and test, so the test measures new payments from known customers, not new customers. A customer-disjoint split is planned (M12).
- **Labels are perfect and immediate.** Every incident payment is labelled by the generator at once. Real labels arrive weeks later through chargebacks and are incomplete; that is not modelled until M13.
- **The features were designed alongside the fraud patterns** they detect, which also makes these metrics optimistic.
- No PR curve, cohort breakdown or threshold search yet; thresholds were set by hand (M12).
- Retraining and the chargeback feedback loop were out of MVP scope; they are planned as M12 and M13 ([ROADMAP.md](ROADMAP.md)). A challenger model is adopted only under ADR-005 and runs in shadow first (ADR-048).

## Reproduce
```bash
make train                    # Linux/macOS/CI (needs numpy)
./scripts/dev.ps1 train       # Windows: runs in a Linux container (numpy is blocked on the dev PC, ADR-021)
make train-v2                 # lr-v2 and its with/without comparison (Windows: ./scripts/dev.ps1 train-v2)
make register-model           # register lr-v1 (replay) and lr-v2, and activate lr-v2 (M11)
uv run --directory backend python scripts/compare_device_policy.py   # the v1/v2 policy table above
```
Training is deterministic: the same seed and locked dependency versions give the same coefficients and metrics. Only `training.trained_at` changes. A changed artifact must ship as a new version (`v2`): versions are immutable in the registry.

## Versioning
`policy_version = rules@x.y+model@vN+thresholds@z` is stored on every decision. Replaying a stored feature snapshot with the same versions reproduces the decision. `backend/scripts/verify_decisions.py` replayed all 143,464 decisions made during the M2 benchmark with **0 mismatches**. In M9.1 it replayed **1,037,781 decisions on the current database with 0 mismatches**; the 17 analyst overrides among them are checked against the decisions they override instead of being replayed (ADR-049, BENCHMARK.md). In M11 (2026-12-09) it replayed **1,109,912 decisions with 0 mismatches**, among them 180 made by the running API with `rules@1.1+model@v2+thresholds@1.0` (30 on 5 device rings, 100 on customers' own devices, 50 without a device) next to 1,109,715 made with `v1`: each decision replays with its own versions.
