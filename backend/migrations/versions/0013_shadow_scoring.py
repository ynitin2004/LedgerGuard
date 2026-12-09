"""M12: shadow model and shadow scores; activation time for rollback (ADR-048).

- ``model_registry.shadow``: at most one shadow model (partial unique index, like
  ``active``); a model is never both (CHECK).
- ``model_registry.activated_at``: when the row last became active, so rollback can find
  the previously active version. Backfilled from ``created_at`` for the active row only:
  earlier activations were never recorded, so on an existing database rollback has no
  target until the next activation.
- ``shadow_scores``: one row per (decision, shadow model). Append-only for the app role.
  Never read by the decision path: shadow scores are evidence, not inputs.
- Grants (ADR-017): the app role may set ``active``, ``shadow`` and ``activated_at``
  (admin endpoints run as it) and insert/select shadow scores.

Expand only. Revision ID: 0013
Revises: 0012
Create Date: 2026-12-09 13:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "model_registry",
        sa.Column("shadow", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "model_registry", sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE model_registry SET activated_at = created_at WHERE active")
    op.create_check_constraint(
        op.f("ck_model_registry_not_active_and_shadow"),
        "model_registry",
        "NOT (active AND shadow)",
    )
    op.create_index(
        "uq_model_registry_single_shadow",
        "model_registry",
        ["shadow"],
        unique=True,
        postgresql_where=sa.text("shadow"),
    )
    op.create_table(
        "shadow_scores",
        sa.Column("risk_decision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("score", sa.Numeric(6, 5), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("score >= 0 AND score <= 1", name=op.f("ck_shadow_scores_score_range")),
        sa.ForeignKeyConstraint(
            ["risk_decision_id"],
            ["risk_decisions.id"],
            name=op.f("fk_shadow_scores_risk_decision_id_risk_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["model_version"],
            ["model_registry.model_version"],
            name=op.f("fk_shadow_scores_model_version_model_registry"),
        ),
        sa.PrimaryKeyConstraint("risk_decision_id", "model_version", name=op.f("pk_shadow_scores")),
    )
    # Comparisons read one model's scores over a time window.
    op.create_index(
        "ix_shadow_scores_model_version_created_at",
        "shadow_scores",
        ["model_version", "created_at"],
    )
    for statement in GRANTS:
        op.execute(statement)


GRANTS = (
    "GRANT SELECT, INSERT ON shadow_scores TO ledgerguard_app",
    "REVOKE UPDATE, DELETE, TRUNCATE ON shadow_scores FROM ledgerguard_app",
    "GRANT UPDATE (shadow, activated_at) ON model_registry TO ledgerguard_app",
)


def downgrade() -> None:
    op.execute("REVOKE UPDATE (shadow, activated_at) ON model_registry FROM ledgerguard_app")
    op.drop_index("ix_shadow_scores_model_version_created_at", table_name="shadow_scores")
    op.drop_table("shadow_scores")
    op.drop_index("uq_model_registry_single_shadow", table_name="model_registry")
    op.drop_constraint(
        op.f("ck_model_registry_not_active_and_shadow"), "model_registry", type_="check"
    )
    op.drop_column("model_registry", "activated_at")
    op.drop_column("model_registry", "shadow")
