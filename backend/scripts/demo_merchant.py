"""Demo merchant: live synthetic payments, scripted attacks and truth labels (ADR-055).

    uv run python scripts/demo_merchant.py setup                 # once: new client + history
    uv run python scripts/demo_merchant.py run                   # waits for the console switch
    uv run python scripts/demo_merchant.py run --start 15        # or starts sending at once

``setup`` generates device-enabled synthetic payments on seed 21 (no model was trained or
evaluated on it) for ``--customers`` customers, ending ``--live-hours`` from now. Everything
before now becomes a new API client's history (owner connection, as seed_history.py
does); the rest is the live stream, kept with its ground truth in
``data/demo-merchant/`` (git-ignored, with the client's API key). The key is never printed.

``run`` is a merchant like any other: it sends the live stream through
``POST /v1/transactions`` at ``--rate`` payments per second while the console's switch is
on (``/v1/demo``, Redis ``lg:demo:run``), and stops on its own when the switch expires.
Attacks requested from the console are sent at once, whatever the switch:

- ``card_testing``: one customer, six 1-3 USD payments at a new digital-goods merchant,
  about 1.5 s apart (VELOCITY_5M from the fifth).
- ``account_takeover``: one customer, a new device and a new merchant in a category they
  never used, at about 30x their usual amount, then a 12,000 USD payment (HIGH_AMOUNT_ABS).
- ``device_ring``: one new device used by six different customers within seconds
  (SHARED_DEVICE from the fourth).

Every fraud (the stream's own and every attack payment) is reported back through
``POST /v1/outcomes`` after ``--label-delay`` seconds: a chargeback for the stream's frauds,
``confirmed_fraud`` for attacks. That is how the Models page can show precision and
recall for this tenant. Legitimate payments get no outcome, as in practice.

Time is compressed (a day of payments in under an hour), so this is a demo, not a
benchmark; benchmarks stay in BENCHMARK.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from redis.exceptions import RedisError
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.api_clients import register_api_client
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.models import TransactionRow
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.demo import RedisDemoControl
from ledgerguard.infrastructure.redis import create_redis
from ledgerguard.synthetic import SyntheticConfig, SyntheticTxn, generate

STATE_DIR = Path(__file__).resolve().parents[1] / "data" / "demo-merchant"
BATCH = 5000
SEED = 21
ATTACK_MCC = {"card_testing": "5815", "account_takeover": "5944", "device_ring": "5732"}


# --- setup ------------------------------------------------------------------------------
async def _insert_history(name: str, history: list[SyntheticTxn]) -> tuple[str, str, str]:
    engine = create_async_engine(get_settings().owner_database_url)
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
    return str(issued.client.id), str(issued.client.tenant_id), issued.raw_key


def _attack_pool(history: list[SyntheticTxn]) -> list[dict[str, Any]]:
    """Established, legitimate USD customers: the victims of the scripted attacks."""
    by_customer: dict[str, list[SyntheticTxn]] = {}
    for t in history:
        by_customer.setdefault(t.customer_token, []).append(t)
    pool = []
    for token, txns in by_customer.items():
        if len(txns) < 12 or any(t.is_fraud for t in txns) or txns[0].currency != "USD":
            continue
        pool.append(
            {
                "token": token,
                "median": int(statistics.median(t.amount_minor for t in txns)),
                "mccs": sorted({t.merchant_category for t in txns}),
            }
        )
    return pool


def setup(args: argparse.Namespace) -> None:
    state_file = STATE_DIR / "state.json"
    if state_file.exists() and not args.force:
        sys.exit(f"{state_file} exists; pass --force to create a new demo merchant")
    now = datetime.now(UTC)
    config = SyntheticConfig(
        seed=SEED,
        customers=args.customers,
        devices=True,
        device_rings=max(10, args.customers // 75),
        end=now + timedelta(hours=args.live_hours),
    )
    txns = generate(config)
    history = [t for t in txns if t.created_at < now]
    live = [t for t in txns if t.created_at >= now]
    client_id, tenant_id, key = asyncio.run(_insert_history(args.name, history))
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with (STATE_DIR / "live.jsonl").open("w", encoding="utf-8") as out:
        for t in live:
            out.write(
                json.dumps(
                    {
                        "merchant_id": t.merchant_id,
                        "merchant_category": t.merchant_category,
                        "customer_token": t.customer_token,
                        "amount_minor": t.amount_minor,
                        "currency": t.currency,
                        "device_id": t.device_id,
                        "is_fraud": t.is_fraud,
                        "pattern": t.pattern,
                    }
                )
                + "\n"
            )
    state = {
        "name": args.name,
        "client_id": client_id,
        "tenant_id": tenant_id,
        "api_key": key,
        "created_at": now.isoformat(),
        "position": 0,
        "attack_pool": _attack_pool(history),
    }
    state_file.write_text(json.dumps(state, indent=1), encoding="utf-8")
    frauds = sum(t.is_fraud for t in live)
    print(f"client {client_id}, tenant {tenant_id}")
    print(f"{len(history)} history rows; {len(live)} live payments ({frauds} fraud)")
    print(f"state in {state_file} (git-ignored; holds the API key)")
    print(f"set LG_DEMO_TENANT_ID={tenant_id} for the API")


# --- run --------------------------------------------------------------------------------
@dataclass
class Tally:
    sent: int = 0
    decisions: Counter[str] = field(default_factory=Counter)
    labels_reported: int = 0
    attacks: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=5))
    errors: int = 0
    scorecard: Counter[str] = field(default_factory=Counter)


class DemoMerchant:
    def __init__(self, args: argparse.Namespace, state: dict[str, Any]) -> None:
        self.args = args
        self.state = state
        self.live = [
            json.loads(line)
            for line in (STATE_DIR / "live.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        self.tally = Tally()
        self.labels: list[tuple[float, str, str]] = []  # (due, transaction id, kind)
        self.rng = random.Random()  # noqa: S311 - simulation, not cryptography
        self.http = httpx.AsyncClient(
            base_url=args.api_url, timeout=10, headers={"X-API-Key": state["api_key"]}
        )

    async def pay(self, body: dict[str, Any], is_fraud: bool, label_kind: str) -> str:
        resp = await self.http.post(
            "/v1/transactions",
            json={k: v for k, v in body.items() if v is not None},
            headers={"Idempotency-Key": f"demo-{uuid4().hex}"},
        )
        if resp.status_code != 201:
            self.tally.errors += 1
            print(f"payment refused: HTTP {resp.status_code} {resp.text[:160]}", flush=True)
            return "error"
        data = resp.json()
        self.tally.sent += 1
        self.tally.decisions[data["decision"]] += 1
        truth = "fraud" if is_fraud else "legit"
        self.tally.scorecard[f"{truth}_sent"] += 1
        self.tally.scorecard[f"{truth}_{data['decision']}"] += 1
        if is_fraud:
            due = time.monotonic() + self.args.label_delay
            self.labels.append((due, data["id"], label_kind))
        return str(data["decision"])

    async def report_due_labels(self) -> None:
        now = time.monotonic()
        due = [x for x in self.labels if x[0] <= now]
        self.labels = [x for x in self.labels if x[0] > now]
        for _, transaction_id, kind in due:
            resp = await self.http.post(
                "/v1/outcomes",
                json={
                    "transaction_id": transaction_id,
                    "kind": kind,
                    "occurred_at": datetime.now(UTC).isoformat(),
                    "reference": f"demo-{kind}-{transaction_id}",
                },
                headers={"Idempotency-Key": f"demo-outcome-{transaction_id}"},
            )
            if resp.status_code in (200, 201):
                self.tally.labels_reported += 1
            else:
                self.tally.errors += 1
                print(f"outcome refused: HTTP {resp.status_code} {resp.text[:160]}", flush=True)

    def victims(self, n: int) -> list[dict[str, Any]]:
        pool: list[dict[str, Any]] = self.state["attack_pool"]
        return self.rng.sample(pool, k=min(n, len(pool)))

    async def attack(self, kind: str) -> None:
        tag = uuid4().hex[:6]
        decisions: Counter[str] = Counter()
        if kind == "card_testing":
            (victim,) = self.victims(1)
            for _ in range(6):
                body = {
                    "merchant_id": f"m_ct_{tag}",
                    "merchant_category": ATTACK_MCC[kind],
                    "customer_token": victim["token"],
                    "amount_minor": self.rng.randint(100, 300),
                    "currency": "USD",
                }
                decisions[await self.pay(body, True, "confirmed_fraud")] += 1
                await asyncio.sleep(1.5)
        elif kind == "account_takeover":
            (victim,) = self.victims(1)
            device = f"dev_ato_{tag}"
            amounts = [min(victim["median"] * 30, 950_000), 1_200_000]
            for amount in amounts:
                body = {
                    "merchant_id": f"m_ato_{tag}",
                    "merchant_category": ATTACK_MCC[kind],
                    "customer_token": victim["token"],
                    "amount_minor": amount,
                    "currency": "USD",
                    "device_id": device,
                }
                decisions[await self.pay(body, True, "confirmed_fraud")] += 1
                await asyncio.sleep(2.0)
        elif kind == "device_ring":
            device = f"dev_ring_{tag}"
            for victim in self.victims(6):
                body = {
                    "merchant_id": f"m_ring_{tag}",
                    "merchant_category": ATTACK_MCC[kind],
                    "customer_token": victim["token"],
                    "amount_minor": self.rng.randint(30_000, 90_000),
                    "currency": "USD",
                    "device_id": device,
                }
                decisions[await self.pay(body, True, "confirmed_fraud")] += 1
                await asyncio.sleep(1.0)
        else:
            print(f"unknown attack {kind!r} ignored", flush=True)
            return
        self.tally.attacks.appendleft(
            {
                "kind": kind,
                "at": datetime.now(UTC).isoformat(),
                "payments": sum(decisions.values()),
                "decisions": dict(decisions),
            }
        )
        print(f"attack {kind}: {dict(decisions)}", flush=True)

    def save_position(self) -> None:
        (STATE_DIR / "state.json").write_text(json.dumps(self.state, indent=1), encoding="utf-8")

    async def run(self) -> None:
        settings = get_settings()
        redis = create_redis(settings.redis_url, 2.0)
        control = RedisDemoControl(redis)
        if self.args.start:
            await control.start_now(self.args.start)
        interval = 1.0 / self.args.rate
        print(f"demo merchant ready: {len(self.live)} live payments, at {self.state['position']}")
        try:
            while True:
                try:
                    await self.tick(control, interval)
                except (RedisError, httpx.HTTPError) as exc:
                    # A dropped Redis or API connection must not end a demo: wait, retry.
                    self.tally.errors += 1
                    print(f"retrying after {type(exc).__name__}: {exc}", flush=True)
                    await asyncio.sleep(3.0)
        finally:
            self.save_position()
            await self.http.aclose()
            await redis.aclose()

    async def tick(self, control: RedisDemoControl, interval: float) -> None:
        """One step: report status, run a queued attack, post due labels, send a payment."""
        started = time.monotonic()
        running = await control.is_running()
        await control.report(
            {
                "rate_per_s": self.args.rate if running else 0.0,
                "sent": self.tally.sent,
                "decisions": dict(self.tally.decisions),
                "labels_reported": self.tally.labels_reported,
                "scorecard": dict(self.tally.scorecard),
                "attacks": list(self.tally.attacks),
                "errors": self.tally.errors,
            }
        )
        kind = await control.next_attack()
        if kind is not None:
            await self.attack(kind)
        await self.report_due_labels()
        if running:
            position = self.state["position"] % len(self.live)
            item = dict(self.live[position])
            is_fraud = bool(item.pop("is_fraud"))
            item.pop("pattern")
            await self.pay(item, is_fraud, "chargeback")
            self.state["position"] = position + 1
            if self.state["position"] % 50 == 0:
                self.save_position()
            await asyncio.sleep(max(0.0, interval - (time.monotonic() - started)))
        else:
            await asyncio.sleep(1.0)


def run(args: argparse.Namespace) -> None:
    state_file = STATE_DIR / "state.json"
    if not state_file.exists():
        sys.exit(f"{state_file} missing; run 'demo_merchant.py setup' first")
    state = json.loads(state_file.read_text(encoding="utf-8"))
    try:
        asyncio.run(DemoMerchant(args, state).run())
    except KeyboardInterrupt:
        print("stopped")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_setup = sub.add_parser("setup", help="new API client with history and a live stream")
    p_setup.add_argument("--name", default="demo-merchant")
    p_setup.add_argument("--customers", type=int, default=3000)
    p_setup.add_argument("--live-hours", type=float, default=24.0)
    p_setup.add_argument("--force", action="store_true")
    p_run = sub.add_parser("run", help="send traffic while the console switch is on")
    p_run.add_argument("--api-url", default="http://127.0.0.1:8000")
    p_run.add_argument("--rate", type=float, default=2.0, help="payments per second")
    p_run.add_argument("--label-delay", type=float, default=60.0, help="seconds")
    p_run.add_argument("--start", type=int, metavar="MINUTES", help="switch on at once")
    args = parser.parse_args()
    setup(args) if args.command == "setup" else run(args)


if __name__ == "__main__":
    main()
