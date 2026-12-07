"""Send risky demo payments to the running API, so the real pipeline opens cases (M9).

    uv run python scripts/demo_payments.py --api-key <key> [--customers 3] [--url URL]

For each customer: five quick small payments (velocity review from the fifth on) and one
very large payment (declined). Payments go over HTTP to the running API, so cases open the
same way as in production: transactional outbox -> Redpanda -> investigator worker ->
summary (mock LLM unless the workers run with a real provider). Needs the API and the
`workers` compose profile running. Prints the decisions; the cases appear in the dashboard
within a few seconds.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from uuid import uuid4

import httpx

AMOUNTS = [300, 300, 300, 300, 300, 1_200_000]  # minor units (USD cents)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--api-key", required=True, help="merchant API key (seed / api-client)")
    parser.add_argument("--customers", type=int, default=3)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    decisions: Counter[str] = Counter()
    with httpx.Client(base_url=args.url, timeout=10.0) as http:
        for _ in range(args.customers):
            customer = f"cus_m9_{uuid4().hex[:8]}"
            for i, amount in enumerate(AMOUNTS):
                resp = http.post(
                    "/v1/transactions",
                    json={
                        "merchant_id": "m_demo",
                        "merchant_category": "5732",
                        "customer_token": customer,
                        "amount_minor": amount,
                        "currency": "USD",
                    },
                    headers={"X-API-Key": args.api_key, "Idempotency-Key": f"{customer}-{i}"},
                )
                if resp.is_error:
                    sys.exit(f"API returned {resp.status_code}: {resp.text[:300]}")
                decisions[resp.json()["decision"]] += 1
    print(f"{sum(decisions.values())} payments: {dict(decisions)}")
    print("review and decline payments open cases via outbox -> Redpanda -> investigator")


if __name__ == "__main__":
    main()
