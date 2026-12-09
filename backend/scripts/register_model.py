"""Register a model artifact in model_registry (and optionally make it active or shadow).

    uv run python scripts/register_model.py models/lr-v1.json --activate
    uv run python scripts/register_model.py models/lgbm-v3.json --shadow   # M12

A tree model (``algo: lightgbm``) can only be the shadow model: it scores decisions
after the fact and never decides (ADR-048); ``--activate`` refuses it.

Connects as the schema owner. Versions are immutable: registering an existing version
with different contents fails; re-registering identical contents is a no-op (and can
still activate it). Every running API process picks up a newly active model within
LG_MODEL_REFRESH_S seconds (M12); scripts/activate_model.py switches or rolls back.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.ports import ModelNotServableError, ModelRoleError
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_any_model_file
from ledgerguard.risk.tree_model import ScoringModel

ROOT = Path(__file__).resolve().parents[1]


def _repo_relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


async def register(
    model: ScoringModel,
    artifact_path: str,
    activate: bool,
    database_url: str,
    shadow: bool = False,
) -> str:
    trained_raw = model.training.get("trained_at")
    trained_at = datetime.fromisoformat(trained_raw) if trained_raw else datetime.now(UTC)

    engine = create_async_engine(database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        async with factory() as uow:
            existing = await uow.models.get_any(model.version)
            if existing is not None and existing.sha256() != model.sha256():
                raise SystemExit(
                    f"model {model.version} is already registered with different contents; "
                    "versions are immutable, train a new version instead"
                )
            if existing is None:
                await uow.models.register(
                    model,
                    artifact_path=artifact_path,
                    trained_at=trained_at,
                    activate=activate,
                    shadow=shadow,
                )
                status = "registered"
            else:
                if activate:
                    await uow.models.activate(model.version)
                elif shadow:
                    await uow.models.set_shadow(model.version)
                status = "already registered"
            await uow.commit()
    finally:
        await engine.dispose()
    role = " and active" if activate else " and shadow" if shadow else ""
    return f"{model.version} {status}{role} (sha256 {model.sha256()})"


def main() -> None:
    parser = argparse.ArgumentParser(description="Register a model artifact.")
    parser.add_argument("artifact", type=Path)
    role = parser.add_mutually_exclusive_group()
    role.add_argument("--activate", action="store_true", help="decide new payments with it")
    role.add_argument("--shadow", action="store_true", help="score decisions in shadow (M12)")
    args = parser.parse_args()
    model = load_any_model_file(args.artifact)
    try:
        message = asyncio.run(
            register(
                model,
                _repo_relative(args.artifact),
                args.activate,
                get_settings().owner_database_url,
                shadow=args.shadow,
            )
        )
    except ModelNotServableError as exc:
        raise SystemExit(f"{exc}: register it with --shadow instead") from exc
    except ModelRoleError as exc:
        raise SystemExit(str(exc)) from exc
    sys.stdout.write(message + "\n")


if __name__ == "__main__":
    main()
