"""Evaluate retrieval against the golden set (M7 baseline; M8 extends the modes).

    uv run python scripts/eval_retrieval.py                       # prints a summary
    uv run python scripts/eval_retrieval.py --out evals/results/m7-tsvector.json

Read-only; runs as the app role. Fails if the stored corpus differs from the repository's
(run scripts/ingest_corpus.py first). Reports recall@k, hit@k and MRR overall and per
question group, misses by cause (ADR-040), and search latency p50/p93/p97/p99.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_corpus, load_golden_file
from ledgerguard.rag.corpus import CORPUS_VERSION, corpus_sha256
from ledgerguard.rag.evals import QuestionResult, percentile, score, summarize
from ledgerguard.rag.search import SEARCH_MODES, SearchMode

BACKEND = Path(__file__).resolve().parents[1]


def _git_commit() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    # Fixed arguments, git resolved from PATH: nothing here comes from user input.
    head = subprocess.run([git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True)  # noqa: S603
    dirty = subprocess.run([git, "status", "--porcelain"], capture_output=True, text=True)  # noqa: S603
    return head.stdout.strip() + ("+dirty" if dirty.stdout.strip() else "")


async def evaluate(golden_path: Path, k: int, repeat: int) -> dict[str, Any]:
    corpus = load_corpus(BACKEND)
    golden_version, questions = load_golden_file(golden_path, corpus)
    expected = {d.source_key: d.content_sha256 for d in corpus}
    engine = create_async_engine(get_settings().database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        async with factory() as uow:
            if await uow.documents.content_hashes() != expected:
                sys.exit("stored corpus differs from the repository: run scripts/ingest_corpus.py")
            overlap = {
                q.id: await uow.documents.term_overlap(q.question, sorted(q.relevant))
                for q in questions
            }
            modes: dict[str, Any] = {}
            for mode in SEARCH_MODES:
                results: list[QuestionResult] = []
                for q in questions:
                    hits = await uow.documents.search(q.question, mode=mode, k=k)
                    results.append(score(q, [h.source_key for h in hits], overlap[q.id], k))
                modes[mode] = {
                    "summary": summarize(results),
                    "latency_ms": await _latency(uow, questions, mode, k, repeat),
                    "questions": [
                        {
                            "id": r.id,
                            "group": r.group,
                            "recall": round(r.recall, 4),
                            "hit": r.hit,
                            "rr": round(r.rr, 4),
                            "overlap": round(r.overlap, 4),
                            "other_kind_in_top": r.other_kind,
                            "top": list(r.ranked),
                        }
                        for r in results
                    ],
                }
        async with engine.connect() as conn:
            pg = (await conn.execute(text("SHOW server_version"))).scalar_one()
    finally:
        await engine.dispose()
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "postgres": pg,
        "corpus_version": CORPUS_VERSION,
        "corpus_sha256": corpus_sha256(corpus),
        "documents": len(corpus),
        "golden_set": f"{golden_path.name} (version {golden_version}, {len(questions)} questions)",
        "k": k,
        "latency_repeat": repeat,
        "modes": modes,
    }


async def _latency(
    uow: Any, questions: list[Any], mode: SearchMode, k: int, repeat: int
) -> dict[str, float]:
    """Wall time of one search round trip from this process, every question ``repeat`` times."""
    samples: list[float] = []
    for _ in range(repeat):
        for q in questions:
            start = time.perf_counter()
            await uow.documents.search(q.question, mode=mode, k=k)
            samples.append((time.perf_counter() - start) * 1000)
    return {
        "samples": len(samples),
        **{f"p{p}": round(percentile(samples, p), 3) for p in (50, 93, 97, 99)},
        "max": round(max(samples), 3),
    }


def _print(report: dict[str, Any]) -> None:
    k = report["k"]
    print(f"{report['golden_set']}, corpus {report['corpus_version']} ({report['documents']} docs)")
    for mode, data in report["modes"].items():
        s, lat = data["summary"], data["latency_ms"]
        print()
        print(f"[{mode}] recall@{k} {s['recall']:.3f}  hit@{k} {s['hit']:.3f}  MRR {s['mrr']:.3f}")
        print(
            f"  misses {s['misses']}: vocabulary mismatch {s['vocabulary_mismatch_misses']}, "
            f"other-kind documents in the top {k} {s['other_kind_misses']}"
        )
        for group, g in s["by_group"].items():
            print(
                f"  {group:14} n={g['questions']:2}  recall {g['recall']:.3f}  hit {g['hit']:.3f}"
            )
        quantiles = ("p50", "p93", "p97", "p99", "max")
        print("  latency ms: " + "  ".join(f"{q} {lat[q]}" for q in quantiles))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--golden", type=Path, default=BACKEND / "evals" / "golden_v1.yaml")
    parser.add_argument("--k", type=int, default=6)
    parser.add_argument("--repeat", type=int, default=20, help="latency samples per question")
    parser.add_argument("--out", type=Path, help="write the full report as JSON")
    args = parser.parse_args()
    report = asyncio.run(evaluate(args.golden, args.k, args.repeat))
    report["golden_sha256"] = hashlib.sha256(args.golden.read_bytes()).hexdigest()
    _print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
