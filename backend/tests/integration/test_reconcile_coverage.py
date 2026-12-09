"""M12 reconcile: set inclusion per consumer, not equal counts.

An event is *missing* when it was published and is not in the consumer's inbox. It is only
*not checked* when the consumer could never have read it: published before the topic
retention (7 days) AND before the first event the consumer processed.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from apps.worker.__main__ import COVERAGE_SQL
from tests.pg import Database, migrated_database, owner_query

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database(with_model=False) as database:
        yield database


async def event(
    db: Database,
    *,
    age_days: float,
    published: bool = True,
    published_age_days: float | None = None,
) -> UUID:
    event_id = uuid4()
    await owner_query(
        db,
        "INSERT INTO outbox_events (event_id, aggregate_type, aggregate_id, event_type, "
        "schema_version, payload, created_at, published_at) VALUES (:id, 'transaction', 'a', "
        "'transaction.evaluated', 1, '{}', now() - make_interval(secs => :s), "
        "CASE WHEN :p THEN now() - make_interval(secs => :ps) END)",
        id=event_id,
        s=age_days * 86400,
        ps=(age_days if published_age_days is None else published_age_days) * 86400,
        p=published,
    )
    return event_id


async def seen(db: Database, consumer: str, event_id: UUID) -> None:
    await owner_query(
        db,
        "INSERT INTO consumer_inbox (consumer_name, event_id) VALUES (:c, :id)",
        c=consumer,
        id=event_id,
    )


async def coverage(db: Database, consumer: str) -> tuple[int, int, int]:
    engine = create_async_engine(db.app_url)  # reconcile runs as the app role
    try:
        async with engine.connect() as conn:
            row = (await conn.execute(text(COVERAGE_SQL), {"consumer": consumer})).one()
    finally:
        await engine.dispose()
    return int(row[0]), int(row[1]), int(row[2])


def test_coverage_counts_missing_events_and_only_unreadable_ones_are_unchecked(
    db: Database,
) -> None:
    async def scenario() -> None:
        ancient = await event(db, age_days=30)  # before everyone, past retention
        old = await event(db, age_days=10)  # past retention
        recent = await event(db, age_days=3)  # within retention
        new = await event(db, age_days=1)
        # Created long ago but published 2 days ago (a publisher backlog): retention counts
        # from publication, so it is still on the topic and can be missed.
        backlogged = await event(db, age_days=12, published_age_days=2)
        await event(db, age_days=40, published=False)  # unpublished: not a consumer's concern
        everything = (ancient, old, recent, new, backlogged)

        # Saw everything: complete.
        for e in everything:
            await seen(db, "complete", e)
        # Never ran: every published event is missing, none is excused.
        # Added late (first event seen is 1 day old): the two past retention could not be
        # read; the 3-day-old one and the backlogged one are still on the topic: missing.
        await seen(db, "late", new)
        # First event seen is 30 days old: the 10-day-old gap is a real miss, not retention.
        await seen(db, "gap", ancient)
        await seen(db, "gap", recent)
        await seen(db, "gap", new)
        # Inbox rows whose outbox row the janitor purged do not inflate the count.
        await seen(db, "complete", uuid4())

        assert await coverage(db, "complete") == (5, 0, 0)
        assert await coverage(db, "never-ran") == (0, 5, 0)
        assert await coverage(db, "late") == (1, 2, 2)
        assert await coverage(db, "gap") == (3, 2, 0)

    asyncio.run(scenario())
