"""M9.1 defect: verify-decisions must handle analyst overrides.

An override row copies the engine row's snapshot and versions but records the analyst's
decision, so it can never be reproduced by the engine. It is checked for integrity against
the engine decision it overrides instead, and the engine decision is replayed as usual.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from ledgerguard.application.ports import StoredRiskDecision
from ledgerguard.application.replay import verify_transaction
from ledgerguard.infrastructure.risk_assets import load_model_file, load_policy, load_rules
from ledgerguard.risk.engine import RiskEngine

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT: dict[str, float] = {
    "amount_minor": 2500,
    "log_amount": 7.824446,
    "velocity_5m": 4,
    "velocity_1h": 4,
    "history_count_30d": 20,
    "amount_zscore": 0.1,
    "is_new_merchant": 0,
    "category_share_30d": 0.4,
    "failed_24h": 0,
}


@pytest.fixture(scope="module")
def engine() -> RiskEngine:
    return RiskEngine(
        rules=load_rules(ROOT, "1.0"),
        model=load_model_file(ROOT / "models" / "lr-v1.json"),
        policy=load_policy(ROOT, "1.0"),
    )


def engine_row(engine: RiskEngine, txn: UUID) -> StoredRiskDecision:
    outcome = engine.evaluate(SNAPSHOT)
    q = Decimal("0.00001")
    return StoredRiskDecision(
        id=uuid4(),
        transaction_id=txn,
        decision=outcome.decision.value,
        score=Decimal(str(outcome.score)).quantize(q),
        model_score=Decimal(str(outcome.model_score)).quantize(q),
        reason_codes=list(outcome.reason_codes),
        rules_version="1.0",
        model_version="v1",
        thresholds_version="1.0",
        policy_version=outcome.policy_version,
        feature_snapshot=dict(SNAPSHOT),
        evidence_refs=[],
        created_at=datetime.now(UTC),
    )


def override_of(original: StoredRiskDecision, decision: str) -> StoredRiskDecision:
    """Exactly what the analyst API writes (SqlRiskDecisionRepository.add_override)."""
    return replace(
        original,
        id=uuid4(),
        decision=decision,
        policy_version=f"{original.policy_version}+analyst_override",
        reason_codes=[*original.reason_codes, "ANALYST_OVERRIDE"],
        evidence_refs=[f"override:{original.id}:user:analyst-a"],
    )


def test_an_analyst_override_passes_verification(engine: RiskEngine) -> None:
    original = engine_row(engine, uuid4())
    assert original.decision == "review"
    results = verify_transaction([original, override_of(original, "approve")], lambda _: engine)
    assert [r.differences for r in results] == [{}, {}]
    assert [r.kind for r in results] == ["engine", "override"]


def test_a_tampered_engine_row_still_fails(engine: RiskEngine) -> None:
    original = engine_row(engine, uuid4())
    tampered = replace(original, decision="approve")
    results = verify_transaction([tampered, override_of(tampered, "decline")], lambda _: engine)
    assert not results[0].matches
    assert "decision" in results[0].differences


@pytest.mark.parametrize(
    "change",
    [
        {"score": Decimal("0.99999")},
        {"feature_snapshot": {**SNAPSHOT, "amount_minor": 1}},
        {"model_version": "v9"},
        {"reason_codes": ["VELOCITY_5M"]},  # the ANALYST_OVERRIDE marker is missing
        {"evidence_refs": []},  # points at nothing
    ],
)
def test_an_override_that_does_not_match_its_original_fails(
    engine: RiskEngine, change: dict[str, object]
) -> None:
    original = engine_row(engine, uuid4())
    bad = replace(override_of(original, "approve"), **change)  # type: ignore[arg-type]
    results = verify_transaction([original, bad], lambda _: engine)
    assert results[0].matches
    assert not results[1].matches


def test_an_override_whose_original_is_in_another_transaction_fails(engine: RiskEngine) -> None:
    original = engine_row(engine, uuid4())
    elsewhere = replace(override_of(original, "approve"), transaction_id=uuid4())
    results = verify_transaction([elsewhere], lambda _: engine)
    assert not results[0].matches
