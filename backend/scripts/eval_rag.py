"""Evaluate retrieval pipelines on the golden set (M8, ADR-041).

    uv run python scripts/eval_rag.py --out evals/results/m8-matrix.json      # all 16 configs
    uv run python scripts/eval_rag.py --config recursive/hybrid_rerank         # one config
    uv run python scripts/eval_rag.py --config recursive/hybrid_rerank --gate evals/baseline.json
    uv run python scripts/eval_rag.py --config recursive/hybrid_rerank --write-baseline FILE

Chunk results roll up to documents (best chunk wins); recall@k, hit@k and MRR are scored
per question on dev (odd IDs), held-out (even IDs) and all 60. The matrix applies the
ADR-041 rule: best on dev by recall@k, then MRR. ``--gate`` exits 1 if recall@k on all
questions falls more than 0.03 below the baseline. Read-only; runs as the app role.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for apps.worker

from apps.worker.rag import load_retriever, make_embedder, make_reranker
from ledgerguard.application.ports import Embedder, Reranker, UnitOfWorkFactory
from ledgerguard.application.retrieval import CHUNKERS, RETRIEVERS, Retriever, RetrieverName
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_corpus, load_golden_file
from ledgerguard.rag.corpus import corpus_sha256
from ledgerguard.rag.evals import GoldenQuestion, QuestionResult, percentile, score, summarize
from ledgerguard.rag.search import documents_in_order

BACKEND = Path(__file__).resolve().parents[1]
GATE_POINTS = 0.03
DEPTH = 30  # chunks fetched per question before rolling up to documents


def _split(question_id: str) -> str:
    return "dev" if int(question_id.lstrip("QV")) % 2 else "test"


async def _evaluate(
    retriever: Retriever,
    questions: list[GoldenQuestion],
    overlap: dict[str, float],
    k: int,
    repeat: int,
) -> dict[str, Any]:
    results: list[QuestionResult] = []
    samples: list[float] = []
    stages: dict[str, list[float]] = {}
    for q in questions:
        for i in range(repeat):
            timings: dict[str, float] = {}
            start = time.perf_counter()
            hits = await retriever.search(q.question, DEPTH, timings)
            samples.append((time.perf_counter() - start) * 1000)
            for stage, ms in timings.items():
                stages.setdefault(stage, []).append(ms)
            if i == 0:
                results.append(score(q, documents_in_order(hits), overlap[q.id], k))
    by_split = {
        name: summarize([r for r in results if _split(r.id) == name]) for name in ("dev", "test")
    }
    return {
        "config": retriever.name,
        "all": summarize(results),
        **by_split,
        "latency_ms": {
            "samples": len(samples),
            **{f"p{p}": round(percentile(samples, p), 2) for p in (50, 93, 97, 99)},
            "max": round(max(samples), 2),
        },
        "stage_latency_ms": {
            stage: {f"p{p}": round(percentile(v, p), 2) for p in (50, 93, 97, 99)}
            for stage, v in stages.items()
        },
        "questions": [
            {
                "id": r.id,
                "recall": round(r.recall, 4),
                "rr": round(r.rr, 4),
                "top": list(r.ranked[:k]),
            }
            for r in results
        ],
    }


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    corpus = load_corpus(BACKEND)
    golden_version, questions = load_golden_file(args.golden, corpus)
    configs = (
        [tuple(args.config.split("/"))]
        if args.config
        else [(c, r) for c in CHUNKERS for r in RETRIEVERS]
    )
    engine = create_async_engine(settings.database_url)
    try:
        factory: UnitOfWorkFactory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        async with factory() as uow:
            if await uow.documents.content_hashes() != {
                d.source_key: d.content_sha256 for d in corpus
            }:
                sys.exit("stored corpus differs from the repository: run scripts/ingest_corpus.py")
            overlap = {
                q.id: await uow.documents.term_overlap(q.question, sorted(q.relevant))
                for q in questions
            }
        embedder: Embedder | None = None
        reranker: Reranker | None = None
        cold: dict[str, float] = {}
        start = time.perf_counter()
        if any(r != "lexical" for _, r in configs):
            embedder = make_embedder(settings)
        if any(r == "hybrid_rerank" for _, r in configs):
            reranker = make_reranker(settings)
        cold["models_load_ms"] = round((time.perf_counter() - start) * 1000, 1)
        reports = []
        for chunker, kind in configs:
            start = time.perf_counter()
            retriever = await load_retriever(
                settings,
                factory,
                chunker=chunker,
                retriever=cast(RetrieverName, kind),
                embedder=embedder,
                reranker=reranker,
            )
            loaded = time.perf_counter()
            if embedder is not None:  # warm the models so the first sample is not a load
                await retriever.search("warm up", 1)
            first = time.perf_counter()
            report = await _evaluate(retriever, questions, overlap, args.k, args.repeat)
            report["cold_start_ms"] = {
                **cold,
                "index_load_ms": round((loaded - start) * 1000, 1),
                "first_query_ms": round((first - loaded) * 1000, 1),
            }
            reports.append(report)
            a, d, t, lat = report["all"], report["dev"], report["test"], report["latency_ms"]
            print(
                f"{report['config']:26} recall all {a['recall']:.3f}  dev {d['recall']:.3f}  "
                f"test {t['recall']:.3f}  MRR {a['mrr']:.3f}  p50 {lat['p50']} p99 {lat['p99']} ms"
            )
    finally:
        await engine.dispose()
    best = max(reports, key=lambda r: (r["dev"]["recall"], r["dev"]["mrr"]))
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus_sha256": corpus_sha256(corpus),
        "golden_set": f"{args.golden.name} (version {golden_version}, {len(questions)} questions)",
        "golden_sha256": hashlib.sha256(args.golden.read_bytes()).hexdigest(),
        "k": args.k,
        "depth": DEPTH,
        "latency_repeat": args.repeat,
        "host": {"platform": platform.platform(), "cpus": os.cpu_count()},
        "embedding_model": settings.rag_embedding_model,
        "reranker_model": settings.rag_reranker_model,
        "selected_on_dev": best["config"],
        "configs": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--golden", type=Path, default=BACKEND / "evals" / "golden_v1.yaml")
    parser.add_argument("--config", help="chunker/retriever, e.g. recursive/hybrid_rerank")
    parser.add_argument("--k", type=int, default=6)
    parser.add_argument("--repeat", type=int, default=3, help="latency samples per question")
    parser.add_argument("--out", type=Path, help="write the full report as JSON")
    parser.add_argument("--gate", type=Path, help="baseline JSON; exit 1 on a regression")
    parser.add_argument("--write-baseline", type=Path, help="record this config as the baseline")
    args = parser.parse_args()
    report = asyncio.run(run(args))
    print(f"selected on dev: {report['selected_on_dev']}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    current = report["configs"][0]
    if args.write_baseline:
        baseline = {
            "config": current["config"],
            "recall_at_k": current["all"]["recall"],
            "k": args.k,
            "corpus_sha256": report["corpus_sha256"],
            "golden_sha256": report["golden_sha256"],
            "embedding_model": report["embedding_model"],
            "reranker_model": report["reranker_model"],
        }
        args.write_baseline.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    if args.gate:
        baseline = json.loads(args.gate.read_text(encoding="utf-8"))
        floor = baseline["recall_at_k"] - GATE_POINTS
        got = current["all"]["recall"]
        verdict = "PASS" if got >= floor else "FAIL"
        print(
            f"gate {verdict}: {current['config']} recall@{args.k} {got:.3f} "
            f"vs baseline {baseline['recall_at_k']:.3f} (floor {floor:.3f})"
        )
        if got < floor:
            sys.exit(1)


if __name__ == "__main__":
    main()
