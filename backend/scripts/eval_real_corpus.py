"""The shipped retrieval on real text: Regulation E and Regulation Z (M16, ADR-054 section 4).

    uv run python scripts/eval_real_corpus.py --out evals/results/m16-real-corpus.json

The regulation corpus lives in its **own database** (``ledgerguard_regs`` on the same
server, same migrations), so the synthetic corpus, its CI gate and the investigator's
handbook lookup are untouched. The script creates and migrates that database if needed,
ingests ``corpus/regulations/*.md`` (one document per section, written by
``fetch_regulations.py``) with the configured chunker, and evaluates the configured
retriever on ``evals/golden_v3.yaml``, which a separate agent wrote from the documents
alone. Lexical search over the same chunks is reported beside it as the plain baseline.

Nothing is tuned here. Every regulation section is stored with kind ``handbook`` (the
table allows three kinds), so the kind routing, tuned for the synthetic corpus, has
nothing to choose between. Latency is in-process on this machine and only indicative.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for apps.worker

from eval_rag import _evaluate  # type: ignore[import-not-found]

from apps.worker.rag import load_retriever, make_embedder, make_reranker
from ledgerguard.application.corpus import sync_corpus
from ledgerguard.application.ports import UnitOfWorkFactory
from ledgerguard.application.retrieval import RetrieverName, make_chunker, sync_chunks
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.migrations import alembic_config
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_golden_file
from ledgerguard.rag.corpus import SourceDocument, corpus_sha256

BACKEND = Path(__file__).resolve().parents[1]
REGULATIONS = BACKEND / "corpus" / "regulations"
CORPUS_VERSION = "regulations-2026-12-10"


def load_regulations(folder: Path = REGULATIONS) -> list[SourceDocument]:
    """One document per ``## <number> <heading>`` section; key ``<file stem>/<number>``."""
    docs: list[SourceDocument] = []
    for path in sorted(folder.glob("*.md")):
        for block in re.split(r"(?m)^## ", path.read_text(encoding="utf-8"))[1:]:
            heading, _, body = block.partition("\n")
            number, _, title = heading.strip().partition(" ")
            body = " ".join(body.split())
            if not re.fullmatch(r"\d+\.\d+", number) or not body:
                raise ValueError(f"{path.name}: bad section {heading!r}")
            docs.append(SourceDocument(f"{path.stem}/{number}", "handbook", title, body))
    if len({d.source_key for d in docs}) != len(docs):
        raise ValueError("duplicate section keys")
    return docs


def _url(url: str, database: str) -> str:
    return make_url(url).set(database=database).render_as_string(hide_password=False)


async def _create_database(owner_url: str, database: str) -> bool:
    if not re.fullmatch(r"[a-z_]+", database):
        raise ValueError("database name: lower-case letters and underscores only")
    engine = create_async_engine(owner_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": database}
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{database}"'))
    finally:
        await engine.dispose()
    return not exists


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    docs = load_regulations()
    golden_version, questions = load_golden_file(args.golden, docs)
    owner_url = _url(settings.owner_database_url, args.database)
    created = await _create_database(settings.owner_database_url, args.database)
    await asyncio.to_thread(
        command.upgrade, alembic_config(BACKEND / "migrations" / "alembic.ini", owner_url), "head"
    )
    embedder = make_embedder(settings)
    owner = create_async_engine(owner_url)
    app = create_async_engine(_url(settings.database_url, args.database))
    try:
        owner_factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(owner))
        synced = await sync_corpus(owner_factory, docs, corpus_version=CORPUS_VERSION)
        chunked = await sync_chunks(
            owner_factory, docs, make_chunker(settings.rag_chunker, embedder), embedder
        )
        sys.stdout.write(
            f"database {args.database} ({'created' if created else 'existing'}): "
            f"{len(docs)} documents ({synced.inserted} new), chunks {chunked.upserted} new, "
            f"{chunked.unchanged} unchanged\n"
        )
        factory: UnitOfWorkFactory = SqlAlchemyUnitOfWorkFactory(create_session_factory(app))
        async with factory() as uow:
            overlap = {
                q.id: await uow.documents.term_overlap(q.question, sorted(q.relevant))
                for q in questions
            }
        async with app.connect() as conn:
            chunks = await conn.scalar(
                text("SELECT count(*) FROM chunks WHERE chunker = :c"), {"c": settings.rag_chunker}
            )
        reranker = make_reranker(settings)
        reports = []
        kinds: tuple[RetrieverName, ...] = (settings.rag_retriever, "lexical")
        for kind in kinds:
            retriever = await load_retriever(
                settings,
                factory,
                retriever=kind,
                embedder=embedder,
                reranker=reranker,
            )
            await retriever.search("warm up", 1)
            report = await _evaluate(retriever, questions, overlap, args.k, args.repeat)
            reports.append(report)
            a, lat = report["all"], report["latency_ms"]
            sys.stdout.write(
                f"{report['config']:26} recall@{args.k} {a['recall']:.3f}  hit {a['hit']:.3f}  "
                f"MRR {a['mrr']:.3f}  p50 {lat['p50']} p93 {lat['p93']} p97 {lat['p97']} "
                f"p99 {lat['p99']} ms\n"
            )
    finally:
        await owner.dispose()
        await app.dispose()
    words = [len(d.body.split()) for d in docs]
    return {
        "protocol": "ADR-054 section 4: shipped configuration, evaluated once, untuned",
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus": {
            "version": CORPUS_VERSION,
            "documents": len(docs),
            "words": sum(words),
            "longest_document_words": max(words),
            "chunks": chunks,
            "sha256": corpus_sha256(docs),
        },
        "golden_set": f"{args.golden.name} (version {golden_version}, {len(questions)} questions)",
        "golden_sha256": hashlib.sha256(args.golden.read_bytes()).hexdigest(),
        "k": args.k,
        "latency_repeat": args.repeat,
        "host": {"platform": platform.platform()},
        "embedding_model": settings.rag_embedding_model,
        "reranker_model": settings.rag_reranker_model,
        "pipeline_settings": {
            "chunker": settings.rag_chunker,
            "retriever": settings.rag_retriever,
            "rerank_candidates": settings.rag_rerank_candidates,
            "routing": settings.rag_routing,
        },
        "configs": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--golden", type=Path, default=BACKEND / "evals" / "golden_v3.yaml")
    parser.add_argument("--database", default="ledgerguard_regs")
    parser.add_argument("--k", type=int, default=6)
    parser.add_argument("--repeat", type=int, default=3, help="latency samples per question")
    parser.add_argument("--out", type=Path, help="write the full report as JSON")
    parser.add_argument(
        "--corpus-sha", action="store_true", help="print the corpus digest for a golden set"
    )
    args = parser.parse_args()
    if args.corpus_sha:
        sys.stdout.write(corpus_sha256(load_regulations()) + "\n")
        return
    report = asyncio.run(run(args))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
