"""The committed LightGBM challenger (models/lgbm-v3.json) is what the script produces.

Needs numpy/scikit-learn/lightgbm: skipped wherever they cannot load (the primary Windows
dev PC blocked them, ADR-021); runs in CI (Linux) and the ML container.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _ml_available() -> bool:
    # Subprocess probe, as in test_model_training.py.
    probe = subprocess.run(
        [sys.executable, "-c", "import numpy, sklearn, lightgbm"], capture_output=True, check=False
    )
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _ml_available(), reason="numpy/sklearn/lightgbm cannot load")


def _module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "train_challenger", ROOT / "scripts" / "train_challenger.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["train_challenger"] = module
    spec.loader.exec_module(module)
    return module


def test_retraining_reproduces_lgbm_v3_and_matches_lightgbm() -> None:
    committed = json.loads((ROOT / "models" / "lgbm-v3.json").read_text(encoding="utf-8"))
    fresh = _module().train(seed=committed["training"]["seed"], model_version="v3")
    # Same trees, bit for bit (deterministic=True, force_row_wise=True, n_jobs=1).
    assert fresh["features"] == committed["features"]
    assert fresh["trees"] == committed["trees"]
    for key, value in committed["metrics"].items():
        if key != "parity_max_abs_diff":
            assert fresh["metrics"][key] == value, key
    # The pure-Python scorer agrees with LightGBM's predict_proba on every held-out row.
    assert fresh["metrics"]["parity_max_abs_diff"] < 1e-12
