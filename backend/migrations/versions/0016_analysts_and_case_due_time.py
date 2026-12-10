"""M14: analyst directory, case due time and resolution (ADR-052).

- ``analysts``: console users seen with a verified token (user id, role, tenant, email),
  the directory the assignee picker reads and assignments are validated against. The app
  role inserts and refreshes rows (SELECT, INSERT, UPDATE); nothing deletes them.
- ``investigation_cases.due_at``: created_at + SLA by priority (4 h for declines, 24 h for
  reviews), set when a case opens. Added nullable (no table rewrite), then every existing
  case is backfilled with the same rule, so closed cases can also be checked against it.
- ``investigation_cases.resolution``: the analyst's override (approve/decline) that closed
  the case. Overrides are only made through those case actions, so
  COALESCE(resolution, decision) is the current decision; the queue filters on it without a
  per-row read of ``risk_decisions`` (5.5 s over 378k cases otherwise). Backfilled from the
  latest override decision of each transaction; a partial index serves the filter.

Expand only. Revision ID: 0016
Revises: 0015
Create Date: 2026-12-10 03:47:12+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GRANTS = (
    "GRANT SELECT, INSERT, UPDATE ON analysts TO ledgerguard_app",
    "REVOKE DELETE, TRUNCATE ON analysts FROM ledgerguard_app",
)

# Same values as ledgerguard.domain.cases.SLA, frozen here: a migration must not change
# meaning if the domain constant changes later.
BACKFILL = (
    "UPDATE investigation_cases SET due_at = created_at + CASE priority "
    "WHEN 1 THEN interval '4 hours' ELSE interval '24 hours' END WHERE due_at IS NULL"
)
RESOLUTION_BACKFILL = (
    "UPDATE investigation_cases c SET resolution = o.decision FROM ("
    "SELECT DISTINCT ON (transaction_id) transaction_id, decision FROM risk_decisions "
    "WHERE policy_version LIKE '%+analyst_override' "
    "ORDER BY transaction_id, created_at DESC, id DESC) o "
    "WHERE o.transaction_id = c.transaction_id"
)


def upgrade() -> None:
    op.create_table(
        "analysts",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role = 'admin' OR tenant_id IS NOT NULL", name=op.f("ck_analysts_analyst_has_tenant")
        ),
        sa.CheckConstraint("role IN ('analyst', 'admin')", name=op.f("ck_analysts_role")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_analysts")),
    )
    op.create_index("ix_analysts_tenant_id", "analysts", ["tenant_id"], unique=False)
    op.add_column(
        "investigation_cases", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("investigation_cases", sa.Column("resolution", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_investigation_cases_resolution"),
        "investigation_cases",
        "resolution IS NULL OR resolution IN ('approve', 'decline')",
    )
    op.execute(BACKFILL)
    op.execute(RESOLUTION_BACKFILL)
    op.create_index(
        "ix_investigation_cases_resolution",
        "investigation_cases",
        ["resolution", "priority", "created_at"],
        unique=False,
        postgresql_where=sa.text("resolution IS NOT NULL"),
    )
    for statement in GRANTS:
        op.execute(statement)


def downgrade() -> None:
    op.drop_index(
        "ix_investigation_cases_resolution",
        table_name="investigation_cases",
        postgresql_where=sa.text("resolution IS NOT NULL"),
    )
    op.drop_constraint(
        op.f("ck_investigation_cases_resolution"), "investigation_cases", type_="check"
    )
    op.drop_column("investigation_cases", "resolution")
    op.drop_column("investigation_cases", "due_at")
    op.drop_index("ix_analysts_tenant_id", table_name="analysts")
    op.drop_table("analysts")
