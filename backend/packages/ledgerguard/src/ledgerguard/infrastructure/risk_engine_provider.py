"""Supplies the active risk engine: rules + policy from files, model from the registry.

Loaded lazily and cached. If loading fails (e.g. no model registered yet) the error is
kept and retried on the next call, so registering a model makes a running API ready
without a restart.

Hot activation (M12, ADR-048): ``watch`` asks the registry for the active version every
``interval_s`` seconds (one indexed single-row query) and, when it changed, loads the new
model and swaps the engine in one assignment. A request uses the engine it fetched, so
every decision is made, and recorded, with one consistent rules/model/policy triple;
requests after the swap get the new one. If the new model cannot be loaded the current
engine stays and the next tick retries. The thresholds come with the model
(``policy/by-model.yaml``, M16): a model not listed there uses the configured version.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

import structlog

from ledgerguard.application.ports import RiskEngineUnavailableError, UnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_policy, load_rules, policy_version_for
from ledgerguard.risk.engine import RiskEngine

log = structlog.get_logger(__name__)


class RiskEngineProvider:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        assets_dir: Path,
        rules_version: str,
        policy_version: str,
    ) -> None:
        self._uow_factory = uow_factory
        self._assets_dir = assets_dir
        self._rules_version = rules_version
        self._policy_version = policy_version
        self._engine: RiskEngine | None = None
        self._lock = asyncio.Lock()

    async def current(self) -> RiskEngine:
        if self._engine is not None:
            return self._engine
        async with self._lock:
            if self._engine is None:
                self._engine = await self._load()
            return self._engine

    async def refresh(self) -> bool:
        """Swap in the registry's active model if it changed. True if the engine changed."""
        async with self._uow_factory() as uow:
            version = await uow.models.active_version()
        engine = self._engine
        if version is None or engine is None or engine.model.version == version:
            # Nothing active (keep serving the last model) or not loaded yet (current()
            # loads lazily) or unchanged.
            return False
        async with self._lock:
            loaded = await self._load()
            previous, self._engine = self._engine, loaded
        log.info(
            "risk_engine.swapped",
            previous=previous.policy_version if previous else None,
            current=loaded.policy_version,
        )
        return True

    async def watch(self, interval_s: float, stop: asyncio.Event) -> None:
        """Call ``refresh`` every ``interval_s`` seconds until ``stop`` is set."""
        while not stop.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=interval_s)
                return
            try:
                await self.refresh()
            except Exception:
                log.warning("risk_engine.refresh_failed", exc_info=True)

    async def _load(self) -> RiskEngine:
        try:
            rules = load_rules(self._assets_dir, self._rules_version)
            async with self._uow_factory() as uow:
                model = await uow.models.get_active()
            if model is None:
                raise RiskEngineUnavailableError("no active model in model_registry")
            # Thresholds belong to a model (ADR-054): a swap or rollback also swaps them.
            policy = load_policy(
                self._assets_dir,
                policy_version_for(self._assets_dir, model.version, self._policy_version),
            )
        except RiskEngineUnavailableError:
            raise
        except Exception as exc:
            raise RiskEngineUnavailableError(f"{type(exc).__name__}: {exc}") from exc
        return RiskEngine(rules=rules, model=model, policy=policy)
