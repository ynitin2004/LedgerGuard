"""M6: retention for the event pipeline's bookkeeping (ADR-027 outcome).

- Indexes for retention scans: outbox_events.published_at (published rows only) and
  consumer_inbox.processed_at. Built CONCURRENTLY so a large table keeps taking writes
  (expand-only; outside a transaction, as Postgres requires).
- The app role gains DELETE on exactly these two tables, used only by the janitor's
  batched retention deletes. Financial and audit tables stay append-only (ADR-017).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-04 10:30:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_outbox_events_published_at "
            "ON outbox_events (published_at) WHERE published_at IS NOT NULL"
        )
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_consumer_inbox_processed_at "
            "ON consumer_inbox (processed_at)"
        )
    op.execute("GRANT DELETE ON outbox_events, consumer_inbox TO ledgerguard_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON outbox_events, consumer_inbox FROM ledgerguard_app")
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_consumer_inbox_processed_at")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_outbox_events_published_at")
