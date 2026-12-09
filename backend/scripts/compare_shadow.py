"""Shadow vs active model on live decisions (M12, ADR-048). Pure Python.

    uv run python scripts/compare_shadow.py --labels evals/results/m12-shadow-labels.jsonl \
        --out evals/results/m12-shadow-live.json

Reads every labelled transaction's decision (active model score, stored snapshot) and the
shadow model's score from ``shadow_scores``, then reports, on the same decisions:
- PR-AUC (average precision), ROC-AUC and Brier score of both models;
- a what-if: the decisions the challenger's score would have given under the same rules
  and thresholds, against the real ones (fraud and fraud amount flagged, legitimate
  flagged and declined);
- how far the two models agree (Spearman rank correlation), by fraud pattern;
- shadow lag, decision to shadow score: p50/p93/p97/p99.
Only labelled decisions that have a shadow score count; the counts are reported.
Connects as the owner (read-only queries).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.config import get_settings
from ledgerguard.infrastructure.risk_assets import load_policy, load_rules

ROOT = Path(__file__).resolve().parents[1]
QUERY = text(
    "SELECT d.transaction_id::text, d.model_version, d.thresholds_version, d.rules_version, "
    "d.model_score, d.decision, d.feature_snapshot, d.created_at, "
    "s.model_version, s.score, s.created_at "
    "FROM risk_decisions d JOIN shadow_scores s ON s.risk_decision_id = d.id "
    "WHERE d.transaction_id = ANY(CAST(:ids AS uuid[]))"
)


def average_precision(y: Sequence[bool], p: Sequence[float]) -> float:
    """sklearn's average_precision_score (ties broken as one threshold)."""
    pairs = sorted(zip(p, y, strict=True), key=lambda t: -t[0])
    positives = sum(y)
    tp = fp = 0
    ap = prev_recall = 0.0
    i = 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            tp += pairs[j][1]
            fp += not pairs[j][1]
            j += 1
        recall = tp / positives
        ap += (recall - prev_recall) * tp / (tp + fp)
        prev_recall, i = recall, j
    return ap


def roc_auc(y: Sequence[bool], p: Sequence[float]) -> float:
    """Mann-Whitney U with average ranks for ties."""
    ranks = _ranks(p)
    pos = [r for r, label in zip(ranks, y, strict=True) if label]
    n_pos, n_neg = len(pos), len(y) - len(pos)
    return (sum(pos) - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb, strict=True))
    var = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return cov / var if var else float("nan")


def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def percentile(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _outcome(rows: list[dict[str, Any]], decision_key: str) -> dict[str, Any]:
    fraud = [r for r in rows if r["is_fraud"]]
    legit = [r for r in rows if not r["is_fraud"]]
    flagged = [r for r in fraud if r[decision_key] != "approve"]
    return {
        "fraud_flagged": len(flagged),
        "fraud_declined": sum(r[decision_key] == "decline" for r in fraud),
        "fraud_amount_flagged_share": round(
            sum(r["amount_minor"] for r in flagged) / sum(r["amount_minor"] for r in fraud), 4
        ),
        "legit_flagged_share": round(
            sum(r[decision_key] != "approve" for r in legit) / len(legit), 5
        ),
        "legit_declined_share": round(
            sum(r[decision_key] == "decline" for r in legit) / len(legit), 5
        ),
    }


def _scores(rows: list[dict[str, Any]], key: str) -> dict[str, float]:
    y = [r["is_fraud"] for r in rows]
    p = [r[key] for r in rows]
    return {
        "pr_auc": round(average_precision(y, p), 4),
        "roc_auc": round(roc_auc(y, p), 4),
        "brier": round(sum((pi - yi) ** 2 for pi, yi in zip(p, y, strict=True)) / len(y), 6),
    }


async def _load(database_url: str, ids: list[str]) -> list[tuple[Any, ...]]:
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as conn:
            return [tuple(r) for r in (await conn.execute(QUERY, {"ids": ids})).all()]
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    labels = {
        r["transaction_id"]: r
        for r in map(json.loads, args.labels.read_text(encoding="utf-8").splitlines())
    }
    raw = asyncio.run(_load(get_settings().owner_database_url, list(labels)))
    versions = {(r[1], r[3], r[2], r[8]) for r in raw}
    if len(versions) != 1:
        raise SystemExit(f"expected one model/rules/thresholds/shadow combination: {versions}")
    active, rules_v, thresholds_v, shadow = next(iter(versions))
    rules, policy = load_rules(ROOT, rules_v), load_policy(ROOT, thresholds_v)

    rows: list[dict[str, Any]] = []
    lags_ms: list[float] = []
    for txn_id, _, _, _, model_score, decision, snapshot, decided_at, _, score, scored_at in raw:
        hits = tuple(rules.evaluate(snapshot))
        shadow_score = float(score)
        what_if = policy.decide(policy.combined_score(shadow_score, hits), hits)
        rows.append(
            {
                **labels[txn_id],
                "active": float(model_score),
                "shadow": shadow_score,
                "decision": decision,
                "shadow_decision": what_if.value,
            }
        )
        lags_ms.append((scored_at - decided_at).total_seconds() * 1000)

    by_pattern: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_pattern[r["pattern"] or "legit"].append(r)
    report = {
        "data": {
            "labelled": len(labels),
            "with_shadow_score": len(rows),
            "fraud": sum(r["is_fraud"] for r in rows),
            "active_model": active,
            "shadow_model": shadow,
            "policy": f"rules@{rules_v}+thresholds@{thresholds_v}",
        },
        "scores": {"active": _scores(rows, "active"), "shadow": _scores(rows, "shadow")},
        "decisions": {
            "actual": _outcome(rows, "decision"),
            "shadow_what_if": _outcome(rows, "shadow_decision"),
            "changed": sum(r["decision"] != r["shadow_decision"] for r in rows),
        },
        "agreement": {
            "spearman_all": round(
                spearman([r["active"] for r in rows], [r["shadow"] for r in rows]), 4
            ),
            "mean_scores_by_pattern": {
                name: {
                    "n": len(group),
                    "active": round(sum(r["active"] for r in group) / len(group), 4),
                    "shadow": round(sum(r["shadow"] for r in group) / len(group), 4),
                }
                for name, group in sorted(by_pattern.items())
            },
        },
        "shadow_lag_ms": {
            f"p{int(q * 100)}": round(percentile(lags_ms, q), 1) for q in (0.5, 0.93, 0.97, 0.99)
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
