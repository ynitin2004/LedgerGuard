"""M9.1: indexes for the background workers' hot queries (ADR-050).

- ``ix_investigation_cases_claimable``: the investigator's lease query asks for
  ``status = 'open' OR (status = 'summarizing' AND lease_until < now())`` ordered by
  priority and age. The (status, priority, created_at) index cannot serve that OR, so every
  poll scanned and sorted the whole table (~190k rows); with a backlog this ran ~3 times a
  second and competed with the payment path for the buffer pool.
- ``ix_llm_usage_paid``: the budget check sums ``llm_usage`` twice under a global advisory
  lock. Mock calls cost $0, so 99.7 % of rows add nothing; the sums now read only
  ``cost_usd > 0`` (same totals) through this index.
- ``ix_transactions_client_merchant_created_at`` replaces
  ``ix_transactions_merchant_id_created_at`` (its only user was the investigator's merchant
  baseline). Client first and covering (amount, customer), so the 30-day count/median is an
  index-only scan instead of ~3.7k heap pages per case. Built CONCURRENTLY: a plain build
  would block payment inserts for its duration.
- No new grant: indexes need none (ADR-017 covers tables).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-08 08:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_transactions_client_merchant_created_at",
            "transactions",
            ["client_id", "merchant_id", sa.text("created_at DESC")],
            postgresql_include=["amount_minor", "customer_token"],
            postgresql_concurrently=True,
            if_not_exists=True,
        )
        op.drop_index(
            "ix_transactions_merchant_id_created_at",
            table_name="transactions",
            postgresql_concurrently=True,
            if_exists=True,
        )
    op.create_index(
        "ix_investigation_cases_claimable",
        "investigation_cases",
        ["priority", "created_at"],
        postgresql_where=sa.text("status IN ('open', 'summarizing')"),
    )
    op.create_index(
        "ix_llm_usage_paid",
        "llm_usage",
        ["created_at"],
        postgresql_include=["cost_usd"],
        postgresql_where=sa.text("cost_usd > 0"),
    )


def downgrade() -> None:
    op.drop_index("ix_llm_usage_paid", table_name="llm_usage")
    op.drop_index("ix_investigation_cases_claimable", table_name="investigation_cases")
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_transactions_merchant_id_created_at",
            "transactions",
            ["merchant_id", sa.text("created_at DESC")],
            postgresql_concurrently=True,
            if_not_exists=True,
        )
        op.drop_index(
            "ix_transactions_client_merchant_created_at",
            table_name="transactions",
            postgresql_concurrently=True,
            if_exists=True,
        )
