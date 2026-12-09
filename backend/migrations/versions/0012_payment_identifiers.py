"""M11: optional synthetic identifiers on payments, and the device link index (ADR-047).

- ``transactions.device_id``, ``ip_address`` (INET), ``email_sha256`` (64 lower-case hex,
  CHECK), ``card_fingerprint``: nullable, so adding them rewrites nothing and old clients
  keep working (expand only; nothing to contract).
- ``ix_transactions_client_device_created_at``: tenant first, partial on
  ``device_id IS NOT NULL``, covering ``customer_token`` and ``status``, so the device
  features are an index-only scan. Built CONCURRENTLY: payments are not blocked.
- No new grant: the app role's table-level SELECT and INSERT cover the new columns.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-09 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("device_id", sa.Text(), nullable=True))
    op.add_column("transactions", sa.Column("ip_address", postgresql.INET(), nullable=True))
    op.add_column("transactions", sa.Column("email_sha256", postgresql.CHAR(64), nullable=True))
    op.add_column("transactions", sa.Column("card_fingerprint", sa.Text(), nullable=True))
    # Same transaction as the ADD COLUMNs, which already hold ACCESS EXCLUSIVE until the
    # commit below. The column is new and all NULL, so the check is instant: no
    # NOT VALID / VALIDATE split needed (that only helps on a column with data).
    op.execute(
        "ALTER TABLE transactions ADD CONSTRAINT ck_transactions_email_sha256_hex "
        "CHECK (email_sha256 IS NULL OR email_sha256 ~ '^[0-9a-f]{64}$')"
    )
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_transactions_client_device_created_at",
            "transactions",
            ["client_id", "device_id", sa.text("created_at DESC")],
            postgresql_include=["customer_token", "status"],
            postgresql_where=sa.text("device_id IS NOT NULL"),
            postgresql_concurrently=True,
            if_not_exists=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(
            "ix_transactions_client_device_created_at",
            table_name="transactions",
            postgresql_concurrently=True,
            if_exists=True,
        )
    op.drop_constraint(op.f("ck_transactions_email_sha256_hex"), "transactions", type_="check")
    op.drop_column("transactions", "card_fingerprint")
    op.drop_column("transactions", "email_sha256")
    op.drop_column("transactions", "ip_address")
    op.drop_column("transactions", "device_id")
