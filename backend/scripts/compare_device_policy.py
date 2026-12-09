"""Compare the full decision policy before and after M11 on the same held-out rows.

    uv run --directory backend python scripts/compare_device_policy.py

Old: rules@1.0 + lr-v1. New: rules@1.1 + lr-v2. Rows: the device-enabled synthetic
data (seed 7), last 9 days, split into payments with and without a device_id. Pure
Python (the models are JSON), so it runs on any machine. MODEL_CARD.md quotes it.
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

from ledgerguard.infrastructure.risk_assets import load_model_file, load_policy, load_rules
from ledgerguard.risk.dataset import LabelledRow, build_rows
from ledgerguard.risk.engine import RiskEngine
from ledgerguard.synthetic import SyntheticConfig, generate

ROOT = Path(__file__).resolve().parents[1]
TEST_DAYS = 9  # same split as train_model.py


def _counts(engine: RiskEngine, rows: list[LabelledRow]) -> dict[str, int]:
    decisions = [(r.is_fraud, engine.evaluate(r.features).decision.value) for r in rows]
    return {
        "legit": sum(1 for f, _ in decisions if not f),
        "legit_flagged": sum(1 for f, d in decisions if not f and d != "approve"),
        "fraud": sum(1 for f, _ in decisions if f),
        "fraud_flagged": sum(1 for f, d in decisions if f and d != "approve"),
        "fraud_declined": sum(1 for f, d in decisions if f and d == "decline"),
    }


def main() -> None:
    config = SyntheticConfig(seed=7, devices=True)
    cutoff = config.end - timedelta(days=TEST_DAYS)
    test = [r for r in build_rows(generate(config)) if r.created_at >= cutoff]
    policy = load_policy(ROOT, "1.0")
    engines = {
        "old": RiskEngine(
            rules=load_rules(ROOT, "1.0"),
            model=load_model_file(ROOT / "models" / "lr-v1.json"),
            policy=policy,
        ),
        "new": RiskEngine(
            rules=load_rules(ROOT, "1.1"),
            model=load_model_file(ROOT / "models" / "lr-v2.json"),
            policy=policy,
        ),
    }
    slices = {
        "all": test,
        "with_device": [r for r in test if r.features["has_device"] == 1],
        "without_device": [r for r in test if r.features["has_device"] == 0],
    }
    # Why SHARED_DEVICE starts at 4 (ADR-047): how often legitimate payments with a device
    # see 1, 2, 3 or 4+ customers on it.
    legit_device = [r for r in slices["with_device"] if not r.is_fraud]
    shares = {
        f">={n}": round(
            sum(r.features["device_customers_30d"] >= n for r in legit_device) / len(legit_device),
            4,
        )
        for n in (2, 3, 4)
    }
    report = {
        "versions": {name: e.policy_version for name, e in engines.items()},
        "legit_with_device_customers_share": shares,
        "slices": {
            s: {name: _counts(e, rows) for name, e in engines.items()} for s, rows in slices.items()
        },
    }
    sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
