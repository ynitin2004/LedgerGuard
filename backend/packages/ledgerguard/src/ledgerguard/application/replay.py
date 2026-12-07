"""Decision replay: recompute a stored decision from its feature snapshot and versions.

Plan s.7 acceptance: replaying a stored ``feature_snapshot`` through the same rules,
model and thresholds versions must reproduce the decision exactly.

Analyst overrides (M5) are rows too, but not engine output: they copy the engine row's
snapshot, versions and score and record the analyst's decision. They are checked against
the engine decision they override instead of being replayed (M9.1).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from ledgerguard.application.ports import StoredRiskDecision
from ledgerguard.risk.engine import RiskEngine

OVERRIDE_SUFFIX = "+analyst_override"
OVERRIDE_REASON = "ANALYST_OVERRIDE"


@dataclass(frozen=True, slots=True)
class ReplayResult:
    decision_id: str
    matches: bool
    differences: dict[str, tuple[object, object]]  # field -> (stored, recomputed / expected)
    kind: Literal["engine", "override"] = "engine"


def is_override(stored: StoredRiskDecision) -> bool:
    return stored.policy_version.endswith(OVERRIDE_SUFFIX)


def replay(stored: StoredRiskDecision, engine: RiskEngine) -> ReplayResult:
    if (engine.rules.version, engine.model.version, engine.policy.version) != (
        stored.rules_version,
        stored.model_version,
        stored.thresholds_version,
    ):
        raise ValueError("engine versions differ from the stored decision's versions")
    outcome = engine.evaluate(stored.feature_snapshot)
    pairs: dict[str, tuple[object, object]] = {
        "decision": (stored.decision, outcome.decision.value),
        "score": (stored.score, Decimal(str(outcome.score)).quantize(Decimal("0.00001"))),
        "model_score": (
            stored.model_score,
            Decimal(str(outcome.model_score)).quantize(Decimal("0.00001")),
        ),
        "reason_codes": (stored.reason_codes, outcome.reason_codes),
        "policy_version": (stored.policy_version, outcome.policy_version),
    }
    differences = {k: v for k, v in pairs.items() if v[0] != v[1]}
    return ReplayResult(str(stored.id), not differences, differences)


def check_override(
    override: StoredRiskDecision, siblings: list[StoredRiskDecision]
) -> ReplayResult:
    """An override must point at an engine decision of the same transaction and copy it
    unchanged except for the decision, the policy-version suffix and the reason marker."""
    refs = [r.split(":") for r in override.evidence_refs if r.startswith("override:")]
    original_id = refs[0][1] if len(refs) == 1 and len(refs[0]) >= 3 else None
    original = next(
        (
            s
            for s in siblings
            if str(s.id) == original_id
            and not is_override(s)
            and s.transaction_id == override.transaction_id
        ),
        None,
    )
    if original is None:
        return ReplayResult(
            str(override.id), False, {"original": (original_id, None)}, kind="override"
        )
    pairs: dict[str, tuple[object, object]] = {
        "rules_version": (override.rules_version, original.rules_version),
        "model_version": (override.model_version, original.model_version),
        "thresholds_version": (override.thresholds_version, original.thresholds_version),
        "policy_version": (override.policy_version, original.policy_version + OVERRIDE_SUFFIX),
        "score": (override.score, original.score),
        "model_score": (override.model_score, original.model_score),
        "feature_snapshot": (override.feature_snapshot, original.feature_snapshot),
        "reason_codes": (override.reason_codes, [*original.reason_codes, OVERRIDE_REASON]),
        "decision": (
            override.decision,
            override.decision if override.decision in ("approve", "decline") else "approve|decline",
        ),
    }
    differences = {k: v for k, v in pairs.items() if v[0] != v[1]}
    return ReplayResult(str(override.id), not differences, differences, kind="override")


def verify_transaction(
    decisions: list[StoredRiskDecision],
    engine_for: Callable[[StoredRiskDecision], RiskEngine],
) -> list[ReplayResult]:
    """Every decision row of one transaction: engine rows replayed, overrides checked."""
    return [
        check_override(d, decisions) if is_override(d) else replay(d, engine_for(d))
        for d in decisions
    ]
