"""LLM clients: OpenAI-compatible chat completions, and a deterministic mock.

The mock is the default provider (``LG_LLM_PROVIDER=mock``): tests, CI and local runs
cost $0. The real client is used only when explicitly configured (budget: ADR-035).
Errors never include the API key; prompts and evidence are never logged.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from ledgerguard.application.ports import LLMError, LLMResponse, LLMTimeoutError


class OpenAIChatClient:
    """``POST {base_url}/chat/completions`` with a strict JSON-schema response format."""

    provider = "openai"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float,
        reasoning_effort: str | None = "low",
    ) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._http = httpx.AsyncClient(
            timeout=timeout_s, headers={"Authorization": f"Bearer {api_key}"}
        )

    @property
    def model(self) -> str:
        return self._model

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any], max_output_tokens: int
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_completion_tokens": max_output_tokens,
            "response_format": {"type": "json_schema", "json_schema": json_schema},
        }
        if self._reasoning_effort and self._model.startswith(("gpt-5", "o")):
            body["reasoning_effort"] = self._reasoning_effort
        try:
            resp = await self._http.post(self._url, json=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("provider timed out") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"transport: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            code = (resp.json().get("error") or {}).get("code") if resp.content else None
            raise LLMError(f"HTTP {resp.status_code} {code or ''}".strip())
        data = resp.json()
        usage = data.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens", 0))
        tokens_out = int(usage.get("completion_tokens", 0))
        choice = data["choices"][0]
        message = choice["message"]
        finish = choice.get("finish_reason")
        # Billed either way: report the tokens so the ledger records the real cost.
        if message.get("refusal"):
            raise LLMError("model refused", input_tokens=tokens_in, output_tokens=tokens_out)
        if finish == "length":
            raise LLMError(
                "output truncated at the token limit",
                input_tokens=tokens_in,
                output_tokens=tokens_out,
            )
        if not message.get("content"):
            raise LLMError(
                f"no content (finish_reason={finish})",
                input_tokens=tokens_in,
                output_tokens=tokens_out,
            )
        return LLMResponse(
            text=message["content"],
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            model=str(data.get("model", self._model)),
        )

    async def aclose(self) -> None:
        await self._http.aclose()


class MockLLMClient:
    """Deterministic stand-in. Modes simulate the failure paths the tests need.

    - ``valid``: a correct summary citing real evidence IDs from the prompt (and, for the
      M8 ``rag_answer`` / ``claim_judgement`` schemas, a one-claim answer citing the top
      chunk and a judge that supports every claim)
    - ``fabricate``: cites an evidence ID (or chunk ID) that does not exist
    - ``invalid_json``: returns non-JSON text
    - ``timeout``: raises LLMTimeoutError
    - ``truncated``: a billed response with unusable content (LLMError with tokens)
    """

    provider = "mock"

    def __init__(
        self, mode: str = "valid", *, input_tokens: int = 600, output_tokens: int = 150
    ) -> None:
        self.mode = mode
        self.calls = 0
        self._tokens = (input_tokens, output_tokens)

    @property
    def model(self) -> str:
        return "mock-llm"

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any], max_output_tokens: int
    ) -> LLMResponse:
        self.calls += 1
        if self.mode == "timeout":
            raise LLMTimeoutError("mock timeout")
        if self.mode == "truncated":
            raise LLMError(
                "output truncated at the token limit",
                input_tokens=self._tokens[0],
                output_tokens=self._tokens[1],
            )
        if self.mode == "invalid_json":
            return self._response("Sure! Here is a summary of the case.")
        if json_schema.get("name") == "rag_answer":  # M8 faithfulness eval
            context = json.loads(user)["context"]
            cited = [context[0]["id"]] if context else []
            if self.mode == "fabricate":
                cited.append("handbook/H-99#0")
            claims = [{"claim": "Mock answer from the top chunk.", "chunk_ids": cited}]
            return self._response(
                json.dumps({"answerable": bool(context), "claims": claims if context else []})
            )
        if json_schema.get("name") == "claim_judgement":
            items = json.loads(user)["claims"]
            verdicts = [{"claim_index": c["claim_index"], "supported": True} for c in items]
            return self._response(json.dumps({"verdicts": verdicts}))
        evidence = json.loads(user)["evidence"]
        rules = [e for e in evidence if e.get("kind") == "rule_hit"]
        scores = next(e for e in evidence if e.get("kind") == "scores")
        cite = [r["id"] for r in rules] or [scores["id"]]
        cite += [e["id"] for e in evidence if e.get("kind") == "policy"][:1]
        if self.mode == "fabricate":
            cite = [*cite, "txn:00000000-0000-0000-0000-00000000dead"]
        drivers = ", ".join(r["rule"] for r in rules) or "the model score"
        summary = {
            "summary": f"Decision {scores['decision']} driven by {drivers}.",
            "risk_factors": [
                {"claim": "Rules and score that drove the decision.", "evidence_ids": cite}
            ],
            "recommended_action": "escalate"
            if scores["decision"] == "decline"
            else "request_more_info",
            "confidence": "medium",
        }
        return self._response(json.dumps(summary))

    def _response(self, text: str) -> LLMResponse:
        return LLMResponse(
            text=text, input_tokens=self._tokens[0], output_tokens=self._tokens[1], model=self.model
        )

    async def aclose(self) -> None:
        return None
