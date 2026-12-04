"""95 % bootstrap intervals for retrieval and faithfulness results (M8.1, ADR-044).

    uv run python scripts/bootstrap_intervals.py \\
        evals/results/m8-on-v2.json evals/results/m81-final-v2.json \\
        evals/results/m81-faithfulness-v1-dev.json evals/results/m81-final-faithfulness-v2.json \\
        --out evals/results/m81-intervals.json

Resamples questions with replacement (percentile method, seeded). Retrieval reports
(``eval_rag.py``) give recall@k, hit@k and MRR per configuration. Faithfulness reports
(``eval_faithfulness.py``) give claim-level faithfulness per arm, resampling whole answers
so claims from one answer stay together.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any


def interval[T](
    items: Sequence[T], stat: Callable[[Sequence[T]], float], *, n: int, seed: int
) -> list[float]:
    rng = random.Random(seed)  # noqa: S311 - reproducible resampling, not security
    values = sorted(stat(rng.choices(items, k=len(items))) for _ in range(n))
    return [round(values[int(0.025 * n)], 4), round(values[int(0.975 * n) - 1], 4)]


def _mean(key: str) -> Callable[[Sequence[dict[str, Any]]], float]:
    return lambda qs: sum(float(q[key]) for q in qs) / len(qs)


def _hit(qs: Sequence[dict[str, Any]]) -> float:
    return sum(1 for q in qs if q["recall"] > 0) / len(qs)


def _faithfulness(answers: Sequence[dict[str, Any]]) -> float:
    claims = sum(len(a["details"]) for a in answers)
    supported = sum(1 for a in answers for d in a["details"] if d["supported"])
    return supported / claims if claims else 1.0


def summarise(path: Path, n: int, seed: int) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    if "configs" in data:
        for config in data["configs"]:
            qs = config["questions"]
            out[config["config"]] = {
                "questions": len(qs),
                "recall": interval(qs, _mean("recall"), n=n, seed=seed),
                "hit": interval(qs, _hit, n=n, seed=seed),
                "mrr": interval(qs, _mean("rr"), n=n, seed=seed),
            }
    else:
        for arm in data["arms"]:
            answers = arm["per_question"]
            out[arm["arm"]] = {
                "answers": len(answers),
                "faithfulness": interval(answers, _faithfulness, n=n, seed=seed),
            }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--resamples", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=44)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = {
        "method": "percentile bootstrap over questions, 95 %",
        "resamples": args.resamples,
        "seed": args.seed,
        "reports": {p.name: summarise(p, args.resamples, args.seed) for p in args.reports},
    }
    text = json.dumps(result, indent=2) + "\n"
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
