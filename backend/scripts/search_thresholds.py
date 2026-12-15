"""Threshold search for a candidate serving model (M16, ADR-054 section 1).

    uv run --group ml python scripts/search_thresholds.py

The ADR-048 search, unchanged, applied to ``lgbm-v3``: thresholds searched on the last 9
days of seeds 10-11 and judged on seed 7's last 9 days, raw scores. The decline limit is
the legitimate decline rate of the serving system (rules 1.1 + lr-v2 + thresholds 1.1) on
the same rows; at most 2% of legitimate payments may be flagged.

Gate 1 of the promotion passes if the candidate, with the thresholds chosen here, flags
more fraud amount on the judging window than the serving system, within both constraints.
The searched thresholds are chosen only if they beat the candidate with thresholds 1.1.
Writes ``evals/results/m16-thresholds-v3.json``. Deterministic.

``--rule precision`` runs the second protocol of gate 1 (ADR-054 section 1, fixed after the
first failed): the decline constraint becomes precision at decline (frauds declined / all
declined) at least the serving system's on the same rows; everything else is unchanged.
Writes ``evals/results/m16-thresholds-v3-precision.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np

from ledgerguard.infrastructure.risk_assets import load_any_model_file, load_policy, load_rules
from ledgerguard.risk.dataset import LabelledRow, build_rows
from ledgerguard.risk.tree_model import ScoringModel
from ledgerguard.synthetic import SyntheticConfig, generate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate_models import (  # type: ignore[import-not-found]  # noqa: E402
    JUDGE_SEED,
    REVIEW_CAPACITY,
    TEST_DAYS,
    TUNE_SEEDS,
    _decide,
    _outcome,
    _search,
)

Array = np.ndarray[Any, Any]
RULES = "1.1"
SERVING_MODEL = "lr-v2.json"
SERVING_POLICY = "1.1"
CANDIDATE_MODEL = "lgbm-v3.json"


def _parts(rows: list[LabelledRow]) -> dict[str, Array]:
    """Per row: what the policy needs from the rules, plus the label and the amount."""
    rules = load_rules(ROOT, RULES)
    soft_w, soft, hard = [], [], []
    for r in rows:
        hits = rules.evaluate(r.features)
        soft_w.append(sum(h.weight for h in hits if h.severity == "soft"))
        soft.append(any(h.severity == "soft" for h in hits))
        hard.append(any(h.severity == "hard" for h in hits))
    return {
        "soft_weight": np.array(soft_w),
        "soft": np.array(soft),
        "hard": np.array(hard),
        "fraud": np.array([r.is_fraud for r in rows]),
        "amount": np.array([r.amount_minor for r in rows], dtype=np.float64),
    }


def _scores(model: ScoringModel, rows: list[LabelledRow]) -> Array:
    return np.array([model.score(r.features) for r in rows])


def _precision_at_decline(parts: dict[str, Array], decisions: Array) -> float:
    declined = decisions == 2
    return float((declined & parts["fraud"]).sum() / declined.sum()) if declined.any() else 0.0


def _decline_ok(parts: dict[str, Array], decisions: Array, limit: float, rule: str) -> bool:
    """Gate 1: legitimate decline share <= limit. Second protocol: precision at decline >= limit."""
    if rule == "precision":
        return bool((decisions == 2).any()) and _precision_at_decline(parts, decisions) >= limit
    return bool((decisions == 2)[~parts["fraud"]].mean() <= limit)


def _judged(
    parts: dict[str, Array], decisions: Array, decline_limit: float, rule: str = "legit_share"
) -> dict[str, Any]:
    legit, fraud = ~parts["fraud"], parts["fraud"]
    return {
        **_outcome(parts, decisions),
        "fraud_amount_flagged": float(parts["amount"][(decisions > 0) & fraud].sum()),
        "legit_declined": int(((decisions == 2) & legit).sum()),
        "precision_at_decline": round(_precision_at_decline(parts, decisions), 5),
        "within_constraints": bool(
            (decisions > 0)[legit].mean() <= REVIEW_CAPACITY
            and _decline_ok(parts, decisions, decline_limit, rule)
        ),
    }


def _search_precision(
    parts: dict[str, Array], model: Array, min_precision: float
) -> tuple[float, float] | None:
    """evaluate_models._search with the decline constraint swapped for precision at decline.

    Same grid and same ranking keys (ADR-048); None if no pair meets both constraints.
    """
    legit, fraud = ~parts["fraud"], parts["fraud"]
    best: tuple[float, ...] | None = None
    grid = np.round(np.arange(0.05, 1.0, 0.025), 3)
    for review in grid:
        for decline in grid[grid > review]:
            d = _decide(parts, model, float(review), float(decline))
            flagged, declined = d > 0, d == 2
            if flagged[legit].mean() > REVIEW_CAPACITY:
                continue
            if not _decline_ok(parts, d, min_precision, "precision"):
                continue
            key = (
                float(parts["amount"][flagged & fraud].sum()),
                -float(flagged[legit].mean()),
                float(parts["amount"][declined & fraud].sum()),
                -float(declined[legit].mean()),
            )
            if best is None or key > best[:4]:
                best = (*key, float(review), float(decline))
    return None if best is None else (best[4], best[5])


def search(rule: str = "legit_share") -> dict[str, Any]:
    cutoff = SyntheticConfig().end - timedelta(days=TEST_DAYS)

    def window(seeds: tuple[int, ...]) -> list[LabelledRow]:
        return [
            r
            for s in seeds
            for r in build_rows(generate(SyntheticConfig(seed=s, devices=True)))
            if r.created_at >= cutoff
        ]

    serving = load_any_model_file(ROOT / "models" / SERVING_MODEL)
    candidate = load_any_model_file(ROOT / "models" / CANDIDATE_MODEL)
    current = load_policy(ROOT, SERVING_POLICY)
    tune_rows, judge_rows = window(TUNE_SEEDS), window((JUDGE_SEED,))
    tune, judge = _parts(tune_rows), _parts(judge_rows)

    def serve(parts: dict[str, Array], rows: list[LabelledRow]) -> Array:
        return np.asarray(
            _decide(
                parts, _scores(serving, rows), current.review_threshold, current.decline_threshold
            )
        )

    tune_serving, judge_serving = serve(tune, tune_rows), serve(judge, judge_rows)
    if rule == "precision":
        tune_limit = _precision_at_decline(tune, tune_serving)
        judge_limit = _precision_at_decline(judge, judge_serving)
    else:
        tune_limit = float((tune_serving == 2)[~tune["fraud"]].mean())
        judge_limit = float((judge_serving == 2)[~judge["fraud"]].mean())

    cand_tune, cand_judge = _scores(candidate, tune_rows), _scores(candidate, judge_rows)
    found: tuple[float, float] | None
    if rule == "precision":
        found = _search_precision(tune, cand_tune, tune_limit)
    else:
        try:
            found = _search(tune, cand_tune, tune_limit)
        except AssertionError:
            # No pair on the grid meets both constraints on the search set. Recorded as the
            # result: the candidate is then judged with the serving thresholds only.
            found = None
    on_judge = {
        "serving": _judged(judge, judge_serving, judge_limit, rule),
        "candidate_current_thresholds": _judged(
            judge,
            _decide(judge, cand_judge, current.review_threshold, current.decline_threshold),
            judge_limit,
            rule,
        ),
    }
    kept = on_judge["candidate_current_thresholds"]
    use_searched = False
    if found is not None:
        searched = _judged(judge, _decide(judge, cand_judge, *found), judge_limit, rule)
        on_judge["candidate_searched_thresholds"] = searched
        use_searched = searched["within_constraints"] and (
            not kept["within_constraints"]
            or searched["fraud_amount_flagged"] > kept["fraud_amount_flagged"]
        )
    chosen = on_judge["candidate_searched_thresholds"] if use_searched else kept
    tune_current = _decide(tune, cand_tune, current.review_threshold, current.decline_threshold)
    return {
        "protocol": (
            "ADR-054 section 1, gate 1 second protocol: precision at decline (fixed 2026-12-14,"
            " after gate 1 failed)"
            if rule == "precision"
            else "ADR-054 section 1 (ADR-048 search, fixed 2026-12-14)"
        ),
        "rules": RULES,
        "serving": {"model": serving.version, "thresholds": current.version},
        "candidate": candidate.version,
        "constraints": {
            "legit_flagged_share_max": REVIEW_CAPACITY,
            (
                "precision_at_decline_min_on_tune"
                if rule == "precision"
                else "legit_declined_share_max_on_tune"
            ): round(tune_limit, 5),
            (
                "precision_at_decline_min_on_judge"
                if rule == "precision"
                else "legit_declined_share_max_on_judge"
            ): round(judge_limit, 5),
        },
        "searched": (
            {
                "review_threshold": found[0],
                "decline_threshold": found[1],
                "on_tune": _outcome(tune, _decide(tune, cand_tune, *found)),
            }
            if found is not None
            else "no threshold pair on the grid meets both constraints on the search set"
        ),
        "on_tune": {
            "serving": _judged(tune, tune_serving, tune_limit, rule),
            "candidate_current_thresholds": _judged(tune, tune_current, tune_limit, rule),
        },
        "on_judge": on_judge,
        "decision": {
            "thresholds": "searched" if use_searched else f"kept {current.version}",
            "review_threshold": found[0] if use_searched and found else current.review_threshold,
            "decline_threshold": found[1] if use_searched and found else current.decline_threshold,
            "gate_1_passed": bool(
                chosen["within_constraints"]
                and chosen["fraud_amount_flagged"] > on_judge["serving"]["fraud_amount_flagged"]
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rule", choices=("legit_share", "precision"), default="legit_share")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    suffix = "-precision" if args.rule == "precision" else ""
    out: Path = args.out or ROOT / "evals" / "results" / f"m16-thresholds-v3{suffix}.json"
    report = search(args.rule)
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    sys.stdout.write(f"wrote {out}\n")


if __name__ == "__main__":
    main()
