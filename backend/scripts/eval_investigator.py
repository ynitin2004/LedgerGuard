"""The investigator on the real provider, measured (M16, ADR-054 section 4).

    uv run python scripts/eval_investigator.py                      # mock ($0), a dry run
    LG_LLM_PROVIDER=openai uv run python scripts/eval_investigator.py \\
        --judge-model gpt-5.4-mini --judge-price-in 0.75 --judge-price-out 4.50 \\
        --out evals/results/m16-investigator-real.json              # costs money

1. Generates device-enabled synthetic payments on a seed nothing else uses (default 14),
   ending now; inserts all but the last ``--live-hours`` as a new client's history and
   posts the rest, in order, through the API (in this process) until ``--cases`` payments
   were sent to review or declined.
2. Opens their cases from the outbox events with the shipped ``CaseOpener`` (handbook
   lookup included), as the investigator worker does.
3. Summarises them with the shipped ``CaseSummarizer`` and prompt, one case at a time, and
   times every provider call. It stops before a call that could pass ``--summary-cap``.
4. A judge model checks every risk-factor claim of ``--judge`` summaries (seeded sample)
   against the evidence items it cites (the M8.1 judge prompt, ``rag-judge-v1``).
5. Writes ``--review`` claims for a person to label (``evals/human_review``), with the
   judge's verdicts in a separate key file, as M8.1 did.

Needs the stack (Postgres, Redis), an ingested corpus and **no investigator worker
running**: it would open and summarise the same cases with whatever provider it has. The
script refuses to start when other cases wait for a summary. Every call is reserved and
settled in ``llm_usage``; the API key is created here and never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import random
import sys
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for apps.*

from drive_shadow_traffic import _seed  # type: ignore[import-not-found]

from apps.api.main import create_app
from apps.worker.investigator import make_llm, summarizer_config
from ledgerguard.application.events import process_once
from ledgerguard.application.faithfulness import BudgetExhaustedError, LedgerConfig, LedgeredLLM
from ledgerguard.application.investigation import CaseOpener, CaseSummarizer
from ledgerguard.application.ports import LLMError, LLMResponse, LLMTimeoutError
from ledgerguard.config import Settings, get_settings
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.investigation.prompt import PROMPT_VERSION
from ledgerguard.rag.answer import (
    JUDGE_PROMPT_VERSION,
    JUDGE_SCHEMA,
    JUDGE_SYSTEM,
    Answer,
    Claim,
    InvalidOutputError,
    judge_message,
    parse_judgement,
)
from ledgerguard.synthetic import SyntheticConfig, SyntheticTxn, generate

BACKEND = Path(__file__).resolve().parents[1]
REVIEW_DIR = BACKEND / "evals" / "human_review"
WORST_CALL_USD = 0.002  # more than any one summary call can reserve; checked before leasing
QUANTILES = (50, 93, 97, 99)
MAX_FAILURES_IN_A_ROW = 5


class TimedLLM:
    """The real client, with each call's duration, input and output kept for the report."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: list[dict[str, Any]] = []

    @property
    def provider(self) -> str:
        return str(self._inner.provider)

    @property
    def model(self) -> str:
        return str(self._inner.model)

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any], max_output_tokens: int
    ) -> LLMResponse:
        started = time.monotonic()
        record: dict[str, Any] = {"user": user, "text": None, "error": None}
        self.calls.append(record)
        try:
            response: LLMResponse = await self._inner.complete(
                system=system,
                user=user,
                json_schema=json_schema,
                max_output_tokens=max_output_tokens,
            )
        except (LLMError, LLMTimeoutError) as exc:
            record["error"] = type(exc).__name__
            raise
        finally:
            record["seconds"] = time.monotonic() - started
        record["text"] = response.text
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


def percentiles(values: list[float]) -> dict[str, float]:
    """Nearest-rank p50 / p93 / p97 / p99 (the project's standing set)."""
    ordered = sorted(values)
    if not ordered:
        return {}
    return {
        f"p{q}": round(ordered[min(len(ordered) - 1, -(-q * len(ordered) // 100) - 1)], 3)
        for q in QUANTILES
    }


def citation_validity(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Of the citations in every response that parsed, how many name evidence the case
    holds. Counted on raw outputs, so it includes the ones validation then rejected."""
    unparsed = citations = held = responses = 0
    for call in calls:
        if call["text"] is None:
            continue
        try:
            factors = json.loads(call["text"])["risk_factors"]
            cited = [str(i) for f in factors for i in f["evidence_ids"]]
        except (json.JSONDecodeError, KeyError, TypeError):
            unparsed += 1
            continue
        allowed = {str(item["id"]) for item in json.loads(call["user"])["evidence"]}
        responses += 1
        citations += len(cited)
        held += sum(c in allowed for c in cited)
    return {
        "responses_parsed": responses,
        "responses_not_parsed": unparsed,
        "citations": citations,
        "citations_naming_held_evidence": held,
        "share": round(held / citations, 4) if citations else None,
    }


async def _drive(settings: Settings, key: str, live: list[SyntheticTxn], want: int) -> list[UUID]:
    """Post live payments in order until ``want`` were flagged; their transaction IDs."""
    flagged: list[UUID] = []
    decisions: Counter[str] = Counter()
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://eval") as http,
    ):
        for i, t in enumerate(live):
            body: dict[str, Any] = {
                "merchant_id": t.merchant_id,
                "merchant_category": t.merchant_category,
                "customer_token": t.customer_token,
                "amount_minor": t.amount_minor,
                "currency": t.currency,
            }
            if t.device_id:
                body["device_id"] = t.device_id
            resp = await http.post(
                "/v1/transactions",
                json=body,
                headers={"X-API-Key": key, "Idempotency-Key": f"m16-inv-{i}"},
            )
            if resp.status_code != 201:
                raise SystemExit(f"payment {i}: HTTP {resp.status_code} {resp.text[:200]}")
            data = resp.json()
            decisions[data["decision"]] += 1
            if data["decision"] in ("review", "decline"):
                flagged.append(UUID(data["id"]))
                if len(flagged) == want:
                    break
    sys.stdout.write(f"posted {sum(decisions.values())} payments: {dict(decisions)}\n")
    return flagged


async def _open_cases(owner: AsyncEngine, factory: Any, settings: Settings, ids: list[UUID]) -> int:
    async with owner.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT event_id, event_type, schema_version, aggregate_id, payload "
                    "FROM outbox_events WHERE aggregate_id = ANY(:ids)"
                ),
                {"ids": [str(i) for i in ids]},
            )
        ).all()
    opener = CaseOpener(chunker=settings.rag_chunker)
    for r in rows:
        await process_once(factory, "investigator", Envelope(r[0], r[1], r[2], r[3], r[4]), opener)
    return len(rows)


async def _waiting_elsewhere(owner: AsyncEngine, client_id: str) -> int:
    async with owner.connect() as conn:
        return int(
            (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM investigation_cases WHERE client_id <> :c AND "
                        "(status = 'open' OR (status = 'summarizing' AND lease_until < now()))"
                    ),
                    {"c": client_id},
                )
            ).scalar_one()
        )


async def _spend(factory: Any) -> float:
    async with factory() as uow:
        return float(await uow.llm_usage.total_spend())


async def _judge(
    judge: LedgeredLLM, cases: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], str | None]:
    """Each risk factor of each case, with the judge's verdict."""
    out: list[dict[str, Any]] = []
    for case in cases:
        sources = {
            str(item["id"]): json.dumps(item, separators=(",", ":"), ensure_ascii=False)
            for item in case["evidence"]
        }
        factors = case["summary"]["risk_factors"]
        answer = Answer(
            answerable=True,
            claims=[Claim(claim=f["claim"], chunk_ids=f["evidence_ids"]) for f in factors],
        )
        indexes = list(range(len(factors)))
        entry: dict[str, Any] = {"case_id": str(case["id"]), "error": None, "claims": []}
        try:
            raw = await judge.complete(
                system=JUDGE_SYSTEM,
                user=judge_message(answer, indexes, sources),
                json_schema=JUDGE_SCHEMA,
                prompt_version=JUDGE_PROMPT_VERSION,
            )
            verdicts = parse_judgement(raw, indexes)
        except BudgetExhaustedError as exc:
            return out, f"{exc} after {len(out)} case(s)"
        except (LLMError, LLMTimeoutError, InvalidOutputError) as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"[:200]
            out.append(entry)
            continue
        entry["claims"] = [
            {
                "claim": f["claim"],
                "cited": f["evidence_ids"],
                "sources": [sources[i] for i in f["evidence_ids"]],
                "supported": verdicts[i],
            }
            for i, f in enumerate(factors)
        ]
        out.append(entry)
    return out, None


def _write_review(judged: list[dict[str, Any]], size: int, seed: int, stem: str) -> int:
    """Every claim the judge rejected plus random accepted ones up to ``size``; the sheet
    does not show the verdict."""
    claims = [
        {"case_id": j["case_id"], **c} for j in judged if j["error"] is None for c in j["claims"]
    ]
    rejected = [c for c in claims if not c["supported"]]
    accepted = [c for c in claims if c["supported"]]
    rng = random.Random(seed)  # noqa: S311 - reproducible sampling, not security
    rng.shuffle(accepted)
    rng.shuffle(rejected)
    sample = (rejected + accepted)[:size] if len(rejected) < size else rejected[:size]
    rng.shuffle(sample)
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    with (REVIEW_DIR / f"{stem}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["n", "claim", "cited_evidence", "human"])
        for n, c in enumerate(sample, start=1):
            writer.writerow([n, c["claim"], "\n".join(c["sources"]), ""])
    key = {str(n): c["supported"] for n, c in enumerate(sample, start=1)}
    (REVIEW_DIR / f"{stem}-judge-key.json").write_text(
        json.dumps(key, indent=2) + "\n", encoding="utf-8"
    )
    return len(sample)


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    free = settings.llm_provider == "mock"
    judge_model = args.judge_model or settings.llm_model
    if not free and judge_model != settings.llm_model and args.judge_price_in is None:
        sys.exit("a different judge model needs --judge-price-in/--judge-price-out (verified)")

    now = datetime.now(UTC)
    config = SyntheticConfig(
        seed=args.seed, customers=args.customers, devices=True, device_rings=150, end=now
    )
    txns = [t for t in generate(config) if t.created_at < now]
    cutoff = now - timedelta(hours=args.live_hours)
    history = [t for t in txns if t.created_at < cutoff]
    live = [t for t in txns if t.created_at >= cutoff]
    sys.stdout.write(f"seed {args.seed}: {len(history)} history rows, {len(live)} live payments\n")

    owner = create_async_engine(settings.owner_database_url)
    app_engine = create_async_engine(settings.database_url)
    llm = TimedLLM(make_llm(settings))
    judge_llm = make_llm(settings.model_copy(update={"llm_model": judge_model}))
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(app_engine))
        client_id, key = await _seed(args.name, history, settings.owner_database_url)
        waiting = await _waiting_elsewhere(owner, client_id)
        if waiting:
            sys.exit(f"{waiting} case(s) of other clients wait for a summary; drain them first")
        flagged = await _drive(settings, key, live, args.cases)
        events = await _open_cases(owner, factory, settings, flagged)
        sys.stdout.write(f"client {client_id}: {len(flagged)} flagged, {events} events\n")

        start = await _spend(factory)
        summary_cap = min(settings.llm_budget_usd, start + args.summary_cap)
        base = summarizer_config(settings)
        summarizer = CaseSummarizer(
            factory,
            llm,
            type(base)(
                budget_usd=summary_cap,
                price_in_per_mtok=base.price_in_per_mtok,
                price_out_per_mtok=base.price_out_per_mtok,
                max_output_tokens=base.max_output_tokens,
                max_attempts=base.max_attempts,
                daily_budget_usd=base.daily_budget_usd,
            ),
        )
        stopped = None
        done = failing = 0
        while done < len(flagged):
            if not free and await _spend(factory) + WORST_CALL_USD > summary_cap:
                stopped = f"summary cap ${args.summary_cap:.2f} reached after {done} case(s)"
                break
            outcomes = await summarizer.run_once(limit=1)
            if not outcomes:
                break
            done += 1
            failing = failing + 1 if outcomes[0].status != "summarized" else 0
            if failing == MAX_FAILURES_IN_A_ROW:
                # e.g. an expired key: stop instead of failing every remaining case.
                stopped = f"{failing} cases in a row failed ({outcomes[0].error}); stopped"
                break
            if done % 25 == 0:
                sys.stdout.write(f"  {done} cases, ${await _spend(factory) - start:.4f}\n")
                sys.stdout.flush()
        after_summaries = await _spend(factory)

        async with owner.connect() as conn:
            cases = [
                dict(r)
                for r in (
                    await conn.execute(
                        text(
                            "SELECT c.id, c.decision, c.status, c.attempts, c.last_error, "
                            "c.summary, c.evidence, "
                            "coalesce(sum(u.input_tokens), 0) AS tokens_in, "
                            "coalesce(sum(u.output_tokens), 0) AS tokens_out, "
                            "coalesce(sum(u.cost_usd), 0) AS cost, count(u.id) AS calls "
                            "FROM investigation_cases c LEFT JOIN llm_usage u ON u.case_id = c.id "
                            "WHERE c.client_id = :c GROUP BY c.id ORDER BY c.created_at, c.id"
                        ),
                        {"c": client_id},
                    )
                ).mappings()
            ]
            outcomes_by_call: dict[str, int] = {
                str(r[0]): int(r[1])
                for r in await conn.execute(
                    text(
                        "SELECT u.outcome, count(*) FROM llm_usage u JOIN investigation_cases c"
                        " ON c.id = u.case_id WHERE c.client_id = :c GROUP BY 1"
                    ),
                    {"c": client_id},
                )
            }
        attempted = [c for c in cases if c["status"] in ("summarized", "needs_review")]
        summarized = [c for c in attempted if c["status"] == "summarized"]

        judge_cap = min(settings.llm_budget_usd, after_summaries + args.judge_cap)
        judge = LedgeredLLM(
            factory,
            judge_llm,
            LedgerConfig(
                budget_usd=judge_cap,
                daily_budget_usd=settings.llm_daily_budget_usd,
                price_in_per_mtok=0.0
                if free
                else (args.judge_price_in or settings.llm_price_input_per_mtok),
                price_out_per_mtok=0.0
                if free
                else (args.judge_price_out or settings.llm_price_output_per_mtok),
                max_output_tokens=800,
            ),
        )
        rng = random.Random(args.sample_seed)  # noqa: S311 - reproducible sampling
        to_judge = rng.sample(summarized, min(args.judge, len(summarized)))
        judged, judge_stopped = await _judge(judge, to_judge)
        end = await _spend(factory)
    finally:
        await llm.aclose()
        await judge_llm.aclose()
        await owner.dispose()
        await app_engine.dispose()

    claims = [c for j in judged if j["error"] is None for c in j["claims"]]
    supported = sum(c["supported"] for c in claims)
    judged_ok = [j for j in judged if j["error"] is None]
    review = _write_review(judged, args.review, args.sample_seed, args.review_stem)
    n = len(attempted)
    policy_cited = sum(
        any(i.startswith("kb:") for f in c["summary"]["risk_factors"] for i in f["evidence_ids"])
        for c in summarized
    )
    report = {
        "protocol": "ADR-054 section 4",
        "date": now.isoformat(timespec="seconds"),
        "provider": llm.provider,
        "model": llm.model,
        "prompt_version": PROMPT_VERSION,
        "traffic": {
            "seed": args.seed,
            "customers": args.customers,
            "cases_opened": len(cases),
            "by_decision": dict(Counter(c["decision"] for c in cases)),
        },
        "summaries": {
            "cases_attempted": n,
            "stopped": stopped,
            "summarized": len(summarized),
            "needs_review": n - len(summarized),
            "fallback_rate": round((n - len(summarized)) / n, 4) if n else None,
            "valid_on_first_attempt": sum(
                c["status"] == "summarized" and c["attempts"] == 1 for c in attempted
            ),
            "provider_calls": len(llm.calls),
            "call_outcomes": outcomes_by_call,
            "fallback_reasons": dict(
                Counter((c["last_error"] or "")[:60] for c in attempted if c not in summarized)
            ),
            "citations": citation_validity(llm.calls),
            "cases_citing_a_handbook_excerpt": policy_cited,
            "latency_s_per_call": percentiles([c["seconds"] for c in llm.calls]),
            "tokens_in_mean": round(sum(c["tokens_in"] for c in attempted) / n) if n else None,
            "tokens_out_mean": round(sum(c["tokens_out"] for c in attempted) / n) if n else None,
            "cost_usd": round(after_summaries - start, 6),
            "cost_usd_per_case": round((after_summaries - start) / n, 6) if n else None,
            "recommended_action_by_decision": {
                d: dict(
                    Counter(
                        c["summary"]["recommended_action"] for c in summarized if c["decision"] == d
                    )
                )
                for d in sorted({c["decision"] for c in summarized})
            },
            "confidence": dict(Counter(c["summary"]["confidence"] for c in summarized)),
        },
        "faithfulness": {
            "judge_model": judge_llm.model,
            "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "what_is_judged": "each risk-factor claim against the evidence items it cites",
            "cases_judged": len(judged_ok),
            "judge_failed": len(judged) - len(judged_ok),
            "stopped": judge_stopped,
            "claims": len(claims),
            "supported": supported,
            "faithfulness": round(supported / len(claims), 4) if claims else None,
            "fully_supported_cases": sum(
                all(c["supported"] for c in j["claims"]) for j in judged_ok
            ),
            "cost_usd": round(end - after_summaries, 6),
            "claims_for_human_review": review,
            "per_case": judged,
        },
        "phase_cost_usd": round(end - start, 6),
        "cumulative_llm_cost_usd": round(end, 6),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--name", default="m16-investigator")
    parser.add_argument("--seed", type=int, default=14)
    parser.add_argument("--customers", type=int, default=10_000)
    parser.add_argument("--live-hours", type=float, default=48.0)
    parser.add_argument("--cases", type=int, default=300)
    parser.add_argument("--judge", type=int, default=60, help="summaries the judge checks")
    parser.add_argument("--review", type=int, default=40, help="claims for a person to label")
    parser.add_argument("--review-stem", default="m16-investigator-claims")
    parser.add_argument("--sample-seed", type=int, default=7)
    parser.add_argument("--summary-cap", type=float, default=0.15, help="USD for summaries")
    parser.add_argument("--judge-cap", type=float, default=0.06, help="USD for the judge")
    parser.add_argument("--judge-model", help="default: the summary model (LG_LLM_MODEL)")
    parser.add_argument("--judge-price-in", type=float, help="USD per 1M input tokens")
    parser.add_argument("--judge-price-out", type=float, help="USD per 1M output tokens")
    parser.add_argument("--out", type=Path, help="write the report as JSON")
    args = parser.parse_args()
    report = asyncio.run(run(args))
    printable = {k: v for k, v in report.items() if k != "faithfulness"}
    printable["faithfulness"] = {k: v for k, v in report["faithfulness"].items() if k != "per_case"}
    sys.stdout.write(json.dumps(printable, indent=2, default=str) + "\n")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
