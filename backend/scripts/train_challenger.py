"""Train the LightGBM challenger and export it as a pure-Python tree artifact (M12, ADR-048).

    make train-challenger             # Linux/macOS/CI (needs numpy, scikit-learn, lightgbm)
    ./scripts/dev.ps1 train-challenger  # Windows: inside the ML container (ADR-021)

Same data, split and features as lr-v2 (seed 7, device-enabled synthetic data, last 9 days
held out), with the hyperparameters ADR-048 fixed before any challenger ran. The trees
are exported from ``booster_.dump_model()`` into ``ledgerguard.risk.tree_model`` format,
so serving needs no LightGBM and never loads a pickle. Writes ``models/lgbm-v3.json``.

The artifact is for **shadow scoring only** (the registry refuses to activate it). Its
metrics put it next to lr-v2 on the same held-out rows; ``parity_max_abs_diff`` is the
largest gap between the pure-Python probability and LightGBM's ``predict_proba``.
Deterministic for a given seed and locked dependency versions.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import lightgbm
import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from ledgerguard.infrastructure.risk_assets import load_model_file
from ledgerguard.risk.dataset import build_rows
from ledgerguard.risk.tree_model import TreeEnsembleModel, tree_from_lightgbm
from ledgerguard.synthetic import SyntheticConfig, generate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_model import FEATURE_SETS, TEST_DAYS  # type: ignore[import-not-found]  # noqa: E402

FEATURES: tuple[str, ...] = FEATURE_SETS["v2"]
INCUMBENT = "lr-v2.json"
HYPERPARAMETERS: dict[str, Any] = {  # ADR-048, fixed before the evaluation ran
    "n_estimators": 300,
    "learning_rate": 0.05,
    "num_leaves": 31,
    "deterministic": True,
    "force_row_wise": True,
    "n_jobs": 1,
    "verbose": -1,
}


def _r(v: float, n: int = 4) -> float:
    return round(float(v), n)


def train(seed: int, model_version: str = "v3") -> dict[str, Any]:
    config = SyntheticConfig(seed=seed, devices=True)
    rows = build_rows(generate(config))
    cutoff = config.end - timedelta(days=TEST_DAYS)
    train_rows = [r for r in rows if r.created_at < cutoff]
    test_rows = [r for r in rows if r.created_at >= cutoff]

    def xy(subset: list[Any]) -> tuple[Any, Any]:
        x = np.array([[r.features[f] for f in FEATURES] for r in subset], dtype=np.float64)
        y = np.array([1 if r.is_fraud else 0 for r in subset], dtype=np.int64)
        return x, y

    x_train, y_train = xy(train_rows)
    x_test, y_test = xy(test_rows)
    clf = lightgbm.LGBMClassifier(random_state=seed, **HYPERPARAMETERS).fit(x_train, y_train)
    p_test = np.asarray(clf.predict_proba(x_test))[:, 1]

    dump = clf.booster_.dump_model()
    # tree_model scores sigmoid(sum of leaves): plain gradient boosting, binary, sigmoid 1.
    if dump.get("objective") != "binary sigmoid:1" or dump.get("num_class") != 1:
        raise SystemExit(f"unexpected objective {dump.get('objective')!r}")
    if dump.get("average_output"):
        raise SystemExit("averaged (rf) trees cannot be scored by tree_model")
    model = TreeEnsembleModel(
        version=model_version,
        algo="lightgbm",
        features=FEATURES,
        trees=tuple(tree_from_lightgbm(t["tree_structure"]) for t in dump["tree_info"]),
    )
    pure = np.array([model.probability(r.features) for r in test_rows])
    parity = float(np.abs(pure - p_test).max())

    incumbent = load_model_file(ROOT / "models" / INCUMBENT)
    p_lr = np.array([incumbent.probability(r.features) for r in test_rows])
    metrics: dict[str, Any] = {
        "dataset": "synthetic",
        "test_window_days": TEST_DAYS,
        "train_rows": len(train_rows),
        "test_rows": len(test_rows),
        "test_fraud_rate": _r(y_test.mean(), 5),
        "model": {
            "pr_auc": _r(average_precision_score(y_test, p_test)),
            "roc_auc": _r(roc_auc_score(y_test, p_test)),
            "brier": _r(brier_score_loss(y_test, p_test), 6),
        },
        "incumbent": {
            "version": incumbent.version,
            "pr_auc": _r(average_precision_score(y_test, p_lr)),
            "roc_auc": _r(roc_auc_score(y_test, p_lr)),
            "brier": _r(brier_score_loss(y_test, p_lr), 6),
        },
        "trees": len(model.trees),
        "nodes": sum(len(t.feature) for t in model.trees),
        "parity_max_abs_diff": parity,
    }
    training = {
        "seed": seed,
        "synthetic_config": {
            "customers": config.customers,
            "merchants": config.merchants,
            "days": config.days,
            "end": config.end.isoformat(),
            "devices": True,
            "device_rings": config.device_rings,
            "household_share": config.household_share,
            "device_share": config.device_share,
        },
        "split": f"time-based; test = last {TEST_DAYS} days",
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "estimator": "LGBMClassifier",
        "hyperparameters": {**HYPERPARAMETERS, "random_state": seed},
        "use": "shadow scoring only (ADR-048)",
        "python": platform.python_version(),
        "lightgbm": lightgbm.__version__,
        "numpy": np.__version__,
    }
    artifact = model.model_copy(update={"metrics": metrics, "training": training})
    return artifact.model_dump(mode="json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the LightGBM shadow challenger.")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--model-version", default="v3")
    parser.add_argument("--out", type=Path, default=None, help="default models/lgbm-<version>.json")
    args = parser.parse_args()
    out: Path = args.out or ROOT / "models" / f"lgbm-{args.model_version}.json"

    artifact = train(args.seed, args.model_version)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(artifact, sort_keys=True, separators=(",", ":")) + "\n", "utf-8")
    sys.stdout.write(json.dumps(artifact["metrics"], indent=2, sort_keys=True) + "\n")
    sys.stdout.write(f"wrote {out}\n")


if __name__ == "__main__":
    main()
