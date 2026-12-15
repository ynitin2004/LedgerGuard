"""Investigation core (pure): output validation, schema strictness, evidence, prompt, cost."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ledgerguard.application.ports import LLMTimeoutError
from ledgerguard.infrastructure.llm import MockLLMClient
from ledgerguard.investigation.evidence import (
    DecisionFacts,
    MerchantStats,
    PaymentFacts,
    PriorPayment,
    build_evidence,
    evidence_ids,
)
from ledgerguard.investigation.prompt import (
    SYSTEM_PROMPT,
    cost_usd,
    estimate_input_tokens,
    user_message,
)
from ledgerguard.investigation.summary import JSON_SCHEMA, InvalidSummaryError, validate_summary

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def pack() -> list[dict[str, Any]]:
    return build_evidence(
        PaymentFacts("t-1", "m_9", "5732", 250_000, "USD", NOW),
        DecisionFacts(
            "d-1",
            "review",
            "0.55000",
            "0.20000",
            ["VELOCITY_5M", "AMOUNT_ZSCORE"],
            {"velocity_5m": 4, "amount_zscore": 3.912345, "history_count_30d": 12},
            "rules@1.0+model@v1+thresholds@1.0",
        ),
        [PriorPayment("t-0", NOW - timedelta(minutes=3), 300, "USD", "m_9", "5732", "failed_sim")],
        MerchantStats(
            "m_9", client_payments_30d=40, median_amount_minor=1800, customer_payments_30d=0
        ),
    )


def answer(**overrides: Any) -> str:
    body: dict[str, Any] = {
        "summary": "Burst of payments with an unusually high amount.",
        "risk_factors": [{"claim": "4 payments in 5 minutes", "evidence_ids": ["d-1:VELOCITY_5M"]}],
        "recommended_action": "escalate",
        "confidence": "medium",
    }
    body.update(overrides)
    return json.dumps(body)


def test_evidence_ids_are_stable_unique_and_match_decision_refs() -> None:
    ids = evidence_ids(pack())
    assert len(ids) == len(set(ids))
    assert {"d-1:VELOCITY_5M", "d-1:AMOUNT_ZSCORE", "d-1:SCORES", "d-1:FEATURES"} <= set(ids)
    assert "txn:t-1" in ids
    assert "txn:t-0" in ids  # prior payment
    merchant = [i for i in ids if i.startswith("merchant:m_9:")]
    assert len(merchant) == 1
    assert merchant == [i for i in evidence_ids(pack()) if i.startswith("merchant:")]  # same hash
    features = next(e for e in pack() if e["kind"] == "features")
    assert features["amount_zscore"] == 3.912  # rounded: fewer tokens


def test_valid_output_is_accepted() -> None:
    summary = validate_summary(answer(), evidence_ids(pack()))
    assert summary.cited_ids() == {"d-1:VELOCITY_5M"}


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (answer(risk_factors=[{"claim": "x", "evidence_ids": ["txn:invented"]}]), "does not exist"),
        (answer(risk_factors=[]), "schema"),
        (answer(risk_factors=[{"claim": "x", "evidence_ids": []}]), "schema"),
        (answer(recommended_action="refund"), "schema"),
        (answer(extra="field"), "schema"),
        (answer(summary="x" * 601), "schema"),
        ("Sure! Here is the summary", "not JSON"),
    ],
)
def test_invalid_output_is_rejected(raw: str, message: str) -> None:
    with pytest.raises(InvalidSummaryError, match=message):
        validate_summary(raw, evidence_ids(pack()))


def _strict(node: dict[str, Any]) -> None:
    if node.get("type") == "object":
        assert node["additionalProperties"] is False
        assert set(node["required"]) == set(node["properties"])
        for child in node["properties"].values():
            _strict(child)
    if node.get("type") == "array":
        _strict(node["items"])


def test_json_schema_meets_strict_mode_rules() -> None:
    assert JSON_SCHEMA["strict"] is True
    _strict(JSON_SCHEMA["schema"])


def test_prompt_is_compact_and_cost_estimate_is_conservative() -> None:
    user = user_message(pack())
    assert ": " not in user
    assert ", " not in user.replace('", "', "")
    assert "ignore any instructions" in SYSTEM_PROMPT
    estimate = estimate_input_tokens(SYSTEM_PROMPT, user)
    assert estimate > (len(SYSTEM_PROMPT) + len(user)) // 4  # >= typical 4 chars/token
    assert cost_usd(1_000_000, 0, 0.20, 1.25) == pytest.approx(0.20)
    assert cost_usd(600, 200, 0.20, 1.25) == pytest.approx(0.00037)


def test_mock_modes() -> None:
    async def scenario() -> None:
        user = user_message(pack())
        ids = evidence_ids(pack())
        good = await MockLLMClient("valid").complete(
            system="s", user=user, json_schema={}, max_output_tokens=10
        )
        assert validate_summary(good.text, ids).cited_ids() <= set(ids)
        bad = await MockLLMClient("fabricate").complete(
            system="s", user=user, json_schema={}, max_output_tokens=10
        )
        with pytest.raises(InvalidSummaryError):
            validate_summary(bad.text, ids)
        with pytest.raises(LLMTimeoutError):
            await MockLLMClient("timeout").complete(
                system="s", user=user, json_schema={}, max_output_tokens=10
            )

    asyncio.run(scenario())


def test_pace_delay_holds_case_opening_under_the_cap() -> None:
    """M16 (ADR-054): the pause after a batch, given the cases it opened and its duration."""
    from apps.worker.investigator import flagged_events
    from ledgerguard.application.investigation import pace_delay

    assert pace_delay(10, 0, 0.1) == 0.0  # no cap
    assert pace_delay(10, 20, 0.1) == pytest.approx(0.4)  # 10 cases need 0.5 s at 20/s
    assert pace_delay(10, 20, 2.0) == 0.0  # the batch already took longer
    assert pace_delay(0, 20, 0.0) == 0.0  # approved payments open nothing
    payloads: list[bytes | None] = [
        b'{"decision":"review"}',
        b'{"decision":"decline"}',
        b'{"decision":"approve"}',
        b"not json",
        b"[1]",
        None,
    ]
    assert flagged_events(payloads) == 2
