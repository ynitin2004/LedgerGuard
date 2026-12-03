"""Webhook signing and retry schedule (pure).

Signature header (Stripe-style): ``LedgerGuard-Signature: t=<unix>,v1=<hex>`` where
``v1 = HMAC-SHA256(secret, f"{t}.{raw_body}")``. Receivers recompute it with their
secret, compare in constant time, and reject timestamps outside a tolerance window
(replay protection).

Per-endpoint secrets are *derived*, never stored: ``secret = HMAC(master_key, endpoint_id)``.
The database holds no signing secret; the master key lives only in the environment
(ADR-037).
"""

from __future__ import annotations

import hashlib
import hmac

SIGNATURE_HEADER = "LedgerGuard-Signature"
TOLERANCE_S = 300
# Delay before attempts 2..5 (seconds). Attempt 1 is immediate; after attempt 5 the
# delivery is dead (plan: max 5 attempts). Deterministic so the schedule is testable.
RETRY_SCHEDULE_S: tuple[int, ...] = (10, 60, 300, 1800)
MAX_ATTEMPTS = len(RETRY_SCHEDULE_S) + 1


def derive_secret(master_key: str, endpoint_id: str) -> str:
    digest = hmac.new(master_key.encode(), f"webhook:{endpoint_id}".encode(), hashlib.sha256)
    return "whsec_" + digest.hexdigest()


def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


def verify(secret: str, header: str, body: bytes, now: int, tolerance_s: int = TOLERANCE_S) -> bool:
    try:
        parts = dict(item.split("=", 1) for item in header.split(","))
        timestamp = int(parts["t"])
        received = parts["v1"]
    except (KeyError, ValueError):
        return False
    if abs(now - timestamp) > tolerance_s:
        return False
    expected = sign(secret, timestamp, body).split("v1=", 1)[1]
    return hmac.compare_digest(expected, received)


def retry_delay_s(attempt: int) -> int | None:
    """Delay after a failed ``attempt`` (1-based) before the next one; None = give up."""
    if attempt >= MAX_ATTEMPTS:
        return None
    return RETRY_SCHEDULE_S[attempt - 1]
