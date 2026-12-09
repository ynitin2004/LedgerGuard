"""M13: outcomes and labels (ADR-051).

- ``labels``: one row per outcome of a payment (chargeback, confirmed fraud or
  legitimate, refund, dispute opened, analyst disposition). The label follows from the
  kind (CHECK); only an analyst disposition carries its own, and only analysts write
  those. ``available_at`` is when the platform learned the outcome (server time for live
  outcomes); ``occurred_at`` when it happened. ``external_id`` is unique per client and
  source, so a resent outcome is recognised.
- Grants (ADR-017): append-only for the app role, like ``shadow_scores``: a correction
  is a new row.

Expand only. Revision ID: 0014
Revises: 0013
Create Date: 2026-12-09 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "labels",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("client_id", sa.UUID(), nullable=False),
        sa.Column("transaction_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('chargeback', 'confirmed_fraud', 'confirmed_legit', 'refund', "
            "'dispute_opened', 'analyst_disposition')",
            name=op.f("ck_labels_kind"),
        ),
        sa.CheckConstraint(
            "source IN ('merchant', 'analyst', 'generator')", name=op.f("ck_labels_source")
        ),
        sa.CheckConstraint(
            "(kind IN ('chargeback', 'confirmed_fraud') AND label IS NOT DISTINCT FROM 'fraud') "
            "OR (kind = 'confirmed_legit' AND label IS NOT DISTINCT FROM 'legit') "
            "OR (kind IN ('refund', 'dispute_opened') AND label IS NULL) "
            "OR (kind = 'analyst_disposition' AND label IS NOT NULL "
            "AND label IN ('fraud', 'legit'))",
            name=op.f("ck_labels_label_matches_kind"),
        ),
        sa.CheckConstraint(
            "available_at >= occurred_at", name=op.f("ck_labels_available_after_occurred")
        ),
        sa.CheckConstraint(
            "(source = 'analyst') = (kind = 'analyst_disposition')",
            name=op.f("ck_labels_analyst_source"),
        ),
        sa.ForeignKeyConstraint(
            ["client_id"], ["api_clients.id"], name=op.f("fk_labels_client_id_api_clients")
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_labels_transaction_id_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_labels")),
        sa.UniqueConstraint("client_id", "source", "external_id", name=op.f("uq_labels_client_id")),
    )
    # Dataset builder and metrics: one client's labels up to a cut-off.
    op.create_index("ix_labels_client_id_available_at", "labels", ["client_id", "available_at"])
    op.create_index("ix_labels_transaction_id", "labels", ["transaction_id"])
    for statement in GRANTS:
        op.execute(statement)


GRANTS = (
    "GRANT SELECT, INSERT ON labels TO ledgerguard_app",
    "REVOKE UPDATE, DELETE, TRUNCATE ON labels FROM ledgerguard_app",
)


def downgrade() -> None:
    op.drop_index("ix_labels_transaction_id", table_name="labels")
    op.drop_index("ix_labels_client_id_available_at", table_name="labels")
    op.drop_table("labels")
