"""M6 retention: the janitor deletes old published outbox rows and old inbox rows in
batches, as the least-privilege app role, and never touches unpublished events."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.janitor import purge_event_bookkeeping
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.pg import Database, migrated_database, owner_query

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database(with_model=False) as database:
        yield database


async def add_outbox(db: Database, *, age_days: float, published: bool) -> None:
    await owner_query(
        db,
        "INSERT INTO outbox_events (event_id, aggregate_type, aggregate_id, event_type, "
        "schema_version, payload, created_at, published_at) VALUES (:id, 'transaction', 'a', "
        "'transaction.evaluated', 1, '{}', now() - make_interval(secs => :s), "
        "CASE WHEN :p THEN now() - make_interval(secs => :s) END)",
        id=uuid4(),
        s=age_days * 86400,
        p=published,
    )


async def add_inbox(db: Database, *, age_days: float) -> None:
    await owner_query(
        db,
        "INSERT INTO consumer_inbox (consumer_name, event_id, processed_at) "
        "VALUES ('feature-updater', :id, now() - make_interval(secs => :s))",
        id=uuid4(),
        s=age_days * 86400,
    )


def test_janitor_purges_only_old_published_outbox_rows_and_old_inbox_rows(db: Database) -> None:
    async def scenario() -> None:
        for _ in range(5):
            await add_outbox(db, age_days=10, published=True)  # purge
        await add_outbox(db, age_days=1, published=True)  # within retention: keep
        await add_outbox(db, age_days=30, published=False)  # never published: never purge
        for _ in range(3):
            await add_inbox(db, age_days=20)  # purge
        await add_inbox(db, age_days=2)  # keep

        engine = create_async_engine(db.app_url)  # the janitor runs as the app role
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            deleted = await purge_event_bookkeeping(
                factory,
                outbox_retention=timedelta(days=7),
                inbox_retention=timedelta(days=14),
                batch_size=2,  # several batches, each its own short transaction
            )
        finally:
            await engine.dispose()
        assert deleted == (5, 3)
        left = await owner_query(
            db,
            "SELECT (SELECT count(*) FROM outbox_events WHERE published_at IS NOT NULL), "
            "(SELECT count(*) FROM outbox_events WHERE published_at IS NULL), "
            "(SELECT count(*) FROM consumer_inbox)",
        )
        assert left[0] == (1, 1, 1)

    asyncio.run(scenario())


def test_app_role_still_cannot_delete_financial_or_audit_rows(db: Database) -> None:
    """The DELETE grant is limited to the two bookkeeping tables (ADR-017 stays true)."""

    async def scenario() -> None:
        rows = await owner_query(
            db,
            "SELECT table_name FROM information_schema.role_table_grants "
            "WHERE grantee = 'ledgerguard_app' AND privilege_type = 'DELETE' ORDER BY 1",
        )
        assert [r[0] for r in rows] == ["consumer_inbox", "idempotency_records", "outbox_events"]

    asyncio.run(scenario())
