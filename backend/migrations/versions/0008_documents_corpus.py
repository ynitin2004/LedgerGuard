"""M7: the retrieval corpus (ADR-040).

- ``documents``: one handbook section, glossary entry or case note per row, with a stored
  generated ``tsvector`` (title weighted A, body B) and a GIN index for the baseline search.
  A new, empty table, so the index is built inline. No ``vector`` extension (ADR-006).
- The app role may only read it; the corpus is written by the owner (ADR-017).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-04 08:02:09.533657+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source_key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("corpus_version", sa.Text(), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "setweight(to_tsvector('english'::regconfig, title), 'A') || "
                "setweight(to_tsvector('english'::regconfig, body), 'B')",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('handbook', 'glossary', 'case_note')", name=op.f("ck_documents_kind")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("source_key", name=op.f("uq_documents_source_key")),
    )
    op.create_index("ix_documents_tsv", "documents", ["tsv"], unique=False, postgresql_using="gin")
    op.execute("GRANT SELECT ON documents TO ledgerguard_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT ON documents FROM ledgerguard_app")
    op.drop_index("ix_documents_tsv", table_name="documents", postgresql_using="gin")
    op.drop_table("documents")
