"""Show everything a dashboard action wrote for one case (M9 walkthrough, ADR-038/045).

    uv run python scripts/show_case_trail.py <case-id>

Prints, from Postgres:
- the decision history of the case's payment (the engine's decision, then any analyst
  override, appended as a new row, never an update)
- the case actions (append-only)
- the audit events
- the `transaction.decision_overridden` outbox event and whether it was published
  (webhooks to the merchant fan out from it)

Read-only; runs as the app role.
"""

from __future__ import annotations

import argparse
import asyncio
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.config import get_settings

QUERIES = {
    "decision history (append-only)": (
        "SELECT d.created_at, d.decision, d.policy_version, d.reason_codes "
        "FROM risk_decisions d JOIN investigation_cases c ON c.transaction_id = d.transaction_id "
        "WHERE c.id = CAST(:id AS uuid) ORDER BY d.created_at"
    ),
    "case actions": (
        "SELECT created_at, action, actor_role, from_status, to_status, note "
        "FROM case_actions WHERE case_id = CAST(:id AS uuid) ORDER BY created_at"
    ),
    "audit events": (
        "SELECT created_at, actor, action, metadata FROM audit_events "
        "WHERE resource_type = 'investigation_case' AND resource_id = :id "
        "ORDER BY created_at"
    ),
    "override events (outbox)": (
        "SELECT o.created_at, o.event_type, o.published_at IS NOT NULL AS published "
        "FROM outbox_events o JOIN investigation_cases c "
        "ON o.aggregate_id = CAST(c.transaction_id AS text) "
        "WHERE c.id = CAST(:id AS uuid) AND o.event_type = 'transaction.decision_overridden' "
        "ORDER BY o.created_at"
    ),
}


async def show(case_id: UUID) -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as conn:
            for title, sql in QUERIES.items():
                rows = (await conn.execute(text(sql), {"id": str(case_id)})).all()
                print(f"\n== {title}: {len(rows)}")
                for row in rows:
                    print("  " + " | ".join("" if v is None else str(v) for v in row))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("case_id", type=UUID)
    asyncio.run(show(parser.parse_args().case_id))


if __name__ == "__main__":
    main()
