"""M12 model registry on real Postgres: shadow model, activation, rollback order, and the
app role's rights on shadow scores (ADR-048, ADR-017). Since ADR-054 a tree model may decide."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator

import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.ports import ModelRoleError, UnknownModelError
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.risk.model import LogisticModel
from ledgerguard.risk.tree_model import TreeEnsembleModel
from tests.pg import REPO_ROOT, Database, api_client, migrated_database, owner_query, register_model

pytestmark = pytest.mark.integration

SECRET = "integration-jwt-secret-0123456789abcdef0123"
TREE = REPO_ROOT / "models" / "lgbm-v3.json"
LR_V2 = REPO_ROOT / "models" / "lr-v2.json"


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:  # lr-v1 registered and active
        asyncio.run(register_model(database, TREE, activate=False, shadow=True))
        asyncio.run(register_model(database, LR_V2, activate=False))
        yield database


def admin_headers() -> dict[str, str]:
    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": "root",
        "exp": int(time.time()) + 600,
        "app_metadata": {"role": "admin"},
    }
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


def test_the_shadow_model_loads_as_a_tree_for_scoring_and_replay(db: Database) -> None:
    async def scenario() -> None:
        engine = create_async_engine(db.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            async with factory() as uow:
                shadow = await uow.models.get_shadow()
                assert isinstance(shadow, TreeEnsembleModel)
                assert shadow.version == "v3"
                active = await uow.models.get_active()
                assert isinstance(active, LogisticModel)
                assert active.version == "v1"
            async with factory() as uow:
                replayed = await uow.models.get("v3")  # replay loads trees too (ADR-054)
                assert isinstance(replayed, TreeEnsembleModel)
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_activation_of_an_unknown_version_is_a_404_and_the_list_shows_roles(
    db: Database,
) -> None:
    async def scenario() -> None:
        async with api_client(db, jwt_secret=SECRET) as http:
            refused = await http.post("/v1/admin/models/v99/activate", headers=admin_headers())
            assert refused.status_code == 404
            items = (await http.get("/v1/admin/models", headers=admin_headers())).json()["items"]
        roles = {m["model_version"]: (m["active"], m["shadow"]) for m in items}
        assert roles == {"v1": (True, False), "v2": (False, False), "v3": (False, True)}
        audited = await owner_query(
            db, "SELECT count(*) FROM audit_events WHERE action = 'model.activate'"
        )
        assert audited == [(0,)]

    asyncio.run(scenario())


def test_one_shadow_at_most_and_never_both_active_and_shadow(db: Database) -> None:
    async def scenario() -> None:
        with pytest.raises(IntegrityError):  # partial unique index
            await owner_query(
                db, "UPDATE model_registry SET shadow = true WHERE model_version='v2'"
            )
        with pytest.raises(IntegrityError):  # CHECK
            await owner_query(db, "UPDATE model_registry SET shadow = true WHERE active")

    asyncio.run(scenario())


def test_unknown_versions_and_shadowing_the_active_model_keep_the_shadow(db: Database) -> None:
    async def scenario() -> None:
        engine = create_async_engine(db.owner_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            async with factory() as uow:
                with pytest.raises(UnknownModelError):
                    await uow.models.activate("v99")
                with pytest.raises(UnknownModelError):
                    await uow.models.set_shadow("v99")
                with pytest.raises(ModelRoleError):
                    await uow.models.set_shadow("v1")  # v1 is active
                shadow = await uow.models.get_shadow()
                assert shadow is not None
                assert shadow.version == "v3"
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_activation_order_gives_the_rollback_target() -> None:
    # Its own database: this test changes which model is active.
    with migrated_database() as db:
        asyncio.run(register_model(db, TREE, activate=False, shadow=True))
        asyncio.run(register_model(db, LR_V2, activate=False))
        asyncio.run(_activation_order(db))


async def _activation_order(db: Database) -> None:
    engine = create_async_engine(db.owner_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        async with factory() as uow:
            await uow.models.set_shadow("v2")  # an LR shadow, then activated
            await uow.commit()
        async with factory() as uow:
            await uow.models.activate("v2")
            await uow.commit()
        async with factory() as uow:
            active = await uow.models.get_active()
            assert active is not None
            assert active.version == "v2"
            assert await uow.models.get_shadow() is None  # activation ends shadowing
            assert await uow.models.previously_active() == "v1"
            await uow.models.activate("v1")
            await uow.commit()
        async with factory() as uow:
            assert await uow.models.previously_active() == "v2"
            await uow.models.activate("v3")  # the tree shadow decides (ADR-054)
            await uow.commit()
        async with factory() as uow:
            active = await uow.models.get_active()
            assert isinstance(active, TreeEnsembleModel)
            assert active.version == "v3"
            assert await uow.models.get_shadow() is None
            assert await uow.models.previously_active() == "v1"
    finally:
        await engine.dispose()


def test_the_app_role_appends_shadow_scores_and_cannot_change_them(db: Database) -> None:
    async def scenario() -> None:
        engine = create_async_engine(db.app_url)
        try:
            async with engine.begin() as conn:
                with pytest.raises(DBAPIError, match="permission denied"):
                    await conn.execute(text("DELETE FROM shadow_scores"))
            async with engine.begin() as conn:
                with pytest.raises(DBAPIError, match="permission denied"):
                    await conn.execute(text("UPDATE shadow_scores SET score = 0"))
            async with engine.begin() as conn:
                with pytest.raises(DBAPIError, match="permission denied"):
                    await conn.execute(text("TRUNCATE shadow_scores"))
            # INSERT is exercised by the shadow-scorer worker's tests.
        finally:
            await engine.dispose()

    asyncio.run(scenario())
