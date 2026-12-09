"""Gradient-boosted tree scoring from a JSON artifact (M12, ADR-048; no numpy, no pickle).

The challenger is trained with LightGBM in the ML container (scripts/train_challenger.py)
and exported to this format: per tree, flat arrays where node ``i`` is a leaf when
``feature[i] == -1`` (its value is ``value[i]``) and otherwise sends a row left when
``x[feature[i]] <= threshold[i]``. The probability is the sigmoid of the summed leaf
values (LightGBM's binary objective). A CI test checks this against LightGBM's
``predict_proba``.

Only for **shadow scoring**: the registry refuses to activate a tree model for real
decisions, which would need its own ADR (ADR-048).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ledgerguard.risk.features import FEATURE_NAMES
from ledgerguard.risk.model import LogisticModel
from ledgerguard.risk.policy import SCORE_DECIMALS


class Tree(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    feature: tuple[int, ...]
    threshold: tuple[float, ...]
    left: tuple[int, ...]
    right: tuple[int, ...]
    value: tuple[float, ...]

    @model_validator(mode="after")
    def _check(self) -> Tree:
        n = len(self.feature)
        if not n or not (
            len(self.threshold) == len(self.left) == len(self.right) == len(self.value) == n
        ):
            raise ValueError("tree arrays must be non-empty and aligned")
        for i, f in enumerate(self.feature):
            if f >= 0 and not (i < self.left[i] < n and i < self.right[i] < n):
                # Children always come after their parent, so scoring cannot loop.
                raise ValueError(f"node {i}: children must follow the node")
        return self

    def leaf(self, x: list[float]) -> float:
        i = 0
        while (f := self.feature[i]) >= 0:
            i = self.left[i] if x[f] <= self.threshold[i] else self.right[i]
        return self.value[i]


class TreeEnsembleModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str = Field(pattern=r"^v\d+$")
    algo: Literal["lightgbm"]
    features: tuple[str, ...]
    trees: tuple[Tree, ...]
    metrics: dict[str, Any] = Field(default_factory=dict)
    training: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> TreeEnsembleModel:
        if not self.features or not self.trees:
            raise ValueError("a tree model needs features and trees")
        unknown = set(self.features) - set(FEATURE_NAMES)
        if unknown:
            raise ValueError(f"unknown features: {sorted(unknown)}")
        n = len(self.features)
        if any(f >= n for t in self.trees for f in t.feature):
            raise ValueError("a split refers to a feature the model does not have")
        return self

    def probability(self, features: Mapping[str, float]) -> float:
        x = [float(features[f]) for f in self.features]
        if not all(map(math.isfinite, x)):
            # LightGBM would route NaN as 0 (missing_type None); features are never NaN,
            # so refuse rather than silently score differently.
            raise ValueError("tree models need finite features")
        raw = math.fsum(t.leaf(x) for t in self.trees)
        if raw >= 0:
            return 1.0 / (1.0 + math.exp(-raw))
        ez = math.exp(raw)
        return ez / (1.0 + ez)

    def score(self, features: Mapping[str, float]) -> float:
        return round(self.probability(features), SCORE_DECIMALS)

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


def tree_from_lightgbm(structure: dict[str, Any]) -> Tree:
    """Flatten one ``tree_structure`` from LightGBM's ``dump_model()`` (pre-order)."""
    feature: list[int] = []
    threshold: list[float] = []
    left: list[int] = []
    right: list[int] = []
    value: list[float] = []

    def visit(node: dict[str, Any]) -> int:
        i = len(feature)
        feature.append(-1)
        threshold.append(0.0)
        left.append(-1)
        right.append(-1)
        value.append(0.0)
        if "leaf_coeff" in node:
            raise ValueError("linear trees are not supported")
        if "leaf_value" in node:
            value[i] = float(node["leaf_value"])
            return i
        if node.get("decision_type") != "<=":
            raise ValueError(f"unsupported decision_type {node.get('decision_type')!r}")
        if node.get("missing_type") not in ("None", "NaN"):
            # Features are never missing (compute_features always sets every key); a
            # zero-as-missing split would route zeros differently, so refuse it.
            raise ValueError(f"unsupported missing_type {node.get('missing_type')!r}")
        feature[i] = int(node["split_feature"])
        threshold[i] = float(node["threshold"])
        left[i] = visit(node["left_child"])
        right[i] = visit(node["right_child"])
        return i

    visit(structure)
    return Tree(
        feature=tuple(feature),
        threshold=tuple(threshold),
        left=tuple(left),
        right=tuple(right),
        value=tuple(value),
    )


ScoringModel = LogisticModel | TreeEnsembleModel


def parse_model(artifact: Mapping[str, Any]) -> ScoringModel:
    """The model class for a registry artifact, chosen by its ``algo``."""
    if artifact.get("algo") == "lightgbm":
        return TreeEnsembleModel.model_validate(artifact)
    return LogisticModel.model_validate(artifact)
