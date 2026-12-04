"""Sync the retrieval corpus (backend/corpus + generated case notes) into ``documents``.

    uv run python scripts/ingest_corpus.py

Idempotent: inserts new documents, updates changed ones, deletes removed ones. Runs as the
schema owner (``LG_MIGRATION_DATABASE_URL``), because the app role may only read the corpus.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.corpus import sync_corpus
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_corpus
from ledgerguard.rag.corpus import CORPUS_VERSION, corpus_sha256

BACKEND = Path(__file__).resolve().parents[1]


async def main() -> None:
    docs = load_corpus(BACKEND)
    engine = create_async_engine(get_settings().owner_database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        result = await sync_corpus(factory, docs, corpus_version=CORPUS_VERSION)
    finally:
        await engine.dispose()
    print(
        f"corpus {CORPUS_VERSION} ({len(docs)} documents, sha256 {corpus_sha256(docs)[:12]}): "
        f"{result.inserted} inserted, {result.updated} updated, {result.deleted} deleted, "
        f"{result.unchanged} unchanged"
    )


if __name__ == "__main__":
    asyncio.run(main())
