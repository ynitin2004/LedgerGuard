"""The investigator's output contract and its validation (plan A11).

The LLM must answer in this exact shape (OpenAI strict JSON-schema mode), and every
claim must cite evidence IDs from the pack it was given. Anything else is rejected:
fabricated or missing citations, wrong shape, over-long text.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class RiskFactor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim: str = Field(min_length=1, max_length=240)
    evidence_ids: list[str] = Field(min_length=1, max_length=6)


class CaseSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: str = Field(min_length=1, max_length=600)
    risk_factors: list[RiskFactor] = Field(min_length=1, max_length=5)
    recommended_action: Literal["approve", "decline", "escalate", "request_more_info"]
    confidence: Literal["low", "medium", "high"]

    def cited_ids(self) -> set[str]:
        return {i for f in self.risk_factors for i in f.evidence_ids}


# Sent to the provider. Strict mode requires every property listed in "required" and
# additionalProperties false; length limits are enforced by Pydantic after parsing.
JSON_SCHEMA: dict[str, Any] = {
    "name": "case_summary",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["summary", "risk_factors", "recommended_action", "confidence"],
        "properties": {
            "summary": {"type": "string"},
            "risk_factors": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["claim", "evidence_ids"],
                    "properties": {
                        "claim": {"type": "string"},
                        "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "recommended_action": {
                "type": "string",
                "enum": ["approve", "decline", "escalate", "request_more_info"],
            },
            "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        },
    },
}


class InvalidSummaryError(Exception):
    """The LLM output is unusable: not JSON, wrong shape, or cites unknown evidence."""


def validate_summary(raw: str, allowed_ids: Collection[str]) -> CaseSummary:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InvalidSummaryError("output is not JSON") from exc
    try:
        summary = CaseSummary.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise InvalidSummaryError(f"schema: {first['loc']} {first['msg']}") from exc
    unknown = sorted(summary.cited_ids() - set(allowed_ids))
    if unknown:
        raise InvalidSummaryError(f"cites evidence that does not exist: {unknown[:5]}")
    return summary
