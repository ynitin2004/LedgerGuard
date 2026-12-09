"""M12 model evaluation under the protocol fixed in ADR-048 (before any challenger ran).

    make evaluate-models              # Linux/macOS/CI (needs numpy, scikit-learn, lightgbm)
    ./scripts/dev.ps1 evaluate-models # Windows: inside the ML container (ADR-021)

Seeds 7-11 of the device-enabled synthetic data; a temporal and a customer-disjoint
temporal split; logistic regression (the incumbent recipe, v1 and v2 features) against
HistGradientBoosting and LightGBM with hyperparameters fixed in ADR-048. Reports PR-AUC,
ROC-AUC, Brier, a bootstrap interval for each challenger's gain, reliability tables, PR
curves and cohorts, then the threshold search on the active engine (rules 1.1 + lr-v2).
Writes ``evals/results/m12-model-eval.json`` and ``docs/m12/reliability.svg``.
Deterministic for a given seed list and locked dependency versions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

import lightgbm
import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

from ledgerguard.infrastructure.risk_assets import load_model_file, load_policy, load_rules
from ledgerguard.risk.dataset import LabelledRow, build_rows
from ledgerguard.risk.engine import RiskEngine
from ledgerguard.synthetic import SyntheticConfig, generate

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_model import DEVICE_FEATURES, MODEL_FEATURES  # type: ignore[import-not-found]  # noqa: E402

V1_FEATURES: tuple[str, ...] = MODEL_FEATURES
V2_FEATURES: tuple[str, ...] = MODEL_FEATURES + DEVICE_FEATURES
SEEDS = (7, 8, 9, 10, 11)
TEST_DAYS = 9
DISJOINT_TEST_SHARE = 0.2
BOOTSTRAP = 1000
ADOPTION_MARGIN = 0.05  # ADR-005
REVIEW_CAPACITY = 0.02  # user, 2026-12-09: at most 2% of legitimate payments flagged
AMOUNT_BANDS = ((0, 2_000), (2_000, 10_000), (10_000, 50_000), (50_000, None))
CALIBRATION_SEEDS = (8, 9)
TUNE_SEEDS = (10, 11)
JUDGE_SEED = 7

Array = np.ndarray[Any, Any]


# ---------------------------------------------------------------- data and splits
def _group(row: LabelledRow) -> str:
    """Rings are one group (their device), so a ring never straddles the split."""
    if row.pattern == "device_ring" and row.device_id is not None:
        return f"ring:{row.device_id}"
    return f"customer:{row.customer_token}"


def _in_test_group(seed: int, group: str) -> bool:
    digest = hashlib.sha256(f"{seed}:{group}".encode()).hexdigest()
    return int(digest[:8], 16) / 2**32 < DISJOINT_TEST_SHARE


def _splits(seed: int, rows: list[LabelledRow]) -> dict[str, tuple[list[LabelledRow], ...]]:
    cutoff = SyntheticConfig().end - timedelta(days=TEST_DAYS)
    test_group = {g: _in_test_group(seed, g) for g in {_group(r) for r in rows}}
    before = [r for r in rows if r.created_at < cutoff]
    after = [r for r in rows if r.created_at >= cutoff]
    return {
        "temporal": (before, after),
        "customer_disjoint": (
            [r for r in before if not test_group[_group(r)]],
            [r for r in after if test_group[_group(r)]],
        ),
    }


def _xy(rows: Sequence[LabelledRow], features: tuple[str, ...]) -> tuple[Array, Array]:
    x = np.array([[r.features[f] for f in features] for r in rows], dtype=np.float64)
    y = np.array([1 if r.is_fraud else 0 for r in rows], dtype=np.int64)
    return x, y


# ---------------------------------------------------------------- models (fixed, ADR-048)
def _lr(features: tuple[str, ...]) -> Callable[[list[LabelledRow], list[LabelledRow], int], Array]:
    def fit_predict(train: list[LabelledRow], test: list[LabelledRow], _seed: int) -> Array:
        x, y = _xy(train, features)
        scaler = StandardScaler().fit(x)
        lr = LogisticRegression(C=1.0, max_iter=2000).fit(scaler.transform(x), y)
        return np.asarray(lr.predict_proba(scaler.transform(_xy(test, features)[0]))[:, 1])

    return fit_predict


def _hgb(train: list[LabelledRow], test: list[LabelledRow], seed: int) -> Array:
    x, y = _xy(train, V2_FEATURES)
    model = HistGradientBoostingClassifier(random_state=seed).fit(x, y)
    return np.asarray(model.predict_proba(_xy(test, V2_FEATURES)[0])[:, 1])


def _lgbm(train: list[LabelledRow], test: list[LabelledRow], seed: int) -> Array:
    x, y = _xy(train, V2_FEATURES)
    model = lightgbm.LGBMClassifier(
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=31,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,
        random_state=seed,
        verbose=-1,
    ).fit(x, y)
    proba: Array = np.asarray(model.predict_proba(_xy(test, V2_FEATURES)[0]))
    return np.asarray(proba[:, 1])


MODELS: dict[str, Callable[[list[LabelledRow], list[LabelledRow], int], Array]] = {
    "lr_v1_features": _lr(V1_FEATURES),
    "lr": _lr(V2_FEATURES),
    "hist_gradient_boosting": _hgb,
    "lightgbm": _lgbm,
}
INCUMBENT = "lr"
CHALLENGERS = ("hist_gradient_boosting", "lightgbm")


# ---------------------------------------------------------------- metrics
def _r(v: float, n: int = 4) -> float:
    return round(float(v), n)


def _metrics(y: Array, p: Array) -> dict[str, Any]:
    return {
        "pr_auc": _r(average_precision_score(y, p)),
        "roc_auc": _r(roc_auc_score(y, p)),
        "brier": _r(brier_score_loss(y, p), 6),
        "rows": len(y),
        "fraud": int(y.sum()),
    }


def _reliability(y: Array, p: Array, bins: int = 10) -> list[dict[str, Any]]:
    """Quantile bins: most scores are tiny, so equal-width bins would leave 9 of 10 empty."""
    order = np.argsort(p, kind="stable")
    out = []
    for chunk in np.array_split(order, bins):
        out.append(
            {
                "rows": len(chunk),
                "mean_predicted": _r(p[chunk].mean(), 6),
                "observed_rate": _r(y[chunk].mean(), 6),
            }
        )
    return out


def _pr_points(y: Array, p: Array) -> list[dict[str, float]]:
    precision, recall, _ = precision_recall_curve(y, p)
    out = []
    for target in np.linspace(0.0, 1.0, 21):
        reachable = precision[recall >= target]
        out.append(
            {"recall": _r(target, 2), "precision": _r(reachable.max() if len(reachable) else 0.0)}
        )
    return out


def _cohorts(rows: list[LabelledRow]) -> dict[str, Array]:
    y = np.array([r.is_fraud for r in rows])
    pattern = np.array([r.pattern or "none" for r in rows])
    amount = np.array([r.amount_minor for r in rows])
    history = np.array([r.features["history_count_30d"] for r in rows])
    device = np.array([r.features["has_device"] == 1 for r in rows])
    masks: dict[str, Array] = {}
    for p in sorted(set(pattern.tolist()) - {"none"}):
        masks[f"pattern:{p}_vs_legit"] = (pattern == p) | ~y
    for lo, hi in AMOUNT_BANDS:
        name = f"amount:{lo}-{hi if hi is not None else 'up'}"
        masks[name] = (amount >= lo) & (amount < hi) if hi is not None else amount >= lo
    masks["customer:new"] = history == 0
    masks["customer:returning"] = history > 0
    masks["device:yes"] = device
    masks["device:no"] = ~device
    return masks


# ---------------------------------------------------------------- model comparison
def compare(rows_by_seed: dict[int, list[LabelledRow]]) -> dict[str, Any]:
    scores: dict[str, dict[int, dict[str, Array]]] = {}
    labels: dict[str, dict[int, Array]] = {}
    test_rows: dict[str, dict[int, list[LabelledRow]]] = {}
    for seed, rows in rows_by_seed.items():
        for split, (train, test) in _splits(seed, rows).items():
            labels.setdefault(split, {})[seed] = _xy(test, ())[1]
            test_rows.setdefault(split, {})[seed] = test
            for name, fit_predict in MODELS.items():
                scores.setdefault(split, {}).setdefault(seed, {})[name] = fit_predict(
                    train, test, seed
                )

    report: dict[str, Any] = {}
    rng = np.random.default_rng(20261209)
    for split in ("temporal", "customer_disjoint"):
        per_seed = {
            seed: {m: _metrics(labels[split][seed], s) for m, s in models.items()}
            for seed, models in scores[split].items()
        }
        mean = {
            m: {
                k: _r(np.mean([per_seed[s][m][k] for s in per_seed])) for k in ("pr_auc", "roc_auc")
            }
            | {"brier": _r(np.mean([per_seed[s][m]["brier"] for s in per_seed]), 6)}
            for m in MODELS
        }
        section: dict[str, Any] = {"per_seed": per_seed, "mean": mean}
        if split == "customer_disjoint":
            section["adoption"] = {
                c: _gain_with_interval(rng, labels[split], scores[split], c) for c in CHALLENGERS
            }
            y_all = np.concatenate([labels[split][s] for s in SEEDS])
            pooled = {m: np.concatenate([scores[split][s][m] for s in SEEDS]) for m in MODELS}
            rows_all = [r for s in SEEDS for r in test_rows[split][s]]
            section["reliability"] = {m: _reliability(y_all, pooled[m]) for m in MODELS}
            section["pr_curve"] = {m: _pr_points(y_all, pooled[m]) for m in MODELS}
            section["cohorts"] = {
                name: {
                    "rows": int(mask.sum()),
                    "fraud": int(y_all[mask].sum()),
                    **{
                        m: _r(average_precision_score(y_all[mask], pooled[m][mask])) for m in MODELS
                    },
                }
                for name, mask in _cohorts(rows_all).items()
                if y_all[mask].sum() > 0
            }
        report[split] = section
    return report


def _gain_with_interval(
    rng: np.random.Generator,
    labels: dict[int, Array],
    scores: dict[int, dict[str, Array]],
    challenger: str,
) -> dict[str, Any]:
    def mean_gain(idx: dict[int, Array] | None) -> float:
        gains = []
        for s in SEEDS:
            i = idx[s] if idx is not None else slice(None)
            y = labels[s][i]
            gains.append(
                average_precision_score(y, scores[s][challenger][i])
                - average_precision_score(y, scores[s][INCUMBENT][i])
            )
        return float(np.mean(gains))

    point = mean_gain(None)
    boot = sorted(
        mean_gain({s: rng.integers(0, len(labels[s]), len(labels[s])) for s in SEEDS})
        for _ in range(BOOTSTRAP)
    )
    low, high = boot[int(0.025 * BOOTSTRAP)], boot[int(0.975 * BOOTSTRAP) - 1]
    return {
        "mean_gain": _r(point),
        "ci95": [_r(low), _r(high)],
        "margin": ADOPTION_MARGIN,
        "adopted": point >= ADOPTION_MARGIN and low > 0,
    }


# ---------------------------------------------------------------- threshold search
def _engine_parts(rows: list[LabelledRow]) -> dict[str, Array]:
    """What the policy needs per row, from the active engine: model score, soft weight, hits."""
    engine = RiskEngine(
        rules=load_rules(ROOT, "1.1"),
        model=load_model_file(ROOT / "models" / "lr-v2.json"),
        policy=load_policy(ROOT, "1.0"),
    )
    model, soft_w, soft, hard = [], [], [], []
    for r in rows:
        hits = engine.rules.evaluate(r.features)
        model.append(engine.model.score(r.features))
        soft_w.append(sum(h.weight for h in hits if h.severity == "soft"))
        soft.append(any(h.severity == "soft" for h in hits))
        hard.append(any(h.severity == "hard" for h in hits))
    return {
        "model": np.array(model),
        "soft_weight": np.array(soft_w),
        "soft": np.array(soft),
        "hard": np.array(hard),
        "fraud": np.array([r.is_fraud for r in rows]),
        "amount": np.array([r.amount_minor for r in rows], dtype=np.float64),
    }


def _decide(parts: dict[str, Array], model: Array, review: float, decline: float) -> Array:
    """policy.Policy.decide, vectorised: 2 decline, 1 review, 0 approve."""
    combined = np.round(np.clip(model + parts["soft_weight"], 0.0, 1.0), 5)
    out = np.zeros(len(combined), dtype=np.int64)
    out[parts["soft"] | (combined >= review)] = 1
    out[parts["hard"] | (combined >= decline)] = 2
    return out


def _outcome(parts: dict[str, Array], decisions: Array) -> dict[str, Any]:
    fraud, legit = parts["fraud"], ~parts["fraud"]
    flagged = decisions > 0
    return {
        "fraud_flagged": int((flagged & fraud).sum()),
        "fraud": int(fraud.sum()),
        "fraud_amount_flagged_share": _r(
            parts["amount"][flagged & fraud].sum() / parts["amount"][fraud].sum()
        ),
        "fraud_declined": int(((decisions == 2) & fraud).sum()),
        "legit_flagged_share": _r(flagged[legit].mean(), 5),
        "legit_declined_share": _r((decisions == 2)[legit].mean(), 5),
    }


def _search(parts: dict[str, Array], model: Array, max_decline_share: float) -> tuple[float, float]:
    """Best (review, decline) within both constraints, ranked by, in order (ADR-048):

    1. fraud amount flagged (the objective);
    2. fewer legitimate payments flagged;
    3. more fraud amount declined automatically. The decline threshold never changes
       which payments are flagged (a decline is also a flag), so 1 and 2 tie across
       decline thresholds; this key prefers declining fraud without an analyst, which the
       legit-declined constraint bounds;
    4. fewer legitimate payments declined.
    """
    legit, fraud = ~parts["fraud"], parts["fraud"]
    best: tuple[float, ...] | None = None  # (*key, review, decline)
    grid = np.round(np.arange(0.05, 1.0, 0.025), 3)
    for review in grid:
        for decline in grid[grid > review]:
            d = _decide(parts, model, float(review), float(decline))
            flagged = d > 0
            if flagged[legit].mean() > REVIEW_CAPACITY:
                continue
            if (d == 2)[legit].mean() > max_decline_share:
                continue
            declined = d == 2
            key = (
                float(parts["amount"][flagged & fraud].sum()),
                -float(flagged[legit].mean()),
                float(parts["amount"][declined & fraud].sum()),
                -float(declined[legit].mean()),
            )
            if best is None or key > best[:4]:
                best = (*key, float(review), float(decline))
    assert best is not None, "no thresholds satisfy the constraints"  # noqa: S101
    return best[4], best[5]


def threshold_search(rows_by_seed: dict[int, list[LabelledRow]]) -> dict[str, Any]:
    cutoff = SyntheticConfig().end - timedelta(days=TEST_DAYS)

    def window(seeds: Sequence[int]) -> dict[str, Array]:
        rows = [r for s in seeds for r in rows_by_seed[s] if r.created_at >= cutoff]
        return _engine_parts(rows)

    calib, tune, judge = window(CALIBRATION_SEEDS), window(TUNE_SEEDS), window((JUDGE_SEED,))
    current = load_policy(ROOT, "1.0")
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(
        calib["model"], calib["fraud"].astype(float)
    )
    variants: dict[str, Callable[[dict[str, Array]], Array]] = {
        "raw": lambda p: p["model"],
        "calibrated": lambda p: np.asarray(iso.predict(p["model"])),
    }
    base_tune = _decide(tune, tune["model"], current.review_threshold, current.decline_threshold)
    max_decline = float((base_tune == 2)[~tune["fraud"]].mean())
    result: dict[str, Any] = {
        "constraints": {
            "legit_flagged_share_max": REVIEW_CAPACITY,
            "legit_declined_share_max": _r(max_decline, 5),
            "objective": "fraud amount flagged (review or decline), minor units, mixed currencies",
        },
        "current_1_0_on_judge": _outcome(
            judge,
            _decide(judge, judge["model"], current.review_threshold, current.decline_threshold),
        ),
        "calibration_brier": {
            "raw": _r(brier_score_loss(judge["fraud"], judge["model"]), 6),
            "calibrated": _r(brier_score_loss(judge["fraud"], variants["calibrated"](judge)), 6),
        },
    }
    for name, scorer in variants.items():
        review, decline = _search(tune, scorer(tune), max_decline)
        result[name] = {
            "review_threshold": review,
            "decline_threshold": decline,
            "on_tune": _outcome(tune, _decide(tune, scorer(tune), review, decline)),
            "on_judge": _outcome(judge, _decide(judge, scorer(judge), review, decline)),
        }
    # ADR-048's ship rule, applied here rather than by hand, on unrounded values. On the
    # judging window the decline limit is 1.0's legitimate decline rate on those same rows.
    # Calibrated scores win only if they meet both constraints there and flag more fraud
    # amount than raw; the chosen thresholds ship only if they do the same against 1.0.
    base = _decide(judge, judge["model"], current.review_threshold, current.decline_threshold)
    judge_limit = float((base == 2)[~judge["fraud"]].mean())

    def judged(decisions: Array) -> tuple[float, bool]:
        legit, fraud = ~judge["fraud"], judge["fraud"]
        amount = float(judge["amount"][(decisions > 0) & fraud].sum())
        valid = bool(
            (decisions > 0)[legit].mean() <= REVIEW_CAPACITY
            and (decisions == 2)[legit].mean() <= judge_limit
        )
        return amount, valid

    scored = {
        name: judged(
            _decide(
                judge,
                scorer(judge),
                result[name]["review_threshold"],
                result[name]["decline_threshold"],
            )
        )
        for name, scorer in variants.items()
    }
    cal_amount, cal_valid = scored["calibrated"]
    choice = "calibrated" if cal_valid and cal_amount > scored["raw"][0] else "raw"
    amount, valid = scored[choice]
    result["decision"] = {
        "scores": choice,
        "review_threshold": result[choice]["review_threshold"],
        "decline_threshold": result[choice]["decline_threshold"],
        "judge_legit_declined_share_max": _r(judge_limit, 5),
        "ship": valid and amount > judged(base)[0],
    }
    return result


# ---------------------------------------------------------------- reliability plot
def _svg(reliability: dict[str, list[dict[str, Any]]], models: Sequence[str]) -> str:
    """Log-log reliability plot without a plotting library (numpy is all we import).

    A bin with no observed fraud, or a mean prediction below 1e-5, has no place on a log
    axis: it is left out and counted in the legend rather than pinned to the floor.
    """
    size, pad, lo = 360, 48, -5.0
    colours = {"lr": "#0f766e", "lightgbm": "#b45309", "hist_gradient_boosting": "#6d28d9"}

    def xy(v: float) -> float:
        return pad + (max(float(np.log10(max(v, 1e-5))), lo) - lo) / -lo * (size - 2 * pad)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        'font-family="sans-serif" font-size="11">',
        f'<rect width="{size}" height="{size}" fill="white"/>',
        f'<line x1="{pad}" y1="{size - pad}" x2="{size - pad}" y2="{pad}" stroke="#999" '
        'stroke-dasharray="4 4"/>',
        f'<text x="{size / 2}" y="{size - 12}" text-anchor="middle">mean predicted (log10)</text>',
        f'<text x="14" y="{size / 2}" transform="rotate(-90 14 {size / 2})" text-anchor="middle">'
        "observed fraud rate (log10)</text>",
    ]
    for exp in range(int(lo), 1):
        t = xy(10.0**exp)
        parts.append(f'<text x="{t}" y="{size - pad + 14}" text-anchor="middle">1e{exp}</text>')
        parts.append(f'<text x="{pad - 6}" y="{size - t + 4}" text-anchor="end">1e{exp}</text>')
    for i, m in enumerate(models):
        shown = [
            b for b in reliability[m] if b["observed_rate"] > 0 and b["mean_predicted"] >= 10.0**lo
        ]
        pts = " ".join(
            f"{xy(b['mean_predicted']):.1f},{size - xy(b['observed_rate']):.1f}" for b in shown
        )
        c = colours.get(m, "#333")
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"/>')
        for b in shown:
            x, y = xy(b["mean_predicted"]), size - xy(b["observed_rate"])
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" fill="{c}"/>')
        hidden = len(reliability[m]) - len(shown)
        label = f"{m} ({hidden} of {len(reliability[m])} bins not plottable)" if hidden else m
        parts.append(f'<text x="{pad + 6}" y="{pad + 14 * (i + 1)}" fill="{c}">{label}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=ROOT / "evals" / "results" / "m12-model-eval.json"
    )
    parser.add_argument("--svg", type=Path, default=REPO / "docs" / "m12" / "reliability.svg")
    args = parser.parse_args()

    rows_by_seed = {s: build_rows(generate(SyntheticConfig(seed=s, devices=True))) for s in SEEDS}
    report: dict[str, Any] = {
        "protocol": "ADR-048 (fixed 2026-12-09)",
        "seeds": list(SEEDS),
        "versions": {
            "scikit_learn": sklearn.__version__,
            "lightgbm": lightgbm.__version__,
            "numpy": np.__version__,
        },
        "models": compare(rows_by_seed),
        "thresholds": threshold_search(rows_by_seed),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.svg.parent.mkdir(parents=True, exist_ok=True)
    reliability = report["models"]["customer_disjoint"]["reliability"]
    args.svg.write_text(
        _svg(reliability, ("lr", "lightgbm", "hist_gradient_boosting")), encoding="utf-8"
    )
    summary = {
        "mean_customer_disjoint": report["models"]["customer_disjoint"]["mean"],
        "adoption": report["models"]["customer_disjoint"]["adoption"],
        "thresholds": {k: v for k, v in report["thresholds"].items() if k != "constraints"},
    }
    sys.stdout.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    sys.stdout.write(f"wrote {args.out} and {args.svg}\n")


if __name__ == "__main__":
    main()
