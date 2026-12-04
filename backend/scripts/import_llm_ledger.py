"""Carry the LLM spend ledger to a new machine, so the $2 budget is not reset.

    uv run python scripts/import_llm_ledger.py                 # import docs/handoff/llm_usage.csv
    uv run python scripts/import_llm_ledger.py --export FILE   # write this machine's paid rows

The ledger (``llm_usage``) lives in the local Postgres volume, not in git. A fresh database
would start at $0 and the budget guard would allow another full $2. The export holds only
paid rows: no prompts, keys or personal data, and ``case_id`` is cleared because the cases
it points to are not carried over. The import is idempotent (rows are keyed by ``id``) and
runs as the schema owner (``LG_MIGRATION_DATABASE_URL``).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from ledgerguard.config import get_settings

DEFAULT = Path(__file__).resolve().parents[2] / "docs" / "handoff" / "llm_usage.csv"
FIELDS = [
    "id",
    "provider",
    "model",
    "prompt_version",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "outcome",
    "created_at",
]
SELECT_PAID = text(
    "SELECT id, provider, model, prompt_version, input_tokens, output_tokens, cost_usd, "
    "outcome, created_at FROM llm_usage WHERE cost_usd > 0 ORDER BY created_at"
)
INSERT = text(
    "INSERT INTO llm_usage (id, provider, model, prompt_version, input_tokens, output_tokens, "
    "cost_usd, outcome, created_at) VALUES (:id, :provider, :model, :prompt_version, "
    ":input_tokens, :output_tokens, :cost_usd, :outcome, :created_at) "
    "ON CONFLICT (id) DO NOTHING"
)


async def _total(conn: AsyncConnection) -> Decimal:
    result = await conn.execute(text("SELECT COALESCE(SUM(cost_usd), 0) FROM llm_usage"))
    return Decimal(result.scalar_one())


async def run(path: Path, export: bool) -> None:
    engine = create_async_engine(get_settings().owner_database_url)
    try:
        async with engine.begin() as conn:
            if export:
                rows = await conn.execute(SELECT_PAID)
                with path.open("w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    w.writerow(FIELDS)
                    w.writerows(rows.all())
                print(f"exported to {path}; ledger total ${await _total(conn):.6f}")
                return
            before = await _total(conn)
            with path.open(encoding="utf-8") as fh:
                records = [
                    {
                        **r,
                        "id": UUID(r["id"]),
                        "input_tokens": int(r["input_tokens"]),
                        "output_tokens": int(r["output_tokens"]),
                        "cost_usd": Decimal(r["cost_usd"]),
                        "created_at": datetime.fromisoformat(r["created_at"]),
                    }
                    for r in csv.DictReader(fh)
                ]
            for record in records:
                await conn.execute(INSERT, record)
            after = await _total(conn)
            print(f"{len(records)} row(s) in file; ledger total ${before:.6f} -> ${after:.6f}")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--export", action="store_true", help="write instead of read")
    args = parser.parse_args()
    asyncio.run(run(args.file, args.export))


if __name__ == "__main__":
    main()
