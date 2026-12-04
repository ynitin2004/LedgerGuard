"""M8: retrieval chunks (ADR-041).

- ``chunks``: one row per chunk per chunker (none/fixed/recursive/semantic side by side),
  a generated ``tsvector`` with a GIN index for lexical search, and the embedding as a
  plain ``real[]`` that is scored in memory (pgvector not justified, ADR-040). Deleting
  a document deletes its chunks.
- The app role may only read it (ADR-017).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-04 08:30:51.507470+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chunks",
        sa.Column("chunker", sa.Text(), nullable=False),
        sa.Column("chunk_id", sa.Text(), nullable=False),
        sa.Column("source_key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english'::regconfig, text)", persisted=True),
            nullable=False,
        ),
        sa.Column("embedding", postgresql.ARRAY(sa.REAL()), nullable=True),
        sa.Column("embedding_model", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_key"],
            ["documents.source_key"],
            name=op.f("fk_chunks_source_key_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("chunker", "chunk_id", name=op.f("pk_chunks")),
    )
    op.create_index("ix_chunks_source_key", "chunks", ["source_key"], unique=False)
    op.create_index("ix_chunks_tsv", "chunks", ["tsv"], unique=False, postgresql_using="gin")
    op.execute("GRANT SELECT ON chunks TO ledgerguard_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT ON chunks FROM ledgerguard_app")
    op.drop_index("ix_chunks_tsv", table_name="chunks", postgresql_using="gin")
    op.drop_index("ix_chunks_source_key", table_name="chunks")
    op.drop_table("chunks")
