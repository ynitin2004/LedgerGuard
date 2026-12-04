"""Faithfulness of grounded answers (M8 / M8.1, ADR-041 and ADR-044).

    uv run python scripts/eval_faithfulness.py                                   # mock ($0)
    LG_LLM_PROVIDER=openai uv run python scripts/eval_faithfulness.py \\
        --golden evals/golden_v1.yaml --split dev \\
        --arms chunks:rag-answer-v1 parents:rag-answer-v2 \\
        --judge-model gpt-5.4-mini --judge-price-in 0.75 --judge-price-out 4.50 \\
        --phase-cap 0.15 --out evals/results/FILE.json                         # costs money

For each question the configured pipeline retrieves the top-k chunks. Each **arm** then
answers from a context (``chunks``: the chunks themselves; ``parents``: their parent
documents, small-to-big) with an answer prompt, and a **judge** model checks every claim
against the context items it cites (``rag/answer.py``). The judge may be a different,
stronger model than the answerer (ADR-044); its prices must be given explicitly.

Every call is reserved and settled in ``llm_usage``; the run stops before it could spend
more than ``--phase-cap`` USD. Each claim and its verdict is stored for human review.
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
from apps.worker.rag import load_retriever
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
    ANSWER_PROMPTS,
    JUDGE_PROMPT_VERSION,
    ContextItem,
    GradedAnswer,
    chunk_context,
    faithfulness_metrics,
    parent_context,
)
from ledgerguard.rag.chunking import KIND_LABEL
from ledgerguard.rag.search import ChunkHit

BACKEND = Path(__file__).resolve().parents[1]


def _in_split(question_id: str, split: str) -> bool:
    odd = int(question_id.lstrip("QV")) % 2 == 1
    return split == "all" or (split == "dev") == odd


async def _spend(factory: UnitOfWorkFactory) -> Decimal:
    async with factory() as uow:
        return await uow.llm_usage.total_spend()


def _arms(values: list[str]) -> list[tuple[str, str]]:
    arms = []
    for value in values:
        context, _, prompt = value.partition(":")
        if context not in ("chunks", "parents") or prompt not in ANSWER_PROMPTS:
            sys.exit(f"bad arm {value!r}: use chunks|parents:{'|'.join(ANSWER_PROMPTS)}")
        arms.append((context, prompt))
    return arms


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    corpus = load_corpus(BACKEND)
    parents = {d.source_key: f"{KIND_LABEL[d.kind]}: {d.title}. {d.body}" for d in corpus}
    _, questions = load_golden_file(args.golden, corpus)
    questions = [q for q in questions if _in_split(q.id, args.split)]
    arms = _arms(args.arms)
    free = settings.llm_provider == "mock"
    judge_model = args.judge_model or settings.llm_model
    if not free and judge_model != settings.llm_model and args.judge_price_in is None:
        sys.exit("a different judge model needs --judge-price-in/--judge-price-out (verified)")
    engine = create_async_engine(settings.database_url)
    answer_llm = make_llm(settings)
    judge_llm = make_llm(settings.model_copy(update={"llm_model": judge_model}))
    try:
        factory: UnitOfWorkFactory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        start = await _spend(factory)
        cap = min(settings.llm_budget_usd, float(start) + args.phase_cap)

        def ledger(llm: Any, price_in: float, price_out: float) -> LedgeredLLM:
            return LedgeredLLM(
                factory,
                llm,
                LedgerConfig(
                    budget_usd=cap,  # the run can never spend more than its phase cap
                    daily_budget_usd=settings.llm_daily_budget_usd,
                    price_in_per_mtok=0.0 if free else price_in,
                    price_out_per_mtok=0.0 if free else price_out,
                    max_output_tokens=args.max_output_tokens,
                ),
            )

        answerer = ledger(
            answer_llm, settings.llm_price_input_per_mtok, settings.llm_price_output_per_mtok
        )
        judge = ledger(
            judge_llm,
            args.judge_price_in or settings.llm_price_input_per_mtok,
            args.judge_price_out or settings.llm_price_output_per_mtok,
        )
        chunker, kind = args.config.split("/")
        retriever = await load_retriever(
            settings, factory, chunker=chunker, retriever=cast(RetrieverName, kind)
        )
        retrieved: dict[str, list[ChunkHit]] = {
            q.id: await retriever.search(q.question, args.k) for q in questions
        }
        reports = []
        for context_kind, prompt in arms:
            before = await _spend(factory)
            graded: list[GradedAnswer] = []
            stopped = None
            for q in questions:
                hits = retrieved[q.id]
                items: list[ContextItem] = (
                    parent_context(hits, parents)
                    if context_kind == "parents"
                    else chunk_context(hits)
                )
                try:
                    graded.append(
                        await evaluate_answer(
                            answerer, q.id, q.question, items, judge=judge, answer_prompt=prompt
                        )
                    )
                except BudgetExhaustedError as exc:
                    stopped = f"{exc} after {len(graded)} question(s)"
                    break
            cost = await _spend(factory) - before
            metrics = faithfulness_metrics(graded)
            arm = f"{context_kind}:{prompt}"
            reports.append(
                {
                    "arm": arm,
                    **metrics,
                    "cost_usd": float(cost),
                    "stopped": stopped,
                    "per_question": [asdict(g) for g in graded],
                }
            )
            print(
                f"{arm:26} faithfulness {metrics['faithfulness']:.3f}  unsupported "
                f"{metrics['unsupported_claim_rate']:.3f}  out-of-context cites "
                f"{metrics['out_of_context_citation_rate']:.3f}  claims {metrics['claims']}  "
                f"abstained {metrics['abstentions']}  failed {metrics['failed']}  "
                f"cost ${float(cost):.6f}" + (f"  STOPPED: {stopped}" if stopped else "")
            )
        end = await _spend(factory)
    finally:
        await answer_llm.aclose()
        await judge_llm.aclose()
        await engine.dispose()
    print(f"phase spend ${float(end - start):.6f}; cumulative LLM spend ${float(end):.6f}")
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "provider": answer_llm.provider,
        "answer_model": answer_llm.model,
        "judge_model": judge_llm.model,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "pipeline": retriever.name,
        "pipeline_settings": {
            "reranker_model": settings.rag_reranker_model,
            "rerank_candidates": settings.rag_rerank_candidates,
            "routing": settings.rag_routing,
        },
        "golden_set": args.golden.name,
        "split": args.split,
        "questions": len(questions),
        "k": args.k,
        "phase_cost_usd": float(end - start),
        "cumulative_llm_cost_usd": float(end),
        "arms": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--golden", type=Path, default=BACKEND / "evals" / "golden_v1.yaml")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    parser.add_argument("--config", default="recursive/hybrid_rerank", help="chunker/retriever")
    parser.add_argument(
        "--arms", nargs="+", default=["parents:rag-answer-v2"], help="context:prompt"
    )
    parser.add_argument("--judge-model", help="default: the answer model (LG_LLM_MODEL)")
    parser.add_argument("--judge-price-in", type=float, help="USD per 1M input tokens")
    parser.add_argument("--judge-price-out", type=float, help="USD per 1M output tokens")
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
