"""Retraining on the platform's delayed, noisy labels (M16, ADR-054 section 3). Report only.

    uv run python scripts/retrain_on_labels.py --client-id <uuid> \
        --end 2026-12-09T13:00:33+00:00 --truth evals/results/m13-history-labels.jsonl

For one client with simulated history (``simulate_outcomes.py history --truth``):

- **Train** on the dataset as it could have been built 30 days before ``--end``
  (``load_dataset``: payments at least 21 days old then, labels known then; an unlabelled
  matured payment counts as legitimate). Each recipe is trained twice on the same rows:
  with those platform labels, and with the generator's ground truth.
- **Test** on every later payment up to ``--end``, judged against the ground truth.

Recipes, fixed in ADR-048: logistic regression on the ``v2`` features, and LightGBM. The
registered models (trained on other synthetic data with perfect labels) score the same
test rows as a reference. Nothing is registered: a model trained this way is a candidate
under ADR-005. Needs numpy, scikit-learn and lightgbm; connects as the app role.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import lightgbm
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.preprocessing import StandardScaler
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.datasets import load_dataset
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_any_model_file
from ledgerguard.risk.dataset import MATURITY, DatasetCut, LabelledRow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_model import DEVICE_FEATURES, MODEL_FEATURES  # type: ignore[import-not-found]  # noqa: E402

FEATURES: tuple[str, ...] = MODEL_FEATURES + DEVICE_FEATURES
LEAD = timedelta(days=30)  # the training cut is this long before --end
BOOTSTRAP = 1000
SEED = 13
REVIEW_CAPACITY = 0.02

Array = np.ndarray[Any, Any]


def _x(rows: list[LabelledRow]) -> Array:
    return np.array([[r.features[f] for f in FEATURES] for r in rows], dtype=np.float64)


def _fit_lr(x: Array, y: Array, test: Array) -> Array:
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(C=1.0, max_iter=2000).fit(scaler.transform(x), y)
    return np.asarray(model.predict_proba(scaler.transform(test))[:, 1])


def _fit_lgbm(x: Array, y: Array, test: Array) -> Array:
    model = lightgbm.LGBMClassifier(
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=31,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,
        random_state=SEED,
        verbose=-1,
    ).fit(x, y)
    proba: Array = np.asarray(model.predict_proba(test))
    return np.asarray(proba[:, 1])


def _recall_at_capacity(y: Array, p: Array) -> float:
    """Recall when the highest scores are flagged until 2% of legitimate rows are."""
    threshold = float(np.quantile(p[y == 0], 1 - REVIEW_CAPACITY))
    return float(np.mean(p[y == 1] > threshold))


def _metrics(y: Array, p: Array) -> dict[str, float]:
    return {
        "pr_auc": round(float(average_precision_score(y, p)), 4),
        "roc_auc": round(float(roc_auc_score(y, p)), 4),
        "recall_at_2pct_legit_flagged": round(_recall_at_capacity(y, p), 4),
    }


def _difference(y: Array, noisy: Array, clean: Array) -> dict[str, float]:
    """PR-AUC(platform labels) - PR-AUC(true labels) with a bootstrap interval over rows."""
    rng = np.random.default_rng(SEED)
    n = len(y)
    diffs = []
    for _ in range(BOOTSTRAP):
        i = rng.integers(0, n, n)
        if y[i].sum() == 0:
            continue
        diffs.append(
            average_precision_score(y[i], noisy[i]) - average_precision_score(y[i], clean[i])
        )
    return {
        "pr_auc_difference": round(
            float(average_precision_score(y, noisy) - average_precision_score(y, clean)), 4
        ),
        "ci95_low": round(float(np.percentile(diffs, 2.5)), 4),
        "ci95_high": round(float(np.percentile(diffs, 97.5)), 4),
    }


def evaluate(
    train: DatasetCut, everything: DatasetCut, truth: dict[str, bool], train_cutoff: datetime
) -> dict[str, Any]:
    test_rows = [r for r in everything.rows if r.created_at > train_cutoff]
    x_train, x_test = _x(train.rows), _x(test_rows)
    y_platform = np.array([int(r.is_fraud) for r in train.rows])
    y_true_train = np.array([int(truth[r.transaction_id or ""]) for r in train.rows])
    y_test = np.array([int(truth[r.transaction_id or ""]) for r in test_rows])
    report: dict[str, Any] = {
        "train": {
            "cutoff": train_cutoff.isoformat(),
            "rows": len(train.rows),
            "rows_up_to": train.row_cutoff.isoformat(),
            "platform_fraud_labels": int(y_platform.sum()),
            "true_frauds": int(y_true_train.sum()),
            "platform_labels_that_are_wrong": int((y_platform & (1 - y_true_train)).sum()),
            "true_frauds_without_a_label": int(((1 - y_platform) & y_true_train).sum()),
        },
        "test": {
            "rows": len(test_rows),
            "true_frauds": int(y_test.sum()),
            "from": train_cutoff.isoformat(),
            "to": everything.cutoff.isoformat(),
        },
        "models": {},
    }
    for name, fit in (("logistic_regression", _fit_lr), ("lightgbm", _fit_lgbm)):
        noisy = fit(x_train, y_platform, x_test)
        clean = fit(x_train, y_true_train, x_test)
        report["models"][name] = {
            "trained_on_platform_labels": _metrics(y_test, noisy),
            "trained_on_true_labels": _metrics(y_test, clean),
            "platform_minus_true": _difference(y_test, noisy, clean),
        }
    for file in ("lr-v2.json", "lgbm-v3.json"):
        model = load_any_model_file(ROOT / "models" / file)
        scores = np.array([model.score(r.features) for r in test_rows])
        report["models"][f"registered_{model.version}"] = _metrics(y_test, scores)
    return report


async def _run(client_id: UUID, end: datetime, truth_file: Path) -> dict[str, Any]:
    with truth_file.open(encoding="utf-8") as f:
        truth = {r["transaction_id"]: bool(r["is_fraud"]) for r in map(json.loads, f)}
    engine = create_async_engine(get_settings().database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        train = await load_dataset(factory, client_id, cutoff=end - LEAD, maturity=MATURITY)
        everything = await load_dataset(factory, client_id, cutoff=end, maturity=timedelta(0))
    finally:
        await engine.dispose()
    return {
        "protocol": "ADR-054 section 3 (fixed 2026-12-14)",
        "client_id": str(client_id),
        "features": list(FEATURES),
        "versions": {
            "scikit_learn": sklearn.__version__,
            "lightgbm": lightgbm.__version__,
            "numpy": np.__version__,
        },
        **evaluate(train, everything, truth, end - LEAD),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--client-id", type=UUID, required=True)
    parser.add_argument("--end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "evals" / "results" / "m16-retrain-on-labels.json"
    )
    args = parser.parse_args()
    if args.end.tzinfo is None:
        raise SystemExit("--end needs a time zone")
    report = asyncio.run(_run(args.client_id, args.end, args.truth))
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    sys.stdout.write(f"wrote {args.out}\n")


if __name__ == "__main__":
    main()
