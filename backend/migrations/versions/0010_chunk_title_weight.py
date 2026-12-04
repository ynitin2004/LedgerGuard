"""M8.1: weight the document title above the chunk text in lexical search (ADR-044).

- ``chunks.title``: the parent document's title, backfilled from ``documents``.
- ``chunks.tsv`` is regenerated as title (weight A) || text (weight B), like
  ``documents.tsv`` in M7. A generated column's expression cannot be altered, so the
  column and its GIN index are dropped and re-created (derived data; nothing is lost).
- No new grant: the app role's table-level SELECT covers the new column.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-04 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tsv(expression: str) -> None:
    op.drop_index("ix_chunks_tsv", table_name="chunks", postgresql_using="gin")
    op.drop_column("chunks", "tsv")
    op.add_column(
        "chunks",
        sa.Column(
            "tsv", postgresql.TSVECTOR(), sa.Computed(expression, persisted=True), nullable=False
        ),
    )
    op.create_index("ix_chunks_tsv", "chunks", ["tsv"], unique=False, postgresql_using="gin")


def upgrade() -> None:
    op.add_column("chunks", sa.Column("title", sa.Text(), nullable=True))
    op.execute(
        "UPDATE chunks SET title = documents.title FROM documents "
        "WHERE documents.source_key = chunks.source_key"
    )
    op.alter_column("chunks", "title", nullable=False)
    _tsv(
        "setweight(to_tsvector('english'::regconfig, title), 'A') || "
        "setweight(to_tsvector('english'::regconfig, text), 'B')"
    )


def downgrade() -> None:
    _tsv("to_tsvector('english'::regconfig, text)")
    op.drop_column("chunks", "title")
