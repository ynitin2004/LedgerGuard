"""M15: indexes for the merchant webhook delivery log.

- ``ix_webhook_deliveries_endpoint_created_at (endpoint_id, created_at, id)``: the log is
  newest first per endpoint with a keyset cursor; without it every page sorts all of an
  endpoint's attempts.
- ``ix_webhook_deliveries_endpoint_dead`` (same columns, ``WHERE status = 'dead'``): the
  usual question is "what is dead?", and dead rows are rare, so filtering the full index
  would walk most of it.
- Both built CONCURRENTLY: the webhook sender keeps writing. No new table, so no grant.
  No IF NOT EXISTS: a failed CONCURRENTLY build leaves an INVALID index of that name, and
  skipping it would leave an index the planner never uses. Drop it and upgrade again.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-10 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_webhook_deliveries_endpoint_created_at",
            "webhook_deliveries",
            ["endpoint_id", "created_at", "id"],
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_webhook_deliveries_endpoint_dead",
            "webhook_deliveries",
            ["endpoint_id", "created_at", "id"],
            postgresql_where=sa.text("status = 'dead'"),
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name in (
            "ix_webhook_deliveries_endpoint_dead",
            "ix_webhook_deliveries_endpoint_created_at",
        ):
            op.drop_index(
                name,
                table_name="webhook_deliveries",
                postgresql_concurrently=True,
                if_exists=True,
            )
