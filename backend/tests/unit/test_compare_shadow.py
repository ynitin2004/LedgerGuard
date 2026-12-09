"""The shadow comparison's pure-Python metrics equal scikit-learn's and SciPy's (M12)."""

from __future__ import annotations

import importlib.util
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "compare_shadow", ROOT / "scripts" / "compare_shadow.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _data() -> tuple[list[bool], list[float], list[float]]:
    rng = random.Random(1)  # noqa: S311 - test data, not cryptography
    y = [rng.random() < 0.1 for _ in range(500)]
    p = [round(rng.random() * (2 if label else 1), 2) for label in y]  # many ties
    q = [round(x + rng.random() * 0.3, 2) for x in p]
    return y, p, q


def test_hand_checked_values() -> None:
    m = _module()
    assert m.average_precision([True, False, True], [0.9, 0.8, 0.1]) == pytest.approx(5 / 6)
    assert m.roc_auc([True, False, True, False], [0.9, 0.2, 0.5, 0.5]) == pytest.approx(0.875)
    assert m.spearman([1, 2, 3], [10, 20, 30]) == pytest.approx(1.0)
    assert m.percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert m.percentile([0, 10], 0.93) == pytest.approx(9.3)


def _ml_available() -> bool:
    probe = subprocess.run(
        [sys.executable, "-c", "import sklearn, scipy"], capture_output=True, check=False
    )
    return probe.returncode == 0


@pytest.mark.skipif(not _ml_available(), reason="scikit-learn/scipy cannot load")
def test_matches_sklearn_and_scipy_with_ties() -> None:
    from scipy.stats import spearmanr  # type: ignore[import-untyped]
    from sklearn.metrics import average_precision_score, roc_auc_score

    m = _module()
    y, p, q = _data()
    assert m.average_precision(y, p) == pytest.approx(average_precision_score(y, p), abs=1e-12)
    assert m.roc_auc(y, p) == pytest.approx(roc_auc_score(y, p), abs=1e-12)
    assert m.spearman(p, q) == pytest.approx(spearmanr(p, q).statistic, abs=1e-12)
