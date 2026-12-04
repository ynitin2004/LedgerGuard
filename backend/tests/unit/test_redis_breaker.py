"""Redis circuit breaker (M6, ADR-039): an outage costs one slow call per cooldown."""

from __future__ import annotations

import asyncio

import pytest

from ledgerguard.infrastructure.redis import RedisBreaker, RedisUnavailableError


def test_redis_breaker_fails_fast_during_cooldown_then_retries() -> None:
    now = [100.0]
    breaker = RedisBreaker(cooldown_s=2.0, clock=lambda: now[0])
    calls = []

    async def failing() -> int:
        calls.append("fail")
        raise ConnectionError("redis down")

    async def working() -> int:
        calls.append("ok")
        return 1

    async def scenario() -> None:
        with pytest.raises(RedisUnavailableError):  # translated: "Redis is down"
            await breaker.call(failing)
        assert breaker.is_open
        with pytest.raises(RedisUnavailableError):  # no network call while open
            await breaker.call(working)
        now[0] += 2.1
        assert await breaker.call(working) == 1  # half-open probe succeeds, closed again
        assert await breaker.call(working) == 1

    asyncio.run(scenario())
    assert calls == ["fail", "ok", "ok"]


def test_half_open_breaker_lets_exactly_one_probe_through() -> None:
    """While the single probe waits (a failing DNS lookup can take seconds), every other
    caller fails fast instead of piling up behind it."""
    now = [0.0]
    breaker = RedisBreaker(cooldown_s=1.0, clock=lambda: now[0])
    release = asyncio.Event()
    probes = []

    async def slow_probe() -> int:
        probes.append(1)
        await release.wait()
        return 1

    async def boom() -> int:
        raise TimeoutError

    async def scenario() -> None:
        with pytest.raises(RedisUnavailableError):
            await breaker.call(boom)
        now[0] = 5.0  # cooldown over: half-open
        probe = asyncio.create_task(breaker.call(slow_probe))
        await asyncio.sleep(0)
        for _ in range(10):
            with pytest.raises(RedisUnavailableError):
                await breaker.call(slow_probe)
        release.set()
        assert await probe == 1
        assert not breaker.is_open
        assert await breaker.call(slow_probe) == 1

    asyncio.run(scenario())
    assert len(probes) == 2  # the probe, then one normal call after recovery


def test_redis_errors_become_dependency_unavailable_without_a_breaker() -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError

    from ledgerguard.application.ports import DependencyUnavailableError
    from ledgerguard.infrastructure.redis import _direct

    async def down() -> int:
        raise RedisConnectionError("refused")

    with pytest.raises(DependencyUnavailableError):
        asyncio.run(_direct(down))


def test_call_deadline_bounds_a_hanging_probe() -> None:
    """A failing DNS lookup is not bounded by socket timeouts; the call deadline is."""
    breaker = RedisBreaker(cooldown_s=2.0, call_timeout_s=0.05)

    async def hangs() -> int:
        await asyncio.sleep(10)  # stands in for a getaddrinfo that takes seconds
        return 1

    async def scenario() -> float:
        loop = asyncio.get_running_loop()
        started = loop.time()
        with pytest.raises(RedisUnavailableError):
            await breaker.call(hangs)
        return loop.time() - started

    assert asyncio.run(scenario()) < 1.0
    assert breaker.is_open  # and the outage now trips the breaker like any failure
