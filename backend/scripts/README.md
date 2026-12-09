# backend/scripts/

Admin tools, run from `backend/` (or via `./scripts/dev.ps1` / `make` targets at the repo root). The Windows task runner itself is `scripts/dev.ps1` at the repo root.

- `create_api_client.py`: create an API client and print its key once (owner connection, M1).
- `train_model.py`: train the LR model on synthetic data and write `models/lr-v1.json` (M2; needs numpy). `--model-version v2 --rules-version 1.1` writes `models/lr-v2.json` with the with/without-device comparison (M11).
- `evaluate_models.py`: M12 challengers, calibration, cohorts and threshold search under ADR-048; writes `evals/results/m12-model-eval.json` and `docs/m12/reliability.svg` (needs numpy, scikit-learn, LightGBM).
- `train_challenger.py`: train the LightGBM challenger and export it as `models/lgbm-v3.json`, a pure-Python tree artifact for shadow scoring (M12).
- `activate_model.py`: activate a version or `--rollback` to the previous one, audited as `operator:<name>`; API processes switch within 5 s (M12).
- `drive_shadow_traffic.py`: labelled synthetic traffic (unseen seed 12) through the real API, for the shadow comparison; labels go to a local file, the API key is never printed (M12).
- `simulate_outcomes.py`: simulated chargebacks, confirmed frauds and refunds with realistic delays; `history` backfills a new client (120 days) with the outcomes arrived by now, `--truth` writes ground truth to a local file; `live` posts outcomes for live payments through `POST /v1/outcomes` on a scaled clock (M13).
- `model_metrics.py`: weekly precision/recall at the flag and decline thresholds and PR-AUC of the active and shadow model, from labels known at a cut-off; appends to `model_metric_snapshots`; `--truth` compares with ground truth (M13).
- `compare_shadow.py`: active vs shadow model on the labelled live decisions: PR-AUC, ROC-AUC, Brier, what-if decisions, agreement by pattern, shadow lag p50/p93/p97/p99 (M12).
- `register_model.py`: register a model artifact in `model_registry`, optionally activating it (M2).
- `seed_history.py`: new client + 30 days of synthetic history, for demos and load tests (M2).
- `verify_decisions.py`: replay every stored decision and fail on any mismatch (M2).
- Planned: `replay_dlq.py` (M3), `mint_dev_jwt.py` (M5).
