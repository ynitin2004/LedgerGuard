"""Faithfulness of grounded answers per retrieval pipeline (M8, ADR-041).

    uv run python scripts/eval_faithfulness.py                       # mock LLM ($0)
    LG_LLM_PROVIDER=openai uv run python scripts/eval_faithfulness.py \\
        --out evals/results/m8-faithfulness.json                     # real calls (costs money)

For each configuration, each golden question (held-out split by default) gets its top-k
chunks, an answer citing chunk IDs, and a judge call per answer (``rag/answer.py``).
Every call is reserved and settled in ``llm_usage``; the run stops before it could spend
more than ``--phase-cap`` USD (on top of the project caps). Reports faithfulness, the
unsupported-claim rate, out-of-context citations, and the spend recorded by the ledger.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for apps.worker

from apps.worker.investigator import make_llm
from apps.worker.rag import load_retriever, make_embedder, make_reranker
from ledgerguard.application.faithfulness import (
    BudgetExhaustedError,
    LedgerConfig,
    LedgeredLLM,
    evaluate_answer,
)
from ledgerguard.application.ports import UnitOfWorkFactory
from ledgerguard.application.retrieval import RetrieverName
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_corpus, load_golden_file
from ledgerguard.rag.answer import (
    ANSWER_PROMPT_VERSION,
    JUDGE_PROMPT_VERSION,
    GradedAnswer,
    faithfulness_metrics,
)

BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_CONFIGS = ["none/lexical", "recursive/hybrid_rerank"]


def _in_split(question_id: str, split: str) -> bool:
    odd = int(question_id.lstrip("Q")) % 2 == 1
    return split == "all" or (split == "dev") == odd


async def _spend(factory: UnitOfWorkFactory) -> Decimal:
    async with factory() as uow:
        return await uow.llm_usage.total_spend()


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    corpus = load_corpus(BACKEND)
    _, questions = load_golden_file(args.golden, corpus)
    questions = [q for q in questions if _in_split(q.id, args.split)]
    free = settings.llm_provider == "mock"
    engine = create_async_engine(settings.database_url)
    llm = make_llm(settings)
    try:
        factory: UnitOfWorkFactory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        start = await _spend(factory)
        ledger = LedgeredLLM(
            factory,
            llm,
            LedgerConfig(
                # The reservation fails before the run could spend more than the phase cap.
                budget_usd=min(settings.llm_budget_usd, float(start) + args.phase_cap),
                daily_budget_usd=settings.llm_daily_budget_usd,
                price_in_per_mtok=0.0 if free else settings.llm_price_input_per_mtok,
                price_out_per_mtok=0.0 if free else settings.llm_price_output_per_mtok,
                max_output_tokens=args.max_output_tokens,
            ),
        )
        embedder = make_embedder(settings)
        reranker = make_reranker(settings)
        reports = []
        for config in args.configs:
            chunker, kind = config.split("/")
            retriever = await load_retriever(
                settings,
                factory,
                chunker=chunker,
                retriever=cast(RetrieverName, kind),
                embedder=embedder,
                reranker=reranker,
            )
            before = await _spend(factory)
            graded: list[GradedAnswer] = []
            stopped = None
            for q in questions:
                context = await retriever.search(q.question, args.k)
                try:
                    graded.append(await evaluate_answer(ledger, q.id, q.question, context))
                except BudgetExhaustedError as exc:
                    stopped = f"{exc} after {len(graded)} question(s)"
                    break
            cost = await _spend(factory) - before
            metrics = faithfulness_metrics(graded)
            reports.append(
                {
                    "config": retriever.name,
                    **metrics,
                    "cost_usd": float(cost),
                    "stopped": stopped,
                    "per_question": [asdict(g) for g in graded],
                }
            )
            print(
                f"{retriever.name:26} faithfulness {metrics['faithfulness']:.3f}  unsupported "
                f"{metrics['unsupported_claim_rate']:.3f}  out-of-context cites "
                f"{metrics['out_of_context_citation_rate']:.3f}  claims {metrics['claims']}  "
                f"abstained {metrics['abstentions']}  failed {metrics['failed']}  "
                f"cost ${float(cost):.6f}" + (f"  STOPPED: {stopped}" if stopped else "")
            )
        end = await _spend(factory)
    finally:
        await llm.aclose()
        await engine.dispose()
    print(f"phase spend ${float(end - start):.6f}; cumulative LLM spend ${float(end):.6f}")
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "provider": llm.provider,
        "model": llm.model,
        "prompt_versions": [ANSWER_PROMPT_VERSION, JUDGE_PROMPT_VERSION],
        "split": args.split,
        "questions": len(questions),
        "k": args.k,
        "phase_cost_usd": float(end - start),
        "cumulative_llm_cost_usd": float(end),
        "configs": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--golden", type=Path, default=BACKEND / "evals" / "golden_v1.yaml")
    parser.add_argument("--configs", nargs="+", default=DEFAULT_CONFIGS)
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--k", type=int, default=6)
    parser.add_argument("--phase-cap", type=float, default=0.15, help="USD for this run")
    parser.add_argument("--max-output-tokens", type=int, default=800)
    parser.add_argument("--out", type=Path, help="write the report as JSON")
    args = parser.parse_args()
    report = asyncio.run(run(args))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
