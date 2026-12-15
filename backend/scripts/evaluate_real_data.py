"""Evaluation on real payments: the IEEE-CIS fraud dataset (M16, ADR-054 section 2).

    uv run python -I scripts/evaluate_real_data.py --data data/ieee-cis

Offline only. Reads ``train_transaction.csv`` and ``train_identity.csv`` of the Kaggle
competition ``ieee-fraud-detection`` (downloaded by the user under its rules: non-commercial
use, no redistribution; ``backend/data/`` is git-ignored). Writes aggregate metrics to
``evals/results/m16-real-data.json``; no row of the dataset leaves ``--data``.

The protocol was fixed in ADR-054 before the first run:

- **Mapping.** The dataset has no customer, merchant or device identifier, so each is a
  stand-in: customer = ``card1``-``card6`` + ``addr1``; merchant and category =
  ``ProductCD``; device = ``DeviceType``, ``DeviceInfo``, ``id_30``, ``id_31``, ``id_33``
  where the payment has an identity row (a coarse fingerprint shared by many customers; an
  identity row with all five empty counts as no device); amount in minor units of USD;
  every payment succeeded.
- **Split.** By time: the first 80 % of the ``TransactionDT`` span trains, the rest tests.
- **A.** Logistic regression and LightGBM on the 13 platform features, computed by the
  platform's one feature walk (``iter_features``).
- **B.** LightGBM on the dataset's own columns (numbers as they are, text as category
  codes, ``TransactionDT`` left out): the reference for how much signal the data holds.
- **C.** The registered ``lr-v2`` and ``lgbm-v3``, trained on synthetic data, unchanged.

A **second run** (``--customer-key card_address_start``, protocol added to ADR-054 after the
first result and before that run) changes one thing: the customer stand-in gains the day the
card was first seen, ``floor(TransactionDT / 86,400) - D1``. It writes
``m16-real-data-run2.json``; both results are kept.

Hyperparameters are ADR-048's; nothing is tuned and nothing is registered. The platform
features are cached in ``--data`` (``platform_features.npz``, local only) because the walk
takes minutes. Needs numpy, scikit-learn and lightgbm.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import lightgbm
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from ledgerguard.infrastructure.risk_assets import load_any_model_file
from ledgerguard.risk.dataset import iter_features
from ledgerguard.risk.features import FEATURE_NAMES

ROOT = Path(__file__).resolve().parents[1]
# The 13 features the serving models use (amount_minor itself feeds rules only).
FEATURES: tuple[str, ...] = tuple(f for f in FEATURE_NAMES if f != "amount_minor")
ORIGIN = datetime(2017, 12, 1, tzinfo=UTC)  # any fixed origin: only differences are used
TRAIN_SHARE = 0.8
BOOTSTRAP = 1000
SEED = 7
REVIEW_CAPACITY = 0.02
CUSTOMER_COLUMNS = ("card1", "card2", "card3", "card4", "card5", "card6", "addr1")
# Customer stand-ins: the first run's, and the second run's with the card's start day.
CUSTOMER_KEYS = ("card_address", "card_address_start")
DAY = 86_400
DEVICE_COLUMNS = ("DeviceType", "DeviceInfo", "id_30", "id_31", "id_33")
NOT_FEATURES = {"TransactionID", "isFraud", "TransactionDT"}

Array = np.ndarray[Any, Any]


@dataclass(frozen=True, slots=True)
class Payment:
    """One dataset row, mapped to what the platform's feature walk reads."""

    index: int  # row position in the transaction file
    customer_token: str
    merchant_id: str
    merchant_category: str
    amount_minor: int
    currency: str
    created_at: datetime
    status: str
    device_id: str | None


def _file(data: Path, name: str) -> Path:
    """``<data>/<name>``, or the same file inside a folder of that name (how the
    competition's zip files unpack)."""
    path = data / name
    return path / name if path.is_dir() else path


def _log(message: str) -> None:
    sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {message}\n")
    sys.stderr.flush()


# ---------------------------------------------------------------- loading
def load(
    data: Path, customer_key: str = "card_address"
) -> tuple[list[Payment], Array, Array, Array, list[str], dict[str, int]]:
    """Mapped payments, labels, ``TransactionDT``, the raw feature matrix and its columns."""
    with _file(data, "train_identity.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        id_head = next(reader)
        identity = {row[0]: row[1:] for row in reader}
    if customer_key not in CUSTOMER_KEYS:
        raise ValueError(f"unknown customer key {customer_key!r}")
    with_start = customer_key == "card_address_start"
    id_columns = id_head[1:]
    device_at = [id_columns.index(c) for c in DEVICE_COLUMNS]

    payments: list[Payment] = []
    labels: list[int] = []
    times: list[int] = []
    with _file(data, "train_transaction.csv").open("rb") as counting:
        total = sum(chunk.count(b"\n") for chunk in iter(lambda: counting.read(1 << 24), b"")) - 1
    with _file(data, "train_transaction.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        head = next(reader)
        at = {c: i for i, c in enumerate(head)}
        kept = [i for i, c in enumerate(head) if c not in NOT_FEATURES]
        columns = [head[i] for i in kept] + id_columns
        # float32, filled row by row: as Python lists the 590,540 x 431 values would need
        # several gigabytes.
        raw = np.empty((total, len(columns)), dtype=np.float32)
        codes: list[dict[str, float] | None] = [None] * len(columns)
        numeric_seen = [False] * len(columns)
        customer_at = [at[c] for c in CUSTOMER_COLUMNS]
        no_identity = [""] * len(id_columns)
        counts = {"with_identity_row": 0, "with_device": 0, "without_start_day": 0}
        for n, row in enumerate(reader):
            ident = identity.get(row[at["TransactionID"]])
            device: str | None = None
            if ident is not None:
                counts["with_identity_row"] += 1
                parts = [ident[i] for i in device_at]
                if any(parts):
                    device = "|".join(parts)
                    counts["with_device"] += 1
            seconds = int(row[at["TransactionDT"]])
            product = row[at["ProductCD"]]
            customer = "|".join(row[i] for i in customer_at)
            if with_start:
                since_first = row[at["D1"]]
                if since_first == "":
                    counts["without_start_day"] += 1
                    customer += "|"
                else:
                    customer += f"|{seconds // DAY - int(float(since_first))}"
            payments.append(
                Payment(
                    index=n,
                    customer_token=customer,
                    merchant_id=product,
                    merchant_category=product,
                    amount_minor=round(float(row[at["TransactionAmt"]]) * 100),
                    currency="USD",
                    created_at=ORIGIN + timedelta(seconds=seconds),
                    status="settled_sim",
                    device_id=device,
                )
            )
            labels.append(int(row[at["isFraud"]]))
            times.append(seconds)
            values = [row[i] for i in kept] + (ident if ident is not None else no_identity)
            raw[n] = _encode(values, codes, numeric_seen, columns)
            if n and n % 100_000 == 0:
                _log(f"read {n} rows")
    if len(payments) != total:
        raise ValueError(f"expected {total} rows, read {len(payments)}")
    counts["categorical_columns"] = sum(c is not None for c in codes)
    return (
        payments,
        np.array(labels, dtype=np.int64),
        np.array(times, dtype=np.int64),
        raw,
        columns,
        counts,
    )


def _encode(
    values: list[str],
    codes: list[dict[str, float] | None],
    numeric_seen: list[bool],
    columns: list[str],
) -> list[float]:
    """Numbers as they are, empty as NaN, text as a per-column code in order of first
    appearance (label-free, so fitting it on the whole file leaks nothing)."""
    out: list[float] = []
    for j, v in enumerate(values):
        if v == "":
            out.append(float("nan"))
            continue
        table = codes[j]
        if table is None:
            try:
                out.append(float(v))
                numeric_seen[j] = True
                continue
            except ValueError:
                if numeric_seen[j]:
                    raise ValueError(f"column {columns[j]} mixes numbers and text") from None
                table = codes[j] = {}
        out.append(table.setdefault(v, float(len(table))))
    return out


def platform_features(payments: list[Payment], cache: Path) -> Array:
    """The 13 platform features per row (file order), from the shared feature walk."""
    if cache.exists():
        stored = np.load(cache)
        if list(stored["features"]) == list(FEATURES) and len(stored["x"]) == len(payments):
            _log(f"platform features from {cache.name}")
            return np.asarray(stored["x"])
    x = np.zeros((len(payments), len(FEATURES)), dtype=np.float64)
    started = time.monotonic()
    for done, (p, snapshot) in enumerate(iter_features(payments), start=1):
        x[p.index] = [snapshot[f] for f in FEATURES]
        if done % 50_000 == 0:
            _log(f"features for {done} payments ({time.monotonic() - started:.0f} s)")
    np.savez_compressed(cache, x=x, features=np.array(FEATURES))
    return x


# ---------------------------------------------------------------- models and metrics
def _lr(x: Array, y: Array, test: Array) -> Array:
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(C=1.0, max_iter=2000).fit(scaler.transform(x), y)
    proba: Array = np.asarray(model.predict_proba(scaler.transform(test)))
    return np.asarray(proba[:, 1])


def _lgbm(x: Array, y: Array, test: Array) -> Array:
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


def _metrics(y: Array, p: Array, resamples: list[Array]) -> dict[str, Any]:
    threshold = float(np.quantile(p[y == 0], 1 - REVIEW_CAPACITY))
    boot = [average_precision_score(y[i], p[i]) for i in resamples]
    return {
        "pr_auc": round(float(average_precision_score(y, p)), 4),
        "pr_auc_ci95": [
            round(float(np.percentile(boot, 2.5)), 4),
            round(float(np.percentile(boot, 97.5)), 4),
        ],
        "roc_auc": round(float(roc_auc_score(y, p)), 4),
        "brier": round(float(brier_score_loss(y, p)), 6),
        "recall_at_2pct_legit_flagged": round(float(np.mean(p[y == 1] > threshold)), 4),
    }


def _gain(y: Array, challenger: Array, incumbent: Array, resamples: list[Array]) -> dict[str, Any]:
    boot = [
        average_precision_score(y[i], challenger[i]) - average_precision_score(y[i], incumbent[i])
        for i in resamples
    ]
    return {
        "pr_auc_gain": round(
            float(average_precision_score(y, challenger) - average_precision_score(y, incumbent)),
            4,
        ),
        "ci95": [
            round(float(np.percentile(boot, 2.5)), 4),
            round(float(np.percentile(boot, 97.5)), 4),
        ],
    }


def evaluate(data: Path, customer_key: str = "card_address") -> dict[str, Any]:
    _log("reading the dataset")
    payments, y, seconds, raw, columns, counts = load(data, customer_key)
    second = customer_key == "card_address_start"
    cutoff = int(seconds.min() + TRAIN_SHARE * (seconds.max() - seconds.min()))
    train, test = seconds <= cutoff, seconds > cutoff
    _log(f"{len(y)} rows, train {int(train.sum())}, test {int(test.sum())}; feature walk")
    cache = "platform_features_start.npz" if second else "platform_features.npz"
    x = platform_features(payments, data / cache)
    y_train, y_test = y[train], y[test]
    rng = np.random.default_rng(SEED)
    resamples = [rng.integers(0, len(y_test), len(y_test)) for _ in range(BOOTSTRAP)]

    _log("A: platform features")
    a_lr = _lr(x[train], y_train, x[test])
    a_lgbm = _lgbm(x[train], y_train, x[test])
    _log(f"B: LightGBM on the dataset's {len(columns)} columns")
    b_lgbm = _lgbm(raw[train], y_train, raw[test])
    _log("C: registered synthetic models, unchanged")
    transfer: dict[str, Array] = {}
    for file in ("lr-v2.json", "lgbm-v3.json"):
        model = load_any_model_file(ROOT / "models" / file)
        at = [FEATURES.index(f) for f in model.features]
        transfer[model.version] = np.array(
            [model.probability(dict(zip(model.features, row[at], strict=True))) for row in x[test]]
        )
    _log("metrics and bootstrap intervals")
    customers = {p.customer_token for p in payments}
    test_x = x[test]
    return {
        "protocol": (
            "ADR-054 section 2, second run (customer key chosen after the first result)"
            if second
            else "ADR-054 section 2 (fixed 2026-12-14)"
        ),
        "dataset": "Kaggle ieee-fraud-detection: train_transaction.csv, train_identity.csv",
        "versions": {
            "scikit_learn": sklearn.__version__,
            "lightgbm": lightgbm.__version__,
            "numpy": np.__version__,
        },
        "rows": len(y),
        "fraud": int(y.sum()),
        "fraud_rate": round(float(y.mean()), 5),
        "span_days": round(float((seconds.max() - seconds.min()) / 86_400), 1),
        "mapping": {
            "customer": "+".join(CUSTOMER_COLUMNS)
            + ("+floor(TransactionDT/86400)-D1" if second else ""),
            **({"payments_without_start_day": counts["without_start_day"]} if second else {}),
            "distinct_customers": len(customers),
            "merchant_and_category": "ProductCD",
            "device": "+".join(DEVICE_COLUMNS),
            "distinct_devices": len({p.device_id for p in payments if p.device_id}),
            "payments_with_identity_row": counts["with_identity_row"],
            "payments_with_device": counts["with_device"],
            "status": "every payment counted as succeeded",
        },
        "split": {
            "rule": f"TransactionDT <= {cutoff} trains (first {TRAIN_SHARE:.0%} of the span)",
            "train_rows": int(train.sum()),
            "train_fraud_rate": round(float(y_train.mean()), 5),
            "test_rows": int(test.sum()),
            "test_fraud": int(y_test.sum()),
            "test_fraud_rate": round(float(y_test.mean()), 5),
        },
        "platform_features_on_test": {
            name: {
                "mean": round(float(test_x[:, k].mean()), 4),
                "share_nonzero": round(float((test_x[:, k] != 0).mean()), 4),
            }
            for k, name in enumerate(FEATURES)
        },
        "A_platform_features": {
            "logistic_regression": _metrics(y_test, a_lr, resamples),
            "lightgbm": _metrics(y_test, a_lgbm, resamples),
            "lightgbm_minus_logistic_regression": _gain(y_test, a_lgbm, a_lr, resamples),
        },
        "B_dataset_columns": {
            "columns": len(columns),
            "categorical_columns_as_codes": counts["categorical_columns"],
            "lightgbm": _metrics(y_test, b_lgbm, resamples),
        },
        "C_synthetic_models_unchanged": {
            f"registered_{version}": _metrics(y_test, scores, resamples)
            for version, scores in transfer.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "ieee-cis")
    parser.add_argument("--customer-key", choices=CUSTOMER_KEYS, default="card_address")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    name = (
        "m16-real-data-run2.json" if args.customer_key != "card_address" else "m16-real-data.json"
    )
    args.out = args.out or ROOT / "evals" / "results" / name
    report = evaluate(args.data, args.customer_key)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    sys.stdout.write(f"wrote {args.out}\n")


if __name__ == "__main__":
    main()
