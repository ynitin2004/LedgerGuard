"""M7 corpus in Postgres: idempotent sync as the owner, tsvector search as the app role,
and the app role's read-only access to the corpus (ADR-017, ADR-040)."""

from __future__ import annotations

import asyncio
import dataclasses
import itertools
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.corpus import sync_corpus
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.rag_assets import load_corpus
from ledgerguard.rag.corpus import SourceDocument
from ledgerguard.rag.search import SearchHit, SearchMode
from tests.pg import Database, migrated_database, owner_query

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database(with_model=False) as database:
        yield database


@pytest.fixture(scope="module")
def corpus() -> list[SourceDocument]:
    return load_corpus(BACKEND)


async def _sync(url: str, docs: list[SourceDocument]) -> tuple[int, int, int, int]:
    engine = create_async_engine(url)
    try:
        result = await sync_corpus(
            SqlAlchemyUnitOfWorkFactory(create_session_factory(engine)), docs, corpus_version="1.0"
        )
        return result.inserted, result.updated, result.deleted, result.unchanged
    finally:
        await engine.dispose()


async def _search(url: str, query: str, mode: SearchMode, k: int = 6) -> list[SearchHit]:
    engine = create_async_engine(url)
    try:
        async with SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))() as uow:
            return await uow.documents.search(query, mode=mode, k=k)
    finally:
        await engine.dispose()


def test_sync_is_idempotent_and_tracks_changes(db: Database, corpus: list[SourceDocument]) -> None:
    assert asyncio.run(_sync(db.owner_url, corpus)) == (350, 0, 0, 0)
    assert asyncio.run(_sync(db.owner_url, corpus)) == (0, 0, 0, 350)

    edited = dataclasses.replace(corpus[0], body=corpus[0].body + " Revised.")
    changed = [edited, *corpus[1:-1]]  # one edited, the last one removed
    assert asyncio.run(_sync(db.owner_url, changed)) == (0, 1, 1, 348)
    rows = asyncio.run(
        owner_query(
            db,
            "SELECT tsv @@ to_tsquery('english', 'revised'), updated_at > created_at "
            "FROM documents WHERE source_key = :k",
            k=edited.source_key,
        )
    )
    assert rows == [(True, True)]  # the generated tsvector followed the new text

    assert asyncio.run(_sync(db.owner_url, corpus)) == (1, 1, 0, 348)  # back to the release


def test_search_as_the_app_role(db: Database, corpus: list[SourceDocument]) -> None:
    asyncio.run(_sync(db.owner_url, corpus))

    hits = asyncio.run(_search(db.app_url, "card testing", "and"))
    assert hits[0].source_key in {"handbook/H-04", "glossary/card-testing"}
    assert all(a.score >= b.score for a, b in itertools.pairwise(hits))

    # "and" needs every term; "or" ranks partial matches, so a natural question still finds
    # its answer (the M7 baseline finding).
    question = "How quickly must a high priority case get its first action?"
    assert asyncio.run(_search(db.app_url, question, "and")) == []
    assert asyncio.run(_search(db.app_url, question, "or"))[0].source_key == "handbook/H-03"

    assert len(asyncio.run(_search(db.app_url, "payment", "or", k=3))) == 3
    assert asyncio.run(_search(db.app_url, "the of and", "or")) == []  # stop words only


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO documents (source_key, kind, title, body, content_sha256, corpus_version) "
        "VALUES ('x/1', 'handbook', 't', 'b', repeat('0', 64), '1.0')",
        "UPDATE documents SET body = 'tampered'",
        "DELETE FROM documents",
    ],
)
def test_app_role_cannot_write_the_corpus(db: Database, sql: str) -> None:
    async def attempt() -> None:
        engine = create_async_engine(db.app_url)
        try:
            async with engine.begin() as conn:
                await conn.exec_driver_sql(sql)
        finally:
            await engine.dispose()

    with pytest.raises(DBAPIError, match="permission denied"):
        asyncio.run(attempt())
