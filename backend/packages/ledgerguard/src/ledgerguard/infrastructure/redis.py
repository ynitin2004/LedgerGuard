"""Redis adapters: client factory, velocity windows (plan A8) and rate limiting.

Redis is never required for correctness. Every caller treats an exception as "Redis
unavailable" and degrades (Postgres fallback, fail-open rate limit), so the client
uses short timeouts and NO automatic retries: redis-py 8 defaults to 10 retries with
backoff, which would turn a Redis outage into slow requests instead of a fast fallback.

Timeouts alone are not enough: when the Redis host does not resolve (container gone,
DNS outage) every call first waits for a failing DNS lookup, which no socket timeout
bounds. The M6 chaos drill measured ~200 ms per request that way. ``RedisBreaker``
therefore skips Redis for a short cooldown after any failure, so an outage costs one
slow call per process per cooldown instead of every call.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from ledgerguard.application.ports import DependencyUnavailableError
from ledgerguard.risk.features import VELOCITY_1H, VELOCITY_5M, VelocityCounts

# Member that marks a window as complete (rebuilt from Postgres). Score 0 sits far
# outside any time window, so it is never counted or trimmed.
READY_MEMBER = "!ready"
WINDOW_TTL_S = int(VELOCITY_1H.total_seconds()) + 300


# Errors that mean "Redis is unreachable", as opposed to a bad command or bad data.
_UNREACHABLE: tuple[type[BaseException], ...] = (
    RedisConnectionError,
    RedisTimeoutError,
    TimeoutError,
    OSError,
)


class RedisUnavailableError(DependencyUnavailableError):
    """Redis is unreachable, or the breaker is open and the call was skipped."""


async def _direct[T](operation: Callable[[], Awaitable[T]]) -> T:
    try:
        return await operation()
    except _UNREACHABLE as exc:
        raise RedisUnavailableError(type(exc).__name__) from exc


class RedisBreaker:
    """Circuit breaker: after a failure, fail fast for ``cooldown_s``; then let exactly one
    probe through (half-open) while every other call keeps failing fast. A failed DNS
    lookup can take seconds, so letting all callers probe at once would stall them all.

    ``call_timeout_s`` bounds each call as a whole, DNS lookup included: socket timeouts
    start only after the address is resolved, and the M6 chaos drill measured probes
    stuck for ~4.8 s on a failing lookup (one per worker every cooldown = the p99)."""

    def __init__(
        self,
        cooldown_s: float = 2.0,
        clock: Callable[[], float] = time.monotonic,
        *,
        call_timeout_s: float | None = None,
    ) -> None:
        self._cooldown_s = cooldown_s
        self._call_timeout_s = call_timeout_s
        self._clock = clock
        self._open_until = 0.0
        self._probing = False

    @property
    def is_open(self) -> bool:
        return self._probing or self._clock() < self._open_until

    async def call[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        if self.is_open:
            raise RedisUnavailableError("redis circuit open")
        self._probing = self._open_until > 0.0  # after a trip, this call is the one probe
        try:
            async with asyncio.timeout(self._call_timeout_s):
                result = await _direct(operation)
        except TimeoutError as exc:
            self._open_until = self._clock() + self._cooldown_s
            raise RedisUnavailableError("redis call timed out") from exc
        except Exception:
            self._open_until = self._clock() + self._cooldown_s
            raise
        finally:
            self._probing = False
        self._open_until = 0.0
        return result


def create_redis(url: str, timeout_s: float) -> Redis:
    return Redis.from_url(
        url,
        socket_timeout=timeout_s,
        socket_connect_timeout=timeout_s,
        retry=Retry(NoBackoff(), 0),
        health_check_interval=0,
    )


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _us(at: datetime) -> int:
    """Exact integer epoch microseconds (Postgres precision; < 2**53, exact as a score)."""
    return (at - _EPOCH) // timedelta(microseconds=1)


# Atomically: if the window is complete, trim entries older than 1 h and return both
# counts; otherwise return nil (caller falls back to Postgres and rebuilds). All bounds
# arrive precomputed as integer strings: no arithmetic in Lua (its number formatting
# would round 16-digit timestamps).
# ARGV: 1 = now, 2 = now - 5 min, 3 = now - 1 h, 4 = ready member.
_COUNTS_LUA = """
if not redis.call('ZSCORE', KEYS[1], ARGV[4]) then return false end
redis.call('ZREMRANGEBYSCORE', KEYS[1], '(0', '(' .. ARGV[3])
return {
  redis.call('ZCOUNT', KEYS[1], '(' .. ARGV[2], ARGV[1]),
  redis.call('ZCOUNT', KEYS[1], '(' .. ARGV[3], ARGV[1])
}
"""


class RedisVelocityStore:
    """Per-customer sorted set of payment times (score = epoch ms, member = txn id).

    Completeness protocol: a window is trusted only if it contains READY_MEMBER, which
    is written by ``rebuild`` together with every payment Postgres knows about in the
    last hour. ``record`` always adds (creating a not-yet-ready key if needed), so a
    payment committed while a rebuild is in flight is never lost: rebuild and record
    are both unions. Window semantics match ``velocity_from_history`` exactly:
    ``now - window < created_at <= now``.
    """

    def __init__(self, redis: Redis, breaker: RedisBreaker | None = None) -> None:
        self._redis = redis
        self._counts = redis.register_script(_COUNTS_LUA)
        # The API passes a breaker (fail fast, fall back to Postgres); the feature-updater
        # does not, because it must keep retrying until the window is repaired.
        self._call = breaker.call if breaker else _direct

    @staticmethod
    def key(client_id: UUID, customer_token: str) -> str:
        return f"lg:vel:{client_id}:{customer_token}"

    async def counts(
        self, client_id: UUID, customer_token: str, now: datetime
    ) -> VelocityCounts | None:
        result = await self._call(
            lambda: self._counts(
                keys=[self.key(client_id, customer_token)],
                args=[
                    str(_us(now)),
                    str(_us(now - VELOCITY_5M)),
                    str(_us(now - VELOCITY_1H)),
                    READY_MEMBER,
                ],
            )
        )
        if result is None:
            return None
        last_5m, last_1h = (int(v) for v in result)
        return VelocityCounts(last_5m=last_5m, last_1h=last_1h)

    async def rebuild(
        self, client_id: UUID, customer_token: str, entries: list[tuple[str, datetime]]
    ) -> None:
        key = self.key(client_id, customer_token)
        mapping: dict[str, int] = {txn_id: _us(at) for txn_id, at in entries}
        mapping[READY_MEMBER] = 0
        await self._call(lambda: self._write(key, mapping))

    async def record(
        self, client_id: UUID, customer_token: str, transaction_id: str, at: datetime
    ) -> None:
        key = self.key(client_id, customer_token)
        await self._call(lambda: self._write(key, {transaction_id: _us(at)}))

    async def _write(self, key: str, mapping: dict[str, int]) -> None:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.zadd(key, mapping)
            pipe.expire(key, WINDOW_TTL_S)
            await pipe.execute()

    async def invalidate(self, client_id: UUID, customer_token: str) -> None:
        await self._call(lambda: self._redis.delete(self.key(client_id, customer_token)))


class RedisRateLimiter:
    """Fixed one-second window per API client. Fails open (plan A8): callers catch errors."""

    def __init__(
        self, redis: Redis, limit_per_second: int, breaker: RedisBreaker | None = None
    ) -> None:
        self._redis = redis
        self._limit = limit_per_second
        self._call = breaker.call if breaker else _direct

    @property
    def limit(self) -> int:
        return self._limit

    async def allow(self, client_id: UUID) -> bool:
        if self._limit <= 0:
            return True
        key = f"lg:rl:{client_id}:{int(time.time())}"
        count = await self._call(lambda: self._incr(key))
        return count <= self._limit

    async def _incr(self, key: str) -> int:
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.incr(key)
            pipe.expire(key, 2)
            count, _ = await pipe.execute()
        return int(count)
