"""The committed model artifact is reproducible and the API's scoring matches scikit-learn.

Needs numpy/scikit-learn. They cannot load on the primary Windows dev PC (Application
Control, ADR-021), so this module is skipped there and runs in CI (Linux).
"""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _ml_available() -> bool:
    # Probe in a subprocess: a failed in-process `import numpy` (Windows Application Control,
    # ADR-021) leaves a half-imported numpy in sys.modules, which makes Hypothesis try to
    # use numpy's RNG and breaks every property test in the same run.
    probe = subprocess.run(
        [sys.executable, "-c", "import numpy, sklearn"], capture_output=True, check=False
    )
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _ml_available(), reason="numpy/scikit-learn cannot load here")


def _train_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "train_model", ROOT / "scripts" / "train_model.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["train_model"] = module
    spec.loader.exec_module(module)
    return module


def test_retraining_reproduces_the_committed_artifact() -> None:
    committed = json.loads((ROOT / "models" / "lr-v1.json").read_text(encoding="utf-8"))
    fresh = _train_module().train(
        seed=committed["training"]["seed"], rules_version="1.0", policy_version="1.0"
    )
    assert fresh["features"] == committed["features"]
    for key in ("means", "scales", "coefficients"):
        for a, b in zip(fresh[key], committed[key], strict=True):
            assert math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9), key
    assert math.isclose(fresh["intercept"], committed["intercept"], rel_tol=1e-6)
    # MODEL_CARD.md quotes these numbers: they must be what the script produces.
    assert fresh["metrics"]["model"] == committed["metrics"]["model"]
    assert fresh["metrics"]["policy"] == committed["metrics"]["policy"]
    assert fresh["metrics"]["parity_max_abs_diff"] < 1e-12


def test_retraining_reproduces_lr_v2_and_its_comparison() -> None:
    # M11: lr-v2 = lr-v1's features + the device family, on device-enabled synthetic
    # data; adopted only because the paired comparison clears ADR-005's 0.05 margin.
    committed = json.loads((ROOT / "models" / "lr-v2.json").read_text(encoding="utf-8"))
    fresh = _train_module().train(
        seed=committed["training"]["seed"],
        rules_version="1.1",
        policy_version="1.0",
        model_version="v2",
    )
    assert fresh["features"] == committed["features"]
    for key in ("means", "scales", "coefficients"):
        for a, b in zip(fresh[key], committed[key], strict=True):
            assert math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9), key
    assert math.isclose(fresh["intercept"], committed["intercept"], rel_tol=1e-6)
    # Every metric MODEL_CARD.md quotes, the gradient-boosting score included.
    for key, value in committed["metrics"].items():
        if key != "parity_max_abs_diff":
            assert fresh["metrics"][key] == value, key
    assert fresh["metrics"]["parity_max_abs_diff"] < 1e-12
    assert committed["metrics"]["comparison"]["device_features_adopted"] is True
