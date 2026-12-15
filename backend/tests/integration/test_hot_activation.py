"""M12 hot activation and rollback (ADR-048): two API processes on one database both
switch model without a restart; every switch is audited."""

from __future__ import annotations

import asyncio
import itertools
import time
from collections.abc import Iterator

import httpx
import jwt
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.analyst import activate_model
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.pg import REPO_ROOT, Database, api_client, migrated_database, new_client, owner_query
from tests.pg import register_model as register

pytestmark = pytest.mark.integration

SECRET = "integration-jwt-secret-0123456789abcdef0123"
REFRESH_S = 0.2


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:  # lr-v1 active
        asyncio.run(register(database, REPO_ROOT / "models" / "lr-v2.json", activate=False))
        asyncio.run(
            register(database, REPO_ROOT / "models" / "lgbm-v3.json", activate=False, shadow=True)
        )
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


class Payer:
    def __init__(self, key: str) -> None:
        self.key = key
        self.n = 0

    async def model(self, http: httpx.AsyncClient) -> str:
        """The model version this process decides with now (from a real payment)."""
        self.n += 1
        resp = await http.post(
            "/v1/transactions",
            json={
                "merchant_id": "m_1",
                "merchant_category": "5411",
                "customer_token": f"cus_{self.n}",
                "amount_minor": 1_000,
                "currency": "USD",
            },
            headers={"X-API-Key": self.key, "Idempotency-Key": f"hot-{self.n}"},
        )
        assert resp.status_code == 201, resp.text
        policy: str = resp.json()["policy_version"]
        return policy.split("+")[1]


async def _until(payer: Payer, http: httpx.AsyncClient, want: str) -> float:
    start = time.monotonic()
    while (got := await payer.model(http)) != want:
        assert time.monotonic() - start < 5, f"still {got}, wanted {want}"
        await asyncio.sleep(REFRESH_S / 2)
    return time.monotonic() - start


def test_both_processes_switch_and_roll_back_without_a_restart(db: Database) -> None:
    async def scenario() -> None:
        payer = Payer((await new_client(db, "hot")).raw_key)
        opts = {"jwt_secret": SECRET, "model_refresh_s": REFRESH_S}
        async with api_client(db, **opts) as one, api_client(db, **opts) as two:
            assert await payer.model(one) == "model@v1"
            assert await payer.model(two) == "model@v1"

            activated = await one.post("/v1/admin/models/v2/activate", headers=admin_headers())
            assert activated.status_code == 200
            assert activated.json()["takes_effect"] == f"within {REFRESH_S:g} s"
            for http in (one, two):  # the other process too, without a restart
                await _until(payer, http, "model@v2")

            rolled = await two.post("/v1/admin/models/rollback", headers=admin_headers())
            assert rolled.status_code == 200
            assert rolled.json()["model_version"] == "v1"
            for http in (one, two):
                await _until(payer, http, "model@v1")

            # Since ADR-054 the tree model may decide; a rollback returns to v1.
            tree = await one.post("/v1/admin/models/v3/activate", headers=admin_headers())
            assert tree.status_code == 200
            for http in (one, two):
                await _until(payer, http, "model@v3")
            back = await two.post("/v1/admin/models/rollback", headers=admin_headers())
            assert back.json()["model_version"] == "v1"
            for http in (one, two):
                await _until(payer, http, "model@v1")

        audit = await owner_query(
            db,
            "SELECT actor, action, resource_id, metadata->>'previous' FROM audit_events "
            "WHERE resource_type = 'model' ORDER BY created_at",
        )
        assert audit == [
            ("user:root", "model.activate", "v2", "v1"),
            ("user:root", "model.rollback", "v1", "v2"),
            ("user:root", "model.activate", "v3", "v1"),
            ("user:root", "model.rollback", "v1", "v3"),
        ]
        # Each stored decision names the model that made it, so replay stays exact.
        rows = await owner_query(db, "SELECT model_version, policy_version FROM risk_decisions")
        assert {m for m, _ in rows} == {"v1", "v2", "v3"}
        assert all(f"+model@{m}+" in p for m, p in rows)

    asyncio.run(scenario())


def test_rollback_without_an_earlier_version_is_a_404() -> None:
    async def scenario(database: Database) -> None:
        async with api_client(database, jwt_secret=SECRET) as http:
            resp = await http.post("/v1/admin/models/rollback", headers=admin_headers())
            assert resp.status_code == 404

    with migrated_database() as fresh:  # v1 registered and active, never switched
        asyncio.run(scenario(fresh))


def test_concurrent_activations_run_one_after_the_other() -> None:
    # Without the role lock the second UPDATE hit the single-active index (a 500).
    async def scenario(database: Database) -> None:
        engine = create_async_engine(database.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            results = await asyncio.gather(
                *(activate_model(factory, f"user:{v}", v, None) for v in ("v2", "v1", "v2"))
            )
            assert results == [True, True, True]
        finally:
            await engine.dispose()
        audit = await owner_query(
            database,
            "SELECT resource_id, metadata->>'previous' FROM audit_events "
            "WHERE action = 'model.activate'",
        )
        (active,) = await owner_query(
            database, "SELECT model_version FROM model_registry WHERE active"
        )
        # created_at is the transaction start, not the commit order, so look for a serial
        # order: each change replaced the previous one's target, starting from v1.
        assert any(
            [prev for _, prev in order] == ["v1", *[target for target, _ in order][:-1]]
            and order[-1][0] == active[0]
            for order in itertools.permutations(audit)
        ), audit

    with migrated_database() as fresh:
        asyncio.run(register(fresh, REPO_ROOT / "models" / "lr-v2.json", activate=False))
        asyncio.run(scenario(fresh))
