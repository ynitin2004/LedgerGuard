"""End-to-end investigation demo against the local stack (M4).

    uv run python scripts/demo_investigation.py            # mock LLM, $0
    uv run python scripts/demo_investigation.py --real     # OpenAI, budget-capped (ADR-035)

Creates a new client, sends a burst of payments (the 5th is reviewed for VELOCITY_5M)
and one very large payment (declined), opens their investigation cases from the outbox
events, summarises them, and prints each summary with its token usage and cost.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text

# Run as a file (scripts/demo_investigation.py): make backend/ importable for `apps`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.ext.asyncio import create_async_engine

from apps.api.main import create_app
from apps.worker.investigator import make_llm, summarizer_config
from ledgerguard.application.api_clients import register_api_client
from ledgerguard.application.events import process_once
from ledgerguard.application.investigation import CaseOpener, CaseSummarizer
from ledgerguard.config import Settings
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory


async def demo(settings: Settings) -> None:
    owner = create_async_engine(settings.owner_database_url)
    app_engine = create_async_engine(settings.database_url)
    try:
        issued = await register_api_client(
            SqlAlchemyUnitOfWorkFactory(create_session_factory(owner)), name="m4-demo"
        )
        customer = f"cus_demo_{uuid4().hex[:6]}"
        app = create_app(settings)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://demo"
            ) as http,
        ):
            decided: list[dict[str, Any]] = []
            for i, amount in enumerate([300, 300, 300, 300, 300, 1_200_000]):
                resp = await http.post(
                    "/v1/transactions",
                    json={
                        "merchant_id": "m_demo",
                        "merchant_category": "5732",
                        "customer_token": customer,
                        "amount_minor": amount,
                        "currency": "USD",
                    },
                    headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"{customer}-{i}"},
                )
                decided.append(resp.json())
        targets = [UUID(d["id"]) for d in decided if d["decision"] in ("review", "decline")]
        print(f"payments: {[d['decision'] for d in decided]} -> {len(targets)} to investigate")

        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(app_engine))
        async with owner.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT event_id, event_type, schema_version, aggregate_id, payload "
                        "FROM outbox_events WHERE aggregate_id = ANY(:ids)"
                    ),
                    {"ids": [str(t) for t in targets]},
                )
            ).all()
        for r in rows:
            await process_once(
                factory, "investigator", Envelope(r[0], r[1], r[2], r[3], r[4]), CaseOpener()
            )

        llm = make_llm(settings)
        try:
            outcomes = await CaseSummarizer(factory, llm, summarizer_config(settings)).run_once(
                limit=len(targets)
            )
        finally:
            await llm.aclose()
        print(f"summariser ({llm.provider}/{llm.model}): {[o.status for o in outcomes]}")

        async with owner.connect() as conn:
            for txn in targets:
                case = (
                    await conn.execute(
                        text(
                            "SELECT c.decision, c.status, c.summary, c.evidence_refs, "
                            "coalesce(sum(u.input_tokens),0), coalesce(sum(u.output_tokens),0), "
                            "coalesce(sum(u.cost_usd),0) FROM investigation_cases c "
                            "LEFT JOIN llm_usage u ON u.case_id = c.id WHERE c.transaction_id = :t "
                            "GROUP BY c.id"
                        ),
                        {"t": txn},
                    )
                ).one()
                print(
                    f"\n=== {case[0].upper()} case: {case[1]} | tokens in={case[4]} "
                    f"out={case[5]} | cost=${case[6]:.6f}"
                )
                print(json.dumps(case[2], indent=2))
            total = (
                await conn.execute(text("SELECT coalesce(sum(cost_usd),0) FROM llm_usage"))
            ).scalar()
            print(
                f"\ncumulative recorded LLM spend (all time): ${total:.6f} "
                f"of ${settings.llm_budget_usd:.2f}"
            )
    finally:
        await owner.dispose()
        await app_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="M4 investigation demo")
    parser.add_argument("--real", action="store_true", help="use the OpenAI provider (costs money)")
    args = parser.parse_args()
    settings = Settings(llm_provider="openai") if args.real else Settings(llm_provider="mock")
    asyncio.run(demo(settings))


if __name__ == "__main__":
    main()
