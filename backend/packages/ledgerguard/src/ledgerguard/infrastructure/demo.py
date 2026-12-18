"""Redis-backed demo merchant control (ADR-055). Shared by the API and the simulator.

Keys (all under ``lg:demo:``):
- ``run``: present while the simulator should send traffic; expires at the end time.
- ``attacks``: list of queued attack requests (JSON), popped by the simulator.
- ``cooldown``: set for ATTACK_COOLDOWN_S after each attack request.
- ``status``: the simulator's last report (JSON); expires quickly, so a missing key means
  the simulator is offline.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis

from ledgerguard.application.demo import (
    ATTACK_COOLDOWN_S,
    MAX_RUN_MINUTES,
    AttackCoolingDownError,
    AttackKind,
    AttackRecord,
    DemoStatus,
)

RUN_KEY = "lg:demo:run"
ATTACKS_KEY = "lg:demo:attacks"
COOLDOWN_KEY = "lg:demo:cooldown"
STATUS_KEY = "lg:demo:status"
STATUS_TTL_S = 15


def _text(raw: bytes | str | None) -> str | None:
    if raw is None:
        return None
    return raw.decode() if isinstance(raw, bytes) else raw


class RedisDemoControl:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    # --- console side (API) -------------------------------------------------------------
    async def status(self) -> DemoStatus:
        run = _text(await self._redis.get(RUN_KEY))
        report = _text(await self._redis.get(STATUS_KEY))
        cooldown = int(await self._redis.ttl(COOLDOWN_KEY))
        pending = int(await self._redis.llen(ATTACKS_KEY))
        data: dict[str, Any] = json.loads(report) if report else {}
        until = datetime.fromisoformat(json.loads(run)["until"]) if run else None
        return DemoStatus(
            simulator_online=report is not None,
            running=run is not None,
            running_until=until,
            rate_per_s=float(data.get("rate_per_s", 0.0)),
            sent=int(data.get("sent", 0)),
            decisions={str(k): int(v) for k, v in data.get("decisions", {}).items()},
            labels_reported=int(data.get("labels_reported", 0)),
            scorecard={str(k): int(v) for k, v in data.get("scorecard", {}).items()},
            attacks=[
                AttackRecord(
                    kind=str(a["kind"]),
                    at=datetime.fromisoformat(a["at"]),
                    payments=int(a["payments"]),
                    decisions={str(k): int(v) for k, v in a["decisions"].items()},
                )
                for a in data.get("attacks", [])
            ],
            pending_attacks=pending,
            cooldown_s=max(cooldown, 0),
        )

    async def start(self, minutes: int, requested_by: str) -> DemoStatus:
        minutes = max(1, min(minutes, MAX_RUN_MINUTES))
        until = datetime.now(UTC) + timedelta(minutes=minutes)
        body = json.dumps({"until": until.isoformat(), "by": requested_by})
        await self._redis.set(RUN_KEY, body, ex=minutes * 60)
        return await self.status()

    async def stop(self, requested_by: str) -> DemoStatus:
        await self._redis.delete(RUN_KEY)
        return await self.status()

    async def request_attack(self, kind: AttackKind, requested_by: str) -> DemoStatus:
        if not await self._redis.set(COOLDOWN_KEY, requested_by, ex=ATTACK_COOLDOWN_S, nx=True):
            raise AttackCoolingDownError(max(int(await self._redis.ttl(COOLDOWN_KEY)), 1))
        at = datetime.now(UTC).isoformat()
        await self._redis.lpush(ATTACKS_KEY, json.dumps({"kind": kind, "at": at}))
        return await self.status()

    # --- simulator side -----------------------------------------------------------------
    async def is_running(self) -> bool:
        return bool(await self._redis.exists(RUN_KEY))

    async def start_now(self, minutes: int) -> None:
        await self.start(minutes, "demo_merchant --start")

    async def next_attack(self) -> str | None:
        raw = _text(await self._redis.rpop(ATTACKS_KEY))  # type: ignore[arg-type]
        if raw is None:
            return None
        kind = json.loads(raw).get("kind")
        return str(kind) if kind else None

    async def report(self, status: dict[str, Any]) -> None:
        await self._redis.set(STATUS_KEY, json.dumps(status, default=str), ex=STATUS_TTL_S)
