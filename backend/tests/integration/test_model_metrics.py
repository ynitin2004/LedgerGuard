"""M13 (ADR-051): simulated outcomes into the platform, model metrics over time as the app
role, the append-only snapshot history and ``GET /v1/admin/model-metrics``."""

from __future__ import annotations

import asyncio
import importlib.util
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.model_metrics import run_model_metrics
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.infrastructure.risk_assets import load_policy, load_rules
from tests.pg import (
    REPO_ROOT,
    Database,
    api_client,
    migrated_database,
    new_client,
    owner_query,
    register_model,
)

pytestmark = pytest.mark.integration

SECRET = "integration-jwt-secret-0123456789abcdef0123"


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:  # lr-v1 active
        asyncio.run(
            register_model(
                database, REPO_ROOT / "models" / "lgbm-v3.json", activate=False, shadow=True
            )
        )
        yield database


def script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bearer(role: str) -> dict[str, str]:
    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": "root",
        "exp": int(time.time()) + 600,
        # An analyst always has a tenant; an admin has none.
        "app_metadata": {"role": role}
        if role == "admin"
        else {"role": role, "tenant_id": str(uuid4())},
    }
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


def test_history_outcomes_metrics_and_their_history(db: Database) -> None:
    async def scenario() -> None:
        out = await script("simulate_outcomes").history("m13-test", 300, 70, 13, 51, db.owner_url)
        client_id = UUID(out.split("\n")[0].removeprefix("client_id: "))
        counts = dict(
            await owner_query(
                db,
                "SELECT source, count(*) FROM labels WHERE client_id = :c GROUP BY source",
                c=client_id,
            )
        )
        assert set(counts) == {"generator"}
        assert counts["generator"] > 0
        # Every simulated outcome arrived at or before now, never before its payment.
        bad = await owner_query(
            db,
            "SELECT count(*) FROM labels l JOIN transactions t ON t.id = l.transaction_id "
            "WHERE l.client_id = :c AND (l.available_at > now() OR l.available_at < t.created_at)",
            c=client_id,
        )
        assert bad == [(0,)]

        engine = create_async_engine(db.app_url)  # the app role writes the snapshots
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            rules, policy = load_rules(REPO_ROOT, "1.1"), load_policy(REPO_ROOT, "1.1")
            first = await run_model_metrics(
                factory, client_id, rules=rules, policy=policy, cutoff=datetime.now(UTC)
            )
            second = await run_model_metrics(
                factory, client_id, rules=rules, policy=policy, cutoff=datetime.now(UTC)
            )
        finally:
            await engine.dispose()
        assert [(m.model_version, m.role) for m in first.models] == [
            ("v1", "active"),
            ("v3", "shadow"),
        ]
        weeks = first.models[0].weeks
        assert weeks
        assert sum(w.payments for w in weeks) == len(first.cut.rows)
        assert sum(w.frauds for w in weeks) == first.cut.fraud
        rows = await owner_query(
            db,
            "SELECT run_id, count(*) FROM model_metric_snapshots WHERE client_id = :c "
            "GROUP BY run_id",
            c=client_id,
        )
        assert dict(rows) == {
            first.run_id: 2 * len(weeks),
            second.run_id: 2 * len(second.models[0].weeks),
        }

        async with api_client(db, jwt_secret=SECRET) as http:
            url = f"/v1/admin/model-metrics?client_id={client_id}&runs=1"
            resp = await http.get(url, headers=bearer("admin"))
            assert resp.status_code == 200, resp.text
            (run,) = resp.json()["items"]
            assert run["run_id"] == str(second.run_id)  # newest first
            assert (run["rules_version"], run["thresholds_version"], run["maturity_days"]) == (
                "1.1",
                "1.1",
                21,
            )
            assert [(m["model_version"], m["role"]) for m in run["models"]] == [
                ("v1", "active"),
                ("v3", "shadow"),
            ]
            api_weeks = run["models"][0]["weeks"]
            assert [w["week_start"] for w in api_weeks] == [
                w.week_start.isoformat() for w in second.models[0].weeks
            ]
            assert api_weeks[-1]["recall_flag"] == second.models[0].weeks[-1].recall_flag
            both = await http.get(
                f"/v1/admin/model-metrics?client_id={client_id}", headers=bearer("admin")
            )
            assert [r["run_id"] for r in both.json()["items"]] == [
                str(second.run_id),
                str(first.run_id),
            ]
            assert (await http.get(url, headers=bearer("analyst"))).status_code == 403
            too_many = f"/v1/admin/model-metrics?client_id={client_id}&runs=51"
            assert (await http.get(too_many, headers=bearer("admin"))).status_code == 422

    asyncio.run(scenario())


def test_live_outcomes_through_the_endpoint(db: Database) -> None:
    sim = script("simulate_outcomes")

    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            records = []
            for i in range(40):
                resp = await http.post(
                    "/v1/transactions",
                    json={
                        "merchant_id": "m_1",
                        "merchant_category": "5411",
                        "customer_token": f"cus_{i}",
                        "amount_minor": 2500,
                        "currency": "USD",
                    },
                    headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"live-{i}"},
                )
                assert resp.status_code == 201
                records.append({"transaction_id": resp.json()["id"], "is_fraud": i % 2 == 0})
            plan = sim.live_plan(records, 51)
            assert [o.delay for _, o in plan] == sorted(o.delay for _, o in plan)
            slept: list[float] = []

            async def no_sleep(s: float) -> None:
                slept.append(s)

            first = await sim.post_outcomes(
                http, issued.raw_key, plan, day_seconds=0.0, sleep=no_sleep
            )
            again = await sim.post_outcomes(
                http, issued.raw_key, plan, day_seconds=0.0, sleep=no_sleep
            )
        assert set(slept) == {0.0}
        assert sum(first.values()) == len(plan) > 0
        assert all(k.endswith(":201") for k in first)
        # A second run posts the same keys with a new occurred_at: 409, and nothing new.
        assert all(k.endswith(":409") for k in again)
        stored = await owner_query(
            db, "SELECT count(*) FROM labels WHERE client_id = :c", c=issued.client.id
        )
        assert stored == [(len(plan),)]

    asyncio.run(scenario())


def test_snapshots_are_append_only_and_checked(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        insert = (
            "INSERT INTO model_metric_snapshots (run_id, client_id, model_version, role, "
            "rules_version, thresholds_version, cutoff, maturity_days, week_start, payments, "
            "frauds, flagged, declined, recall_flag, degraded) VALUES (gen_random_uuid(), :c, "
            "'v1', :role, '1.1', '1.1', now(), 21, current_date, :p, :f, :fl, :d, :r, false)"
        )
        ok = {"c": issued.client.id, "role": "active", "p": 10, "f": 2, "fl": 3, "d": 1, "r": 0.5}
        await owner_query(db, insert, **ok)
        for change in (
            {"role": "challenger"},
            {"r": 1.5},
            {"f": 11},  # more frauds than payments
            {"d": 4},  # more declined than flagged
        ):
            with pytest.raises(IntegrityError, match="ck_model_metric_snapshots"):
                await owner_query(db, insert, **{**ok, **change})
        app = create_async_engine(db.app_url)
        try:
            for sql in (
                "UPDATE model_metric_snapshots SET degraded = true",
                "DELETE FROM model_metric_snapshots",
            ):
                with pytest.raises(DBAPIError, match="permission denied"):
                    async with app.begin() as conn:
                        await conn.execute(text(sql))
        finally:
            await app.dispose()

    asyncio.run(scenario())


def test_a_run_that_dies_before_commit_writes_nothing(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F18 (M15): the snapshot rows of a run go in with one INSERT inside one transaction.
    If the process dies after the INSERT but before the commit, the run leaves no rows,
    so the Models page never shows half a run; the next run is complete."""
    from ledgerguard.infrastructure.db.repositories import SqlMetricSnapshotRepository

    real_add_many = SqlMetricSnapshotRepository.add_many
    inserted: list[int] = []

    async def insert_then_die(self: Any, snapshots: Any) -> None:
        await real_add_many(self, snapshots)
        inserted.append(len(snapshots))
        raise RuntimeError("worker killed before commit")

    async def scenario() -> None:
        out = await script("simulate_outcomes").history("m15-crash", 300, 70, 13, 51, db.owner_url)
        client_id = UUID(out.split("\n")[0].removeprefix("client_id: "))
        engine = create_async_engine(db.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            rules, policy = load_rules(REPO_ROOT, "1.1"), load_policy(REPO_ROOT, "1.1")
            with monkeypatch.context() as patch:
                patch.setattr(SqlMetricSnapshotRepository, "add_many", insert_then_die)
                with pytest.raises(RuntimeError, match="killed"):
                    await run_model_metrics(
                        factory, client_id, rules=rules, policy=policy, cutoff=datetime.now(UTC)
                    )
            assert inserted  # rows were written, then lost with the txn
            assert inserted[0] > 0
            assert await owner_query(
                db, "SELECT count(*) FROM model_metric_snapshots WHERE client_id = :c", c=client_id
            ) == [(0,)]
            done = await run_model_metrics(
                factory, client_id, rules=rules, policy=policy, cutoff=datetime.now(UTC)
            )
        finally:
            await engine.dispose()
        rows = await owner_query(
            db,
            "SELECT run_id, count(*) FROM model_metric_snapshots WHERE client_id = :c "
            "GROUP BY run_id",
            c=client_id,
        )
        assert rows == [(done.run_id, inserted[0])]

    asyncio.run(scenario())
