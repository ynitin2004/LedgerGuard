"""Send a sample of real IEEE-CIS payments through the live API, for the console (demo only).

    uv run python -I scripts/demo_ieee_payments.py --data data/ieee-cis --api-key-file FILE
        [--count 1500]

Reads ``train_transaction.csv`` of the Kaggle competition ``ieee-fraud-detection``
(downloaded by the user under its rules: non-commercial use, no redistribution;
``backend/data/`` is git-ignored). The payments go into the LOCAL database of a demo API
client only; never load them into a shared or deployed environment.

Mapping (the same stand-ins as ``evaluate_real_data.py``, ADR-054):
- customer = ``card1``-``card6`` + ``addr1``, hashed into an opaque token;
- merchant = ``ProductCD`` (``ieee_W``, ``ieee_C``, ...); MCC 5999 (the dataset has none);
- amount = ``TransactionAmt`` in USD cents;
- no device, IP or email: the dataset's device fields are shared by thousands of payers and
  would fire the shared-device rule on everything.

The API stamps each payment with the current time, so payments months apart would arrive
seconds apart and trip the velocity rules. To avoid that artefact, the sample takes **one
payment per customer**: the latest ``--count`` distinct customers of the file (the end of the
time-ordered data). Each customer is therefore new to the platform.

Printed: decisions, and how many of the reviewed and declined payments the dataset labels
as fraud (aggregates only; no row is printed or written).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

CUSTOMER_COLUMNS = ("card1", "card2", "card3", "card4", "card5", "card6", "addr1")
MCC = "5999"


def _file(data: Path, name: str) -> Path:
    path = data / name
    return path / name if path.is_dir() else path


def sample(data: Path, count: int) -> list[dict[str, Any]]:
    """The last ``count`` distinct customers' latest payment, oldest first."""
    rows: list[tuple[str, str, str, str, int]] = []
    with _file(data, "train_transaction.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        head = next(reader)
        at = {c: i for i, c in enumerate(head)}
        customer_at = [at[c] for c in CUSTOMER_COLUMNS]
        for row in reader:
            rows.append(
                (
                    row[at["TransactionID"]],
                    "|".join(row[i] for i in customer_at),
                    row[at["ProductCD"]],
                    row[at["TransactionAmt"]],
                    int(row[at["isFraud"]]),
                )
            )
    picked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for txn_id, customer, product, amount, label in reversed(rows):
        if customer in seen:
            continue
        seen.add(customer)
        minor = round(float(amount) * 100)
        if minor <= 0:
            continue
        token = "ieee_" + hashlib.sha256(customer.encode()).hexdigest()[:16]
        picked.append(
            {
                "id": txn_id,
                "label": label,
                "body": {
                    "merchant_id": f"ieee_{product}",
                    "merchant_category": MCC,
                    "customer_token": token,
                    "amount_minor": minor,
                    "currency": "USD",
                },
            }
        )
        if len(picked) == count:
            break
    picked.reverse()
    return picked


async def send(
    base: str, key: str, payments: list[dict[str, Any]], concurrency: int
) -> list[tuple[int, str | None]]:
    """POST each payment; returns (label, decision or None on failure) in order."""
    gate = asyncio.Semaphore(concurrency)
    results: list[tuple[int, str | None]] = [(p["label"], None) for p in payments]

    async with httpx.AsyncClient(base_url=base, timeout=30.0) as http:

        async def one(i: int, p: dict[str, Any]) -> None:
            async with gate:
                r = await http.post(
                    "/v1/transactions",
                    json=p["body"],
                    headers={"X-API-Key": key, "Idempotency-Key": f"ieee-{p['id']}"},
                )
            if r.status_code in (200, 201):
                results[i] = (p["label"], r.json().get("decision"))
            else:
                sys.stderr.write(f"payment {i}: HTTP {r.status_code}\n")

        await asyncio.gather(*(one(i, p) for i, p in enumerate(payments)))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument(
        "--api-key-file", type=Path, required=True, help="file with an 'api_key:' line"
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--count", type=int, default=1500)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()

    key = next(
        line.split(":", 1)[1].strip()
        for line in args.api_key_file.read_text(encoding="utf-8").splitlines()
        if line.startswith("api_key:")
    )
    payments = sample(args.data, args.count)
    results = asyncio.run(send(args.base_url, key, payments, args.concurrency))

    decisions = Counter(d for _, d in results)
    fraud = Counter(d for label, d in results if label == 1)
    print(f"sent {len(payments)} payments (one per customer), failed {decisions.pop(None, 0)}")
    print(f"labelled fraud in the sample: {sum(label for label, _ in results)}")
    for decision in ("approve", "review", "decline"):
        n, f = decisions.get(decision, 0), fraud.get(decision, 0)
        print(f"  {decision:8s} {n:6d}   of them labelled fraud: {f}")


if __name__ == "__main__":
    main()
