"""M4: open investigation cases from events, and summarise them with an LLM (advisory).

Two steps, so no database transaction ever waits on an LLM:
1. ``CaseOpener`` (a consumer of ``txn.events``, inside the inbox transaction): for a
   review/decline decision, gather evidence and create the case. Fast and deterministic.
2. ``CaseSummarizer`` (a loop in the investigator worker): lease open cases, reserve
   budget, call the LLM outside any transaction, validate, and store the result, or
   fall back to ``needs_review``. It only writes ``investigation_cases`` and
   ``llm_usage``; the app role cannot change transactions or decisions at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from ledgerguard.application.ports import (
    LeasedCase,
    LLMClient,
    LLMError,
    LLMTimeoutError,
    UnitOfWork,
    UnitOfWorkFactory,
)
from ledgerguard.events.schemas import Envelope, TransactionEvaluatedV1
from ledgerguard.investigation.evidence import (
    PolicyExcerpt,
    build_evidence,
    evidence_ids,
    policy_query,
)
from ledgerguard.investigation.prompt import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    cost_usd,
    estimate_input_tokens,
    user_message,
)
from ledgerguard.investigation.summary import JSON_SCHEMA, InvalidSummaryError, validate_summary
from ledgerguard.observability.logging import get_logger
from ledgerguard.observability.metrics import llm_calls_total, llm_cost_usd_total, llm_tokens_total

log = get_logger(__name__)

INVESTIGATED_DECISIONS = {"review": 2, "decline": 1}  # decision -> priority (1 = most urgent)


def pace_delay(cases: int, max_per_s: float, elapsed_s: float) -> float:
    """Seconds to wait after a batch that opened ``cases`` in ``elapsed_s`` so that case
    opening stays at or under ``max_per_s`` (M16, ADR-054). 0 or less = no cap."""
    if max_per_s <= 0:
        return 0.0
    return max(0.0, cases / max_per_s - elapsed_s)


class CaseOpener:
    """Consumer handler: one case per review/decline transaction (idempotent).

    M8: the evidence pack also gets the top ``policy_excerpts`` fraud-handbook chunks for
    the rules that fired. Retrieval here is lexical (Postgres only, inside the inbox
    transaction, no models in the worker image); if the corpus is not ingested the case
    simply has no policy items.
    """

    name = "investigator"

    def __init__(self, *, chunker: str = "recursive", policy_excerpts: int = 2) -> None:
        self._chunker = chunker
        self._policy_excerpts = policy_excerpts

    async def __call__(self, event: BaseModel, envelope: Envelope, uow: UnitOfWork) -> None:
        if not isinstance(event, TransactionEvaluatedV1):
            return
        priority = INVESTIGATED_DECISIONS.get(event.decision)
        if priority is None:
            return  # approved payments are not investigated
        facts = await uow.cases.gather_evidence(event.transaction_id, event.risk_decision_id)
        if facts is None:
            raise LookupError(f"transaction {event.transaction_id} or its decision not found")
        policy: list[PolicyExcerpt] = []
        if self._policy_excerpts:
            hits = await uow.chunks.search(
                policy_query(facts.decision),
                chunker=self._chunker,
                k=self._policy_excerpts,
                kind="handbook",
            )
            policy = [PolicyExcerpt(h.chunk_id, h.text) for h in hits]
        evidence = build_evidence(
            facts.payment, facts.decision, facts.prior, facts.merchant, policy, facts.device
        )
        await uow.cases.open_case(
            transaction_id=event.transaction_id,
            client_id=event.client_id,
            decision=event.decision,
            priority=priority,
            evidence=evidence,
        )


@dataclass(frozen=True, slots=True)
class SummarizerConfig:
    budget_usd: float
    price_in_per_mtok: float
    price_out_per_mtok: float
    max_output_tokens: int = 500
    max_attempts: int = 2
    lease_s: float = 120.0
    daily_budget_usd: float = 0.25


@dataclass(frozen=True, slots=True)
class SummaryOutcome:
    status: str  # summarized | needs_review
    attempts: int
    error: str | None = None


class CaseSummarizer:
    def __init__(
        self, uow_factory: UnitOfWorkFactory, llm: LLMClient, config: SummarizerConfig
    ) -> None:
        self._uow_factory = uow_factory
        self._llm = llm
        self._cfg = config

    async def run_once(self, limit: int = 5) -> list[SummaryOutcome]:
        async with self._uow_factory() as uow:
            leased = await uow.cases.lease(limit=limit, lease_s=self._cfg.lease_s)
            await uow.commit()
        return [await self.summarize(case) for case in leased]

    async def summarize(self, case: LeasedCase) -> SummaryOutcome:
        user = user_message(case.evidence)
        allowed = evidence_ids(case.evidence)
        max_cost = cost_usd(
            estimate_input_tokens(SYSTEM_PROMPT, user),
            self._cfg.max_output_tokens,
            self._cfg.price_in_per_mtok,
            self._cfg.price_out_per_mtok,
        )
        attempts, last_error = case.attempts, "no attempt made"
        for _ in range(self._cfg.max_attempts):
            usage_id = await self._reserve(case, max_cost)
            if usage_id is None:
                return await self._finish(
                    case, "needs_review", attempts, "LLM budget exhausted; no call made"
                )
            attempts += 1
            try:
                response = await self._llm.complete(
                    system=SYSTEM_PROMPT,
                    user=user,
                    json_schema=JSON_SCHEMA,
                    max_output_tokens=self._cfg.max_output_tokens,
                )
            except LLMTimeoutError:
                # The provider may still bill a timed-out request: keep the reservation.
                await self._settle(usage_id, 0, 0, max_cost, "timeout")
                last_error = "LLM timeout"
                continue
            except LLMError as exc:
                billed = cost_usd(
                    exc.input_tokens,
                    exc.output_tokens,
                    self._cfg.price_in_per_mtok,
                    self._cfg.price_out_per_mtok,
                )
                await self._settle(usage_id, exc.input_tokens, exc.output_tokens, billed, "error")
                last_error = f"LLM error: {exc}"[:500]
                continue
            actual = cost_usd(
                response.input_tokens,
                response.output_tokens,
                self._cfg.price_in_per_mtok,
                self._cfg.price_out_per_mtok,
            )
            try:
                summary = validate_summary(response.text, allowed)
            except InvalidSummaryError as exc:
                await self._settle(
                    usage_id, response.input_tokens, response.output_tokens, actual, "invalid"
                )
                last_error = f"invalid output: {exc}"[:500]
                continue
            await self._settle(
                usage_id, response.input_tokens, response.output_tokens, actual, "ok"
            )
            return await self._finish(
                case,
                "summarized",
                attempts,
                None,
                summary=summary.model_dump(mode="json"),
                refs=sorted(summary.cited_ids()),
            )
        return await self._finish(case, "needs_review", attempts, last_error)

    async def _reserve(self, case: LeasedCase, max_cost: float) -> Any:
        async with self._uow_factory() as uow:
            usage_id = await uow.llm_usage.reserve(
                case_id=case.id,
                provider=self._llm.provider,
                model=self._llm.model,
                prompt_version=PROMPT_VERSION,
                max_cost_usd=max_cost,
                budget_usd=self._cfg.budget_usd,
                daily_budget_usd=self._cfg.daily_budget_usd,
            )
            await uow.commit()
        return usage_id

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
        llm_calls_total.add(1, {"outcome": outcome})
        llm_cost_usd_total.add(cost)
        llm_tokens_total.add(tokens_in, {"direction": "input"})
        llm_tokens_total.add(tokens_out, {"direction": "output"})

    async def _finish(
        self,
        case: LeasedCase,
        status: str,
        attempts: int,
        error: str | None,
        *,
        summary: dict[str, Any] | None = None,
        refs: list[str] | None = None,
    ) -> SummaryOutcome:
        async with self._uow_factory() as uow:
            stored = await uow.cases.finish(
                case.id,
                status=status,
                summary=summary,
                evidence_refs=refs or [],
                llm_model=self._llm.model if attempts else None,
                prompt_version=PROMPT_VERSION,
                attempts=attempts,
                last_error=error,
            )
            await uow.commit()
        log.info(
            "case.finished",
            case_id=str(case.id),
            status=stored,
            outcome=status,
            attempts=attempts,
            error=error,
        )
        return SummaryOutcome(status, attempts, error)
