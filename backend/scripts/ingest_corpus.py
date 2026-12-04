"""Sync the retrieval corpus into Postgres: documents, chunks for every chunker, embeddings.

    uv run python scripts/ingest_corpus.py              # everything (needs the rag group)
    uv run python scripts/ingest_corpus.py --no-embed   # documents + lexical chunks only

Same as ``python -m apps.worker rag-ingest``. Idempotent: only new or changed chunks are
embedded. Runs as the schema owner (``LG_MIGRATION_DATABASE_URL``): the app role may only
read the corpus.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for apps.worker

from apps.worker.__main__ import main

if __name__ == "__main__":
    main(["rag-ingest", *sys.argv[1:]])
