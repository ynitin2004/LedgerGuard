"""RiskEngineProvider hot swap (M12): swaps on a new active version, keeps serving the
current engine when the new one cannot load, and stops cleanly."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import TracebackType
from typing import Self

import pytest
from pydantic import ValidationError

from ledgerguard.application.ports import RiskEngineUnavailableError
from ledgerguard.infrastructure.risk_assets import load_any_model_file, load_model_file
from ledgerguard.infrastructure.risk_engine_provider import RiskEngineProvider
from ledgerguard.risk.tree_model import ScoringModel
from tests.helpers import make_settings

ROOT = Path(__file__).resolve().parents[2]
V1 = load_model_file(ROOT / "models" / "lr-v1.json")
V2 = load_model_file(ROOT / "models" / "lr-v2.json")
V3 = load_any_model_file(ROOT / "models" / "lgbm-v3.json")


class Registry:
    def __init__(self) -> None:
        self.active: ScoringModel | None = V1
        self.broken = False
        self.version_reads = 0

    async def active_version(self) -> str | None:
        self.version_reads += 1
        return self.active.version if self.active else None

    async def get_active(self) -> ScoringModel | None:
        if self.broken:
            raise ValueError("artifact does not match its sha256")
        return self.active


class Uow:
    def __init__(self, models: Registry) -> None:
        self.models = models

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None


def _provider(registry: Registry) -> RiskEngineProvider:
    return RiskEngineProvider(lambda: Uow(registry), ROOT, "1.1", "1.1")  # type: ignore[arg-type]


def test_swaps_to_the_new_active_model_and_ignores_no_change() -> None:
    registry = Registry()
    provider = _provider(registry)

    async def scenario() -> None:
        first = await provider.current()
        assert first.policy_version == "rules@1.1+model@v1+thresholds@1.1"
        assert await provider.refresh() is False  # unchanged
        registry.active = V2
        assert await provider.refresh() is True
        assert (await provider.current()).policy_version == "rules@1.1+model@v2+thresholds@1.1"
        registry.active = None
        assert await provider.refresh() is False  # nothing active: keep the last model
        assert (await provider.current()).model is V2

    asyncio.run(scenario())


@pytest.mark.parametrize("value", [0.01, 0.099])
def test_a_refresh_interval_below_100_ms_is_refused(value: float) -> None:
    with pytest.raises(ValidationError):
        make_settings(model_refresh_s=value)
    assert make_settings(model_refresh_s=0).model_refresh_s == 0  # off


def test_a_model_that_cannot_load_leaves_the_current_engine_serving() -> None:
    registry = Registry()
    provider = _provider(registry)

    async def scenario() -> None:
        await provider.current()
        registry.active, registry.broken = V2, True
        with pytest.raises(RiskEngineUnavailableError):
            await provider.refresh()
        assert (await provider.current()).model is V1

    asyncio.run(scenario())


def test_watch_survives_failed_refreshes_and_stops_when_asked() -> None:
    registry = Registry()
    provider = _provider(registry)

    async def scenario() -> None:
        await provider.current()
        registry.active, registry.broken = V2, True
        stop = asyncio.Event()
        task = asyncio.create_task(provider.watch(0.01, stop))
        await asyncio.sleep(0.1)
        assert registry.version_reads >= 2  # kept polling after failures
        assert (await provider.current()).model is V1
        registry.broken = False
        await asyncio.sleep(0.1)
        assert (await provider.current()).model is V2
        stop.set()
        await asyncio.wait_for(task, timeout=1)

    asyncio.run(scenario())


def test_a_switch_and_a_rollback_each_serve_the_thresholds_paired_with_the_model() -> None:
    """ADR-054 section 1, gate 4: v3 is paired with thresholds 1.2 in policy/by-model.yaml;
    v2 is not listed, so it serves the configured 1.1, before and after the round trip."""
    registry = Registry()
    registry.active = V2
    provider = _provider(registry)

    async def scenario() -> None:
        assert (await provider.current()).policy_version == "rules@1.1+model@v2+thresholds@1.1"
        registry.active = V3
        assert await provider.refresh() is True
        engine = await provider.current()
        assert engine.policy_version == "rules@1.1+model@v3+thresholds@1.2"
        assert (engine.policy.review_threshold, engine.policy.decline_threshold) == (0.05, 0.375)
        registry.active = V2  # rollback
        assert await provider.refresh() is True
        engine = await provider.current()
        assert engine.policy_version == "rules@1.1+model@v2+thresholds@1.1"
        assert (engine.policy.review_threshold, engine.policy.decline_threshold) == (0.125, 0.8)

    asyncio.run(scenario())
