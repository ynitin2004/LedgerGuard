"""Investigator role (M4): open cases from events, summarise them with the LLM."""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any
from uuid import UUID

from sqlalchemy import text

from ledgerguard.application.investigation import (
    INVESTIGATED_DECISIONS,
    CaseOpener,
    CaseSummarizer,
    SummarizerConfig,
    SummaryOutcome,
    pace_delay,
)
from ledgerguard.application.ports import UnitOfWorkFactory
from ledgerguard.config import Settings
from ledgerguard.infrastructure.db.engine import create_engine, create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.llm import MockLLMClient, OpenAIChatClient
from ledgerguard.observability.logging import get_logger

log = get_logger(__name__)


def make_llm(settings: Settings) -> MockLLMClient | OpenAIChatClient:
    if settings.llm_provider == "mock":
        return MockLLMClient()
    if settings.llm_api_key is None:
        raise SystemExit("LG_LLM_PROVIDER=openai needs OPENAI_API_KEY (or LG_LLM_API_KEY) in .env")
    return OpenAIChatClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_s=settings.llm_timeout_s,
        reasoning_effort=settings.llm_reasoning_effort,
    )


def summarizer_config(settings: Settings) -> SummarizerConfig:
    free = settings.llm_provider == "mock"  # the mock costs nothing
    return SummarizerConfig(
        budget_usd=settings.llm_budget_usd,
        price_in_per_mtok=0.0 if free else settings.llm_price_input_per_mtok,
        price_out_per_mtok=0.0 if free else settings.llm_price_output_per_mtok,
        max_output_tokens=settings.llm_max_output_tokens,
        max_attempts=settings.llm_max_attempts,
        daily_budget_usd=settings.llm_daily_budget_usd,
    )


def flagged_events(values: list[bytes | None]) -> int:
    """How many of these event payloads will open a case (review or decline)."""
    count = 0
    for value in values:
        try:
            decision = json.loads(value or b"null").get("decision")
        except (ValueError, AttributeError):
            continue  # not for the pacing to judge; the handler deals with it
        count += decision in INVESTIGATED_DECISIONS
    return count


async def run_investigator(settings: Settings, stop: asyncio.Event) -> None:
    """Consumer (cases from txn.events) + summariser loop in one process."""
    from apps.worker.events import ConsumerRunner, _sleep
    from ledgerguard.infrastructure.kafka import KafkaPublisher, ensure_topics

    ensure_topics(settings.kafka_bootstrap_servers)
    engine = create_engine(settings)
    llm = make_llm(settings)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        opener = CaseOpener(chunker=settings.rag_chunker)
        cap = settings.investigator_max_cases_per_s
        consumer = ConsumerRunner(
            opener.name,
            opener,
            factory,
            settings.kafka_bootstrap_servers,
            KafkaPublisher(settings.kafka_bootstrap_servers, opener.name),
            # Capped (M16): smaller batches, so the pause after each one is short.
            batch_size=50 if cap else 200,
            pace=(
                (
                    lambda batch, took: pace_delay(
                        flagged_events([m.value for m in batch]), cap, took
                    )
                )
                if cap
                else None
            ),
        )
        summarizer = CaseSummarizer(factory, llm, summarizer_config(settings))

        async def summarize_loop() -> None:
            while not stop.is_set():
                try:
                    if not await summarizer.run_once(limit=5):
                        await _sleep(stop, 2.0)
                except Exception:
                    log.exception("investigator.summarize_failed")
                    await _sleep(stop, 5.0)

        log.info(
            "worker.started",
            role="investigator",
            llm=llm.provider,
            model=llm.model,
            max_cases_per_s=cap,
        )
        await asyncio.gather(consumer.run(stop), summarize_loop())
    finally:
        await llm.aclose()
        await engine.dispose()


async def investigate_once(settings: Settings, limit: int) -> list[SummaryOutcome]:
    engine = create_engine(settings)
    llm = make_llm(settings)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        return await CaseSummarizer(factory, llm, summarizer_config(settings)).run_once(limit)
    finally:
        await llm.aclose()
        await engine.dispose()


async def show_case(settings: Settings, transaction_id: UUID) -> None:
    engine = create_engine(settings)
    try:
        async with engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text(
                            "SELECT status, decision, priority, attempts, llm_model, last_error, "
                            "summary, evidence_refs, evidence FROM investigation_cases "
                            "WHERE transaction_id = :t"
                        ),
                        {"t": transaction_id},
                    )
                )
                .mappings()
                .first()
            )
    finally:
        await engine.dispose()
    if row is None:
        sys.stdout.write("no case for that transaction (approved, or not consumed yet)\n")
        return
    case: dict[str, Any] = dict(row)
    sys.stdout.write(json.dumps(case, indent=2, default=str) + "\n")


async def llm_spend(uow_factory: UnitOfWorkFactory) -> str:
    async with uow_factory() as uow:
        return f"{await uow.llm_usage.total_spend():.6f}"
