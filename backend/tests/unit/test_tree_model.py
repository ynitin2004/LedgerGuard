"""Pure-Python tree scoring (M12, ADR-048): artifact validation and the LightGBM export.

Parity against LightGBM itself is in test_challenger_training.py (ML container / CI).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ledgerguard.risk.features import FEATURE_NAMES
from ledgerguard.risk.model import LogisticModel
from ledgerguard.risk.tree_model import Tree, TreeEnsembleModel, parse_model, tree_from_lightgbm

ROOT = Path(__file__).resolve().parents[2]

# x[0] <= 2.5 ? (x[1] <= 0.5 ? -1.0 : 0.5) : 2.0
STUMP = Tree(
    feature=(0, 1, -1, -1, -1),
    threshold=(2.5, 0.5, 0.0, 0.0, 0.0),
    left=(1, 2, -1, -1, -1),
    right=(4, 3, -1, -1, -1),
    value=(0.0, 0.0, -1.0, 0.5, 2.0),
)


def _model(*trees: Tree) -> TreeEnsembleModel:
    return TreeEnsembleModel(
        version="v9", algo="lightgbm", features=("velocity_5m", "has_device"), trees=trees
    )


def _features(velocity: float, device: float) -> dict[str, float]:
    return {**dict.fromkeys(FEATURE_NAMES, 0.0), "velocity_5m": velocity, "has_device": device}


@pytest.mark.parametrize(
    ("x", "expected"),
    [([2.5, 0.5], -1.0), ([2.5, 0.6], 0.5), ([2.6, 0.0], 2.0), ([-1.0, 9.0], 0.5)],
)
def test_leaf_goes_left_on_less_or_equal(x: list[float], expected: float) -> None:
    assert STUMP.leaf(x) == expected


def test_probability_is_the_sigmoid_of_the_summed_leaves() -> None:
    model = _model(STUMP, STUMP)
    assert model.probability(_features(3.0, 0.0)) == pytest.approx(1 / (1 + math.exp(-4.0)))
    assert model.probability(_features(1.0, 0.0)) == pytest.approx(1 / (1 + math.exp(2.0)))
    assert 0.0 <= model.score(_features(1.0, 0.0)) <= 1.0


@pytest.mark.parametrize(
    "bad",
    [
        {"feature": (), "threshold": (), "left": (), "right": (), "value": ()},
        {"feature": (0, -1), "threshold": (1.0,), "left": (1, -1), "right": (1, -1),
         "value": (0.0, 1.0)},
        # A child before its parent could make scoring loop forever.
        {"feature": (0, 0, -1), "threshold": (1.0, 1.0, 0.0), "left": (1, 0, -1),
         "right": (2, 2, -1), "value": (0.0, 0.0, 1.0)},
        {"feature": (0, -1), "threshold": (1.0, 0.0), "left": (5, -1), "right": (1, -1),
         "value": (0.0, 1.0)},
    ],
)  # fmt: skip
def test_malformed_trees_are_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Tree.model_validate(bad)


def test_model_refuses_unknown_features_and_out_of_range_splits() -> None:
    with pytest.raises(ValidationError, match="unknown features"):
        TreeEnsembleModel(version="v9", algo="lightgbm", features=("nope",), trees=(STUMP,))
    with pytest.raises(ValidationError, match="does not have"):
        TreeEnsembleModel(version="v9", algo="lightgbm", features=("velocity_5m",), trees=(STUMP,))
    with pytest.raises(ValidationError):
        TreeEnsembleModel(version="v9", algo="lightgbm", features=("velocity_5m",), trees=())


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_non_finite_features_are_refused(bad: float) -> None:
    # LightGBM routes NaN as 0 here; refusing beats scoring differently.
    with pytest.raises(ValueError, match="finite"):
        _model(STUMP).probability(_features(bad, 0.0))


def _leaf(v: float) -> dict[str, Any]:
    return {"leaf_index": 0, "leaf_value": v}


def _split(f: int, t: float, left: dict[str, Any], right: dict[str, Any], **kw: Any) -> Any:
    return {
        "split_feature": f,
        "threshold": t,
        "decision_type": kw.get("decision_type", "<="),
        "missing_type": kw.get("missing_type", "None"),
        "left_child": left,
        "right_child": right,
    }


def test_lightgbm_structure_flattens_in_pre_order() -> None:
    structure = _split(0, 2.5, _split(1, 0.5, _leaf(-1.0), _leaf(0.5)), _leaf(2.0))
    assert tree_from_lightgbm(structure) == STUMP
    assert tree_from_lightgbm(_leaf(0.25)).value == (0.25,)  # a single-leaf tree


@pytest.mark.parametrize(
    "kw", [{"decision_type": "=="}, {"missing_type": "Zero"}], ids=["categorical", "zero-missing"]
)
def test_lightgbm_splits_we_cannot_score_exactly_are_refused(kw: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="unsupported"):
        tree_from_lightgbm(_split(0, 1.0, _leaf(0.0), _leaf(1.0), **kw))


def test_linear_tree_leaves_are_refused() -> None:
    linear = {"leaf_index": 0, "leaf_value": 0.1, "leaf_coeff": [0.5], "leaf_features": [0]}
    with pytest.raises(ValueError, match="linear"):
        tree_from_lightgbm(_split(0, 1.0, linear, _leaf(1.0)))


def test_parse_model_picks_the_class_by_algo() -> None:
    lr = json.loads((ROOT / "models" / "lr-v2.json").read_text(encoding="utf-8"))
    tree = json.loads((ROOT / "models" / "lgbm-v3.json").read_text(encoding="utf-8"))
    assert isinstance(parse_model(lr), LogisticModel)
    challenger = parse_model(tree)
    assert isinstance(challenger, TreeEnsembleModel)
    assert challenger.version == "v3"
    assert len(challenger.trees) == tree["metrics"]["trees"]
    assert 0.0 <= challenger.score(dict.fromkeys(FEATURE_NAMES, 0.0)) <= 1.0
