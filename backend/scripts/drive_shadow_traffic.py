"""Labelled synthetic traffic through the real API, for the shadow comparison (M12).

    uv run python scripts/drive_shadow_traffic.py --labels evals/results/m12-shadow-labels.jsonl

1. Generates device-enabled synthetic data on a seed no model was trained or evaluated
   on (default 12; training and ADR-048's evaluation used 7-11), ending now.
2. Creates a new API client and inserts everything before the last ``--live-hours`` as
   its history (owner connection, as seed_history.py does, device IDs included).
3. Posts the last ``--live-hours`` of payments, in order, to ``POST /v1/transactions``:
   real decisions, outbox events, and shadow scores from the shadow-scorer worker.
4. Writes each live payment's ground truth (fraud or not, pattern) to ``--labels``,
   keyed by transaction ID. Labels never enter the platform: they stay in that file
   until M13 brings label ingestion.

Caveats, reported with the results:
- Time is compressed: a day of payments is sent in minutes, so velocity windows see
  more payments than they would have in real time.
- A live payment's outcome is unknown when the next one is decided (status
  ``evaluated``, never failed), so the failure features see only the seeded history.
The API key is created here and never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.api_clients import register_api_client
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.models import TransactionRow
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.synthetic import SyntheticConfig, SyntheticTxn, generate

BATCH = 5000


async def _seed(name: str, history: list[SyntheticTxn], database_url: str) -> tuple[str, str]:
    engine = create_async_engine(database_url)
    try:
        issued = await register_api_client(
            SqlAlchemyUnitOfWorkFactory(create_session_factory(engine)), name=name
        )
        rows: list[dict[str, Any]] = [
            {
                "client_id": issued.client.id,
                "merchant_id": t.merchant_id,
                "merchant_category": t.merchant_category,
                "customer_token": t.customer_token,
                "amount_minor": t.amount_minor,
                "currency": t.currency,
                "status": t.status,
                "device_id": t.device_id,
                "created_at": t.created_at,
            }
            for t in history
        ]
        async with engine.begin() as conn:
            for i in range(0, len(rows), BATCH):
                await conn.execute(insert(TransactionRow), rows[i : i + BATCH])
    finally:
        await engine.dispose()
    return str(issued.client.id), issued.raw_key


async def _drive(
    api_url: str, key: str, live: list[SyntheticTxn], rate: float, labels: Path
) -> dict[str, int]:
    counts: dict[str, int] = {}
    interval = 1.0 / rate
    async with httpx.AsyncClient(base_url=api_url, timeout=10) as http:
        with labels.open("w", encoding="utf-8") as out:
            for i, t in enumerate(live):
                started = time.monotonic()
                body: dict[str, Any] = {
                    "merchant_id": t.merchant_id,
                    "merchant_category": t.merchant_category,
                    "customer_token": t.customer_token,
                    "amount_minor": t.amount_minor,
                    "currency": t.currency,
                }
                if t.device_id:
                    body["device_id"] = t.device_id
                resp = await http.post(
                    "/v1/transactions",
                    json=body,
                    headers={"X-API-Key": key, "Idempotency-Key": f"shadow-{i}"},
                )
                if resp.status_code != 201:
                    raise SystemExit(f"payment {i}: HTTP {resp.status_code} {resp.text[:200]}")
                data = resp.json()
                counts[data["decision"]] = counts.get(data["decision"], 0) + 1
                record = {
                    "transaction_id": data["id"],
                    "is_fraud": t.is_fraud,
                    "pattern": t.pattern,
                    "amount_minor": t.amount_minor,
                    "currency": t.currency,
                    "has_device": t.device_id is not None,
                }
                out.write(json.dumps(record) + "\n")
                if (i + 1) % 1000 == 0:
                    sys.stdout.write(f"  {i + 1}/{len(live)} posted\n")
                    sys.stdout.flush()
                await asyncio.sleep(max(0.0, interval - (time.monotonic() - started)))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--name", default="m12-shadow")
    parser.add_argument("--seed", type=int, default=12)
    parser.add_argument("--customers", type=int, default=10_000)
    parser.add_argument("--device-rings", type=int, default=150)
    parser.add_argument("--live-hours", type=float, default=24.0)
    parser.add_argument("--rate", type=float, default=40.0, help="payments per second (max)")
    args = parser.parse_args()

    now = datetime.now(UTC)
    config = SyntheticConfig(
        seed=args.seed,
        customers=args.customers,
        devices=True,
        device_rings=args.device_rings,
        end=now,
    )
    txns = [t for t in generate(config) if t.created_at < now]
    cutoff = now - timedelta(hours=args.live_hours)
    history = [t for t in txns if t.created_at < cutoff]
    live = [t for t in txns if t.created_at >= cutoff]
    frauds = sum(t.is_fraud for t in live)
    sys.stdout.write(
        f"seed {args.seed}: {len(history)} history rows, {len(live)} live payments "
        f"({frauds} fraud)\n"
    )
    client_id, key = asyncio.run(_seed(args.name, history, get_settings().owner_database_url))
    sys.stdout.write(f"client {client_id} seeded; posting live payments\n")
    args.labels.parent.mkdir(parents=True, exist_ok=True)
    counts = asyncio.run(_drive(args.api_url, key, live, args.rate, args.labels))
    sys.stdout.write(f"decisions: {json.dumps(counts, sort_keys=True)}\n")
    sys.stdout.write(f"client_id: {client_id}\nlabels: {args.labels}\n")


if __name__ == "__main__":
    main()
