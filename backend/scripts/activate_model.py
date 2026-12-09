"""Activate a model version, or roll back to the previous one (M12, ADR-048). Audited.

    uv run python scripts/activate_model.py --version v2 --operator alice
    uv run python scripts/activate_model.py --rollback --operator alice

Every running API process picks the change up within ``LG_MODEL_REFRESH_S`` seconds
(default 5) without a restart. The same operations are on the admin API
(``POST /v1/admin/models/{version}/activate``, ``POST /v1/admin/models/rollback``); this
script is for operators without an admin token. Connects as the schema owner; the audit
event's actor is ``operator:<name>``. A tree model (shadow only) is refused.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.analyst import activate_model, rollback_model
from ledgerguard.application.ports import ModelNotServableError
from ledgerguard.config import get_settings
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory


async def run(version: str | None, operator: str, database_url: str) -> str:
    engine = create_async_engine(database_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        actor = f"operator:{operator}"
        if version is None:
            target = await rollback_model(factory, actor, None)
            if target is None:
                raise SystemExit("no earlier active model version to roll back to")
            return f"rolled back: {target} is active"
        if not await activate_model(factory, actor, version, None):
            raise SystemExit(f"model {version} is not registered")
        return f"{version} is active"
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Activate or roll back the risk model.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--version", help="the version to activate, e.g. v2")
    target.add_argument(
        "--rollback",
        action="store_true",
        help="reactivate the most recently active other version (twice = back again)",
    )
    parser.add_argument("--operator", required=True, help="your name, for the audit log")
    args = parser.parse_args()
    settings = get_settings()
    try:
        message = asyncio.run(run(args.version, args.operator, settings.owner_database_url))
    except ModelNotServableError as exc:
        raise SystemExit(f"{exc}: tree models can only be the shadow model") from exc
    sys.stdout.write(
        f"{message}; API processes switch within {settings.model_refresh_s:g} s\n"
        if settings.model_refresh_s > 0
        else f"{message}; restart the API processes to use it\n"
    )


if __name__ == "__main__":
    main()
