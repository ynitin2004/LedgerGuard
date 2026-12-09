"""Simulated outcomes: chargebacks, confirmed frauds, refunds (M13, ADR-051).

    # A new client with 120 days of history and the outcomes that have arrived by now:
    uv run python scripts/simulate_outcomes.py history --name m13 --days 120

    # Outcomes for live payments, through POST /v1/outcomes on a scaled clock:
    LG_OUTCOME_API_KEY=<key> uv run python scripts/simulate_outcomes.py live \\
        --labels evals/results/m12-shadow-labels.jsonl --day-seconds 10

Rates and delays come from ``ledgerguard.synthetic_outcomes`` (80 % of frauds charged back
after 3-25 days, 15 % confirmed after 1-3, 5 % never labelled; 0.3 % of legitimate
payments charged back anyway, 2 % refunded).

``history`` generates device-enabled synthetic payments ending now (seed 13 by default:
no model was trained or evaluated on it), inserts them for a new API client as the
owner (as ``seed_history.py`` does), and inserts each outcome whose time has come as a
``generator`` label with that time as ``occurred_at`` and ``available_at``. Outcomes still
in the future are counted, not inserted: as of now they have not happened. ``--truth``
writes every payment's ground truth to a file (never to the platform), so
``model_metrics.py --truth`` can show how far the label-based metrics are from the truth.

``live`` reads a ground-truth file (``drive_shadow_traffic.py --labels``: one JSON object
per line with ``transaction_id`` and ``is_fraud``) and posts each outcome when its delay,
scaled by ``--day-seconds`` per simulated day, has passed. The server sets
``available_at``; ``occurred_at`` is the time of posting. The key is read from the
environment variable named by ``--api-key-env`` and never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.api_clients import register_api_client
from ledgerguard.config import get_settings
from ledgerguard.domain.labels import Label, LabelSource, label_for
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.models import LabelRow, TransactionRow
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.synthetic import SyntheticConfig, generate
from ledgerguard.synthetic_outcomes import SimulatedOutcome, simulate_outcomes

BATCH = 5000


async def history(
    name: str,
    customers: int,
    days: int,
    seed: int,
    outcome_seed: int,
    database_url: str,
    truth: Path | None = None,
) -> str:
    now = datetime.now(UTC)
    txns = [
        t
        for t in generate(
            SyntheticConfig(seed=seed, customers=customers, days=days, end=now, devices=True)
        )
        if t.created_at < now
    ]
    ids = [uuid4() for _ in txns]
    outcomes = simulate_outcomes([t.is_fraud for t in txns], seed=outcome_seed)
    arrived = [o for o in outcomes if txns[o.index].created_at + o.delay <= now]
    engine = create_async_engine(database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        issued = await register_api_client(factory, name=name)
        client_id: UUID = issued.client.id
        payments: list[dict[str, Any]] = [
            {
                "id": ids[i],
                "client_id": client_id,
                "merchant_id": t.merchant_id,
                "merchant_category": t.merchant_category,
                "customer_token": t.customer_token,
                "amount_minor": t.amount_minor,
                "currency": t.currency,
                "status": t.status,
                "created_at": t.created_at,
                "device_id": t.device_id,
            }
            for i, t in enumerate(txns)
        ]
        labels: list[dict[str, Any]] = []
        for o in arrived:
            at = txns[o.index].created_at + o.delay
            label = label_for(o.kind)
            labels.append(
                {
                    "client_id": client_id,
                    "transaction_id": ids[o.index],
                    "kind": o.kind.value,
                    "label": None if label is None else label.value,
                    "source": LabelSource.GENERATOR.value,
                    "external_id": f"gen-{o.kind.value}-{ids[o.index]}",
                    "occurred_at": at,
                    "available_at": at,
                }
            )
        async with engine.begin() as conn:
            for i in range(0, len(payments), BATCH):
                await conn.execute(insert(TransactionRow), payments[i : i + BATCH])
            for i in range(0, len(labels), BATCH):
                await conn.execute(insert(LabelRow), labels[i : i + BATCH])
    finally:
        await engine.dispose()
    if truth is not None:
        truth.parent.mkdir(parents=True, exist_ok=True)
        with truth.open("w", encoding="utf-8") as out:
            for i, t in enumerate(txns):
                record = {"transaction_id": str(ids[i]), "is_fraud": t.is_fraud}
                out.write(json.dumps(record) + "\n")
    frauds = sum(t.is_fraud for t in txns)
    kinds = Counter(o.kind.value for o in arrived)
    pending = len(outcomes) - len(arrived)
    wrong = sum(
        1 for o in arrived if not txns[o.index].is_fraud and label_for(o.kind) is Label.FRAUD
    )
    return (
        f"client_id: {client_id}\n"
        f"payments: {len(txns)} over {days} days ({frauds} fraud), seed {seed}\n"
        f"outcomes arrived: {len(arrived)} {dict(sorted(kinds.items()))}; "
        f"wrong fraud labels (friendly fraud): {wrong}\n"
        f"outcomes not arrived yet (after now, not inserted): {pending}\n"
    )


def live_plan(records: list[dict[str, Any]], seed: int) -> list[tuple[str, SimulatedOutcome]]:
    """(transaction id, outcome) in the order they become due."""
    outcomes = simulate_outcomes([bool(r["is_fraud"]) for r in records], seed=seed)
    return sorted(
        ((str(records[o.index]["transaction_id"]), o) for o in outcomes),
        key=lambda p: p[1].delay,
    )


async def post_outcomes(
    http: httpx.AsyncClient,
    api_key: str,
    plan: list[tuple[str, SimulatedOutcome]],
    *,
    day_seconds: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Counter[str]:
    """Post each outcome once its scaled delay has passed. Running it again records
    nothing twice: the idempotency key and the reference come from the transaction and the
    kind, so a repeat is a 409 (the new ``occurred_at`` makes the body differ)."""
    counts: Counter[str] = Counter()
    started = time.monotonic()
    for transaction_id, o in plan:
        due = o.delay.total_seconds() / 86_400 * day_seconds
        await sleep(max(0.0, due - (time.monotonic() - started)))
        reference = f"sim-{o.kind.value}-{transaction_id}"
        resp = await http.post(
            "/v1/outcomes",
            json={
                "transaction_id": transaction_id,
                "kind": o.kind.value,
                "occurred_at": datetime.now(UTC).isoformat(),
                "reference": reference,
            },
            headers={"X-API-Key": api_key, "Idempotency-Key": reference},
        )
        counts[f"{o.kind.value}:{resp.status_code}"] += 1
    return counts


async def live(labels: Path, api_url: str, api_key: str, day_seconds: float, seed: int) -> str:
    with labels.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    plan = live_plan(records, seed)
    async with httpx.AsyncClient(base_url=api_url, timeout=10) as http:
        counts = await post_outcomes(http, api_key, plan, day_seconds=day_seconds)
    return f"payments: {len(records)}; posted (kind:status): {dict(sorted(counts.items()))}\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulated payment outcomes (M13).")
    sub = parser.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("history", help="new client: history plus the outcomes arrived by now")
    h.add_argument("--name", default="m13")
    h.add_argument("--customers", type=int, default=2000)
    h.add_argument("--days", type=int, default=120)
    h.add_argument("--seed", type=int, default=13, help="payments; no model saw seed 13")
    h.add_argument("--outcome-seed", type=int, default=51)
    h.add_argument(
        "--truth",
        type=Path,
        default=None,
        help="write each payment's ground truth here (JSON lines; for model_metrics --truth)",
    )
    lv = sub.add_parser("live", help="post outcomes for live payments on a scaled clock")
    lv.add_argument("--labels", type=Path, required=True)
    lv.add_argument("--api-url", default="http://127.0.0.1:8000")
    lv.add_argument("--api-key-env", default="LG_OUTCOME_API_KEY")
    lv.add_argument("--day-seconds", type=float, default=10.0)
    lv.add_argument("--outcome-seed", type=int, default=51)
    args = parser.parse_args()
    if args.mode == "history":
        out = asyncio.run(
            history(
                args.name,
                args.customers,
                args.days,
                args.seed,
                args.outcome_seed,
                get_settings().owner_database_url,
                args.truth,
            )
        )
    else:
        key = os.environ.get(args.api_key_env)
        if not key:
            raise SystemExit(f"set {args.api_key_env} to the client's API key")
        out = asyncio.run(live(args.labels, args.api_url, key, args.day_seconds, args.outcome_seed))
    sys.stdout.write(out)


if __name__ == "__main__":
    main()
