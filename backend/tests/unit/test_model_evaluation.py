"""M12 evaluation script (ADR-048): its split and its vectorised policy are correct.

Needs numpy/scikit-learn/lightgbm, so it is skipped wherever they cannot load (the
primary Windows dev PC blocked them, ADR-021); runs in CI (Linux) and the ML container.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from ledgerguard.infrastructure.risk_assets import load_model_file, load_policy, load_rules
from ledgerguard.risk.dataset import build_rows
from ledgerguard.risk.engine import RiskEngine
from ledgerguard.synthetic import SyntheticConfig, generate

ROOT = Path(__file__).resolve().parents[2]


def _ml_available() -> bool:
    # Subprocess probe, as in test_model_training.py (a failed in-process numpy import
    # breaks Hypothesis for the rest of the run).
    probe = subprocess.run(
        [sys.executable, "-c", "import numpy, sklearn, lightgbm"], capture_output=True, check=False
    )
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _ml_available(), reason="numpy/sklearn/lightgbm cannot load")


@pytest.fixture(scope="module")
def evaluate() -> Any:
    spec = importlib.util.spec_from_file_location(
        "evaluate_models", ROOT / "scripts" / "evaluate_models.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["evaluate_models"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rows() -> Any:
    return build_rows(
        generate(SyntheticConfig(customers=400, days=20, devices=True, device_rings=8))
    )


def test_rings_and_customers_never_straddle_the_disjoint_split(evaluate: Any, rows: Any) -> None:
    train, test = evaluate._splits(7, rows)["customer_disjoint"]
    train_groups = {evaluate._group(r) for r in train}
    test_groups = {evaluate._group(r) for r in test}
    assert train_groups.isdisjoint(test_groups)
    assert any(g.startswith("ring:") for g in train_groups | test_groups)
    # Every member of a ring maps to the ring's group, never to its own customer group.
    ring_rows = [r for r in rows if r.pattern == "device_ring"]
    assert ring_rows
    assert all(evaluate._group(r) == f"ring:{r.device_id}" for r in ring_rows)


@pytest.mark.parametrize(("review", "decline"), [(0.30, 0.80), (0.125, 0.80), (0.05, 0.5)])
def test_the_vectorised_policy_matches_policy_decide(
    evaluate: Any, rows: Any, review: float, decline: float
) -> None:
    engine = RiskEngine(
        rules=load_rules(ROOT, "1.1"),
        model=load_model_file(ROOT / "models" / "lr-v2.json"),
        policy=load_policy(ROOT, "1.0").model_copy(
            update={"review_threshold": review, "decline_threshold": decline}
        ),
    )
    parts = evaluate._engine_parts(rows)
    vectorised = evaluate._decide(parts, parts["model"], review, decline)
    codes = {"approve": 0, "review": 1, "decline": 2}
    expected = [codes[engine.evaluate(r.features).decision.value] for r in rows]
    assert vectorised.tolist() == expected
