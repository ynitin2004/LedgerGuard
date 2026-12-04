"""Faithfulness evaluation of grounded answers (M8): every LLM call goes through the ledger.

Each call reserves its worst-case cost in ``llm_usage`` first (the same serialised budget
check as the investigator, ADR-035), runs outside any transaction, then settles the
actual cost. ``budget_usd`` is the all-time cap the reservation must stay under: the
eval script passes ``min(project cap, spend so far + phase cap)`` so a run can never
spend more than its announced phase budget.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ledgerguard.application.ports import LLMClient, LLMError, LLMTimeoutError, UnitOfWorkFactory
from ledgerguard.investigation.prompt import cost_usd, estimate_input_tokens
from ledgerguard.rag.answer import (
    ANSWER_PROMPT_VERSION,
    ANSWER_PROMPTS,
    ANSWER_SCHEMA,
    JUDGE_PROMPT_VERSION,
    JUDGE_SCHEMA,
    JUDGE_SYSTEM,
    ContextItem,
    GradedAnswer,
    InvalidOutputError,
    answer_message,
    grade,
    judge_message,
    judged_claims,
    parse_answer,
    parse_judgement,
)


class BudgetExhaustedError(Exception):
    """The reservation was refused: the call would exceed a budget. No call was made."""


@dataclass(frozen=True, slots=True)
class LedgerConfig:
    budget_usd: float
    daily_budget_usd: float
    price_in_per_mtok: float
    price_out_per_mtok: float
    max_output_tokens: int = 800


class LedgeredLLM:
    """One LLM call = reserve the worst case, call, settle the billed tokens."""

    def __init__(self, uow_factory: UnitOfWorkFactory, llm: LLMClient, cfg: LedgerConfig) -> None:
        self._uow_factory = uow_factory
        self._llm = llm
        self._cfg = cfg

    def _cost(self, tokens_in: int, tokens_out: int) -> float:
        return cost_usd(
            tokens_in, tokens_out, self._cfg.price_in_per_mtok, self._cfg.price_out_per_mtok
        )

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any], prompt_version: str
    ) -> str:
        max_cost = self._cost(estimate_input_tokens(system, user), self._cfg.max_output_tokens)
        async with self._uow_factory() as uow:
            usage_id = await uow.llm_usage.reserve(
                case_id=None,
                provider=self._llm.provider,
                model=self._llm.model,
                prompt_version=prompt_version,
                max_cost_usd=max_cost,
                budget_usd=self._cfg.budget_usd,
                daily_budget_usd=self._cfg.daily_budget_usd,
            )
            await uow.commit()
        if usage_id is None:
            raise BudgetExhaustedError("LLM budget exhausted; no call made")
        try:
            response = await self._llm.complete(
                system=system,
                user=user,
                json_schema=json_schema,
                max_output_tokens=self._cfg.max_output_tokens,
            )
        except LLMTimeoutError:
            await self._settle(usage_id, 0, 0, max_cost, "timeout")  # may still be billed
            raise
        except LLMError as exc:
            billed = self._cost(exc.input_tokens, exc.output_tokens)
            await self._settle(usage_id, exc.input_tokens, exc.output_tokens, billed, "error")
            raise
        cost = self._cost(response.input_tokens, response.output_tokens)
        await self._settle(usage_id, response.input_tokens, response.output_tokens, cost, "ok")
        return response.text

    async def _settle(
        self, usage_id: Any, tokens_in: int, tokens_out: int, cost: float, outcome: str
    ) -> None:
        async with self._uow_factory() as uow:
            await uow.llm_usage.settle(
                usage_id,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cost_usd=cost,
                outcome=outcome,
            )
            await uow.commit()


async def evaluate_answer(
    llm: LedgeredLLM,
    question_id: str,
    question: str,
    context: Sequence[ContextItem],
    *,
    judge: LedgeredLLM | None = None,
    answer_prompt: str = ANSWER_PROMPT_VERSION,
) -> GradedAnswer:
    """Answer from ``context`` with ``llm``, then judge each claim against the items it
    cites with ``judge`` (a different, stronger model in M8.1; defaults to ``llm``).

    A failed or invalid call yields a graded answer with ``error`` set (excluded from the
    metrics and reported separately); :class:`BudgetExhaustedError` propagates.
    """
    try:
        raw = await llm.complete(
            system=ANSWER_PROMPTS[answer_prompt],
            user=answer_message(question, context),
            json_schema=ANSWER_SCHEMA,
            prompt_version=answer_prompt,
        )
        answer = parse_answer(raw)
        context_ids = {c.id for c in context}
        indexes = judged_claims(answer, context_ids)
        verdicts: dict[int, bool] = {}
        if indexes:
            sources = {c.id: c.text for c in context}
            verdict_raw = await (judge or llm).complete(
                system=JUDGE_SYSTEM,
                user=judge_message(answer, indexes, sources),
                json_schema=JUDGE_SCHEMA,
                prompt_version=JUDGE_PROMPT_VERSION,
            )
            verdicts = parse_judgement(verdict_raw, indexes)
    except (LLMError, LLMTimeoutError, InvalidOutputError) as exc:
        return GradedAnswer(question_id, False, 0, 0, 0, 0, error=f"{type(exc).__name__}: {exc}")
    return grade(question_id, answer, context_ids, verdicts)
