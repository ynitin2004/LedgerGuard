"""M14 (ADR-052) on real Postgres, as the app role: the queue's score, current decision and
due time; the "approved after review" filter; the previous window on the overview; the
analyst directory and assignee validation; separation of duties on escalated cases; and
the analyst-readable Models page scoped to the caller's tenant."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.ports import MetricSnapshot
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.risk.monitoring import WeekMetrics
from tests.integration.test_analyst_api import SETTINGS, bearer, cases_for
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def test_queue_rows_carry_score_current_decision_and_due_time(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "m14-queue")
        async with api_client(db, **SETTINGS) as http:
            await cases_for(db, http, merchant, "cus_m14q")
            headers = bearer("analyst", merchant.client.tenant_id, sub="ana")
            items = (await http.get("/v1/investigations", headers=headers)).json()["items"]
            assert {i["priority"] for i in items} == {1, 2}
            for item in items:
                assert 0.0 <= item["score"] <= 1.0
                assert item["current_decision"] == item["decision"]
                assert item["customer_token"] == "cus_m14q"
                assert item["tenant_id"] == str(merchant.client.tenant_id)
                due = datetime.fromisoformat(item["due_at"])
                created = datetime.fromisoformat(item["created_at"])
                hours = 4 if item["priority"] == 1 else 24
                assert abs(due - created - timedelta(hours=hours)) < timedelta(seconds=1)
                assert datetime.fromisoformat(item["payment_at"]) <= created
            review = next(i for i in items if i["decision"] == "review")
            r = await http.post(
                f"/v1/investigations/{review['id']}/actions",
                json={"action": "approve"},
                headers=headers,
            )
            assert r.status_code == 200, r.text

            async def listed(decision: str) -> list[str]:
                page = await http.get(
                    "/v1/investigations", params={"current_decision": decision}, headers=headers
                )
                return [i["id"] for i in page.json()["items"]]

            assert await listed("approve") == [review["id"]]  # approved after review
            assert review["id"] not in await listed("review")
            declined = await listed("decline")
            assert declined
            assert review["id"] not in declined
            detail = (await http.get(f"/v1/investigations/{review['id']}", headers=headers)).json()
        assert detail["current_decision"] == "approve"
        # The stored resolution agrees with the latest risk decision row (the override).
        rows = await owner_query(
            db,
            "SELECT c.resolution, (SELECT d.decision FROM risk_decisions d "
            "WHERE d.transaction_id = c.transaction_id ORDER BY d.created_at DESC, d.id DESC "
            "LIMIT 1) FROM investigation_cases c WHERE c.id = :c",
            c=review["id"],
        )
        assert rows == [("approve", "approve")]

    asyncio.run(scenario())


def test_overview_reports_the_previous_window(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "m14-overview")
        async with api_client(db, **SETTINGS) as http:
            await cases_for(db, http, merchant, "cus_m14o_old")
            # Move these six payments into the previous 24 h window.
            await owner_query(
                db,
                "UPDATE transactions SET created_at = now() - interval '30 hours' "
                "WHERE client_id = :c RETURNING id",
                c=merchant.client.id,
            )
            await cases_for(db, http, merchant, "cus_m14o_new")
            view = (
                await http.get("/v1/overview", headers=bearer("analyst", merchant.client.tenant_id))
            ).json()
        assert sum(view["decisions"].values()) == 6
        assert sum(view["previous"]["decisions"].values()) == 6
        assert view["previous"]["until"] == view["since"]
        since = datetime.fromisoformat(view["since"])
        assert datetime.fromisoformat(view["previous"]["since"]) == since - timedelta(hours=24)

    asyncio.run(scenario())


def test_assignees_come_from_the_tenants_analyst_directory(db: Database) -> None:
    async def scenario() -> None:
        mine, other = await new_client(db, "m14-dir"), await new_client(db, "m14-dir-other")
        ta, tb = mine.client.tenant_id, other.client.tenant_id
        async with api_client(db, **SETTINGS) as http:
            case_id = (await cases_for(db, http, mine, "cus_m14dir"))[0]
            # Each user is recorded on their first request.
            await http.get("/v1/overview", headers=bearer("analyst", ta, sub="bea", email="b@x"))
            await http.get("/v1/overview", headers=bearer("analyst", tb, sub="olu"))
            ana = bearer("analyst", ta, sub="ana", email="a@x")
            listed = (await http.get("/v1/analysts", headers=ana)).json()["items"]
            assert [(a["user_id"], a["email"]) for a in listed] == [("ana", "a@x"), ("bea", "b@x")]
            url = f"/v1/investigations/{case_id}/actions"
            for assignee in ("nobody", "olu"):  # unknown, and another tenant's analyst
                r = await http.post(
                    url, json={"action": "assign", "assignee": assignee}, headers=ana
                )
                assert r.status_code == 422, r.text
                assert r.json()["type"] == "urn:ledgerguard:problem:unknown-assignee"
            r = await http.post(url, json={"action": "assign", "assignee": "bea"}, headers=ana)
            assert r.status_code == 200
            assert r.json()["assigned_to"] == "bea"
            root = bearer("admin", None, sub="m14-root")
            everyone = (await http.get("/v1/analysts", headers=root)).json()["items"]
            by_id = {a["user_id"]: a for a in everyone}
            assert by_id["olu"]["tenant_id"] == str(tb)  # an admin sees each analyst's tenant
            assert "m14-root" not in by_id  # admins are not assignees
            # An admin is checked against the case's tenant, not their own (they have none).
            other_admin = bearer("admin", None, sub="m14-root-2")
            await http.get("/v1/overview", headers=other_admin)
            for assignee in ("olu", "m14-root-2"):  # another tenant's analyst, another admin
                r = await http.post(
                    url, json={"action": "assign", "assignee": assignee}, headers=root
                )
                assert r.status_code == 422, r.text
            r = await http.post(url, json={"action": "assign", "assignee": "ana"}, headers=root)
            assert r.status_code == 200

    asyncio.run(scenario())


def test_only_the_assignee_or_an_admin_closes_an_escalated_case(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "m14-sod")
        tenant = merchant.client.tenant_id
        ana, bea = (
            bearer("analyst", tenant, sub="sod-ana"),
            bearer("analyst", tenant, sub="sod-bea"),
        )
        admin = bearer("admin", None, sub="sod-admin")
        async with api_client(db, **SETTINGS) as http:
            case_id = (await cases_for(db, http, merchant, "cus_m14sod"))[0]
            await http.get("/v1/overview", headers=bea)  # bea is in the directory
            url = f"/v1/investigations/{case_id}/actions"
            steps = [
                (ana, {"action": "assign"}, 200),  # ana takes the case...
                (ana, {"action": "escalate"}, 200),  # ...escalates it, which unassigns her
                (ana, {"action": "decline"}, 403),  # so she cannot close it herself
                (ana, {"action": "assign"}, 403),  # cannot take an escalated case
                (ana, {"action": "note", "note": "Looks like a ring."}, 200),
                (admin, {"action": "assign", "assignee": "sod-bea"}, 200),
                (ana, {"action": "approve"}, 403),  # still not the assignee
                (bea, {"action": "decline", "note": "Confirmed."}, 200),
            ]
            for who, body, expected in steps:
                r = await http.post(url, json=body, headers=who)
                assert r.status_code == expected, (body, r.text)
                if expected == 403:
                    assert r.json()["type"] == "urn:ledgerguard:problem:case-action-forbidden"
        actions = await owner_query(
            db,
            "SELECT action, actor_id FROM case_actions WHERE case_id = :c ORDER BY created_at",
            c=case_id,
        )
        assert actions == [
            ("assign", "sod-ana"),
            ("escalate", "sod-ana"),
            ("note", "sod-ana"),
            ("assign", "sod-admin"),
            ("decline", "sod-bea"),
        ]  # refused actions left no trace
        case = await owner_query(
            db,
            "SELECT c.resolution, c.assigned_to, (SELECT d.decision FROM risk_decisions d "
            "WHERE d.transaction_id = c.transaction_id ORDER BY d.created_at DESC, d.id DESC "
            "LIMIT 1) FROM investigation_cases c WHERE c.id = :c",
            c=case_id,
        )
        assert case == [("decline", "sod-bea", "decline")]

    asyncio.run(scenario())


def test_models_page_is_scoped_to_the_callers_tenant(db: Database) -> None:
    async def scenario() -> None:
        mine, other = await new_client(db, "m14-models"), await new_client(db, "m14-models-x")
        engine = create_async_engine(db.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            for client in (mine, other):
                async with factory() as uow:
                    await uow.metric_snapshots.add_many(
                        [
                            MetricSnapshot(
                                run_id=uuid4(),
                                client_id=client.client.id,
                                model_version="v1",
                                role="active",
                                rules_version="1.1",
                                thresholds_version="1.1",
                                cutoff=datetime(2026, 12, 1, tzinfo=UTC),
                                maturity_days=21,
                                week=WeekMetrics(
                                    date(2026, 10, 5), 1000, 40, 30, 10, 0.5, 0.375, 0.8, 0.2, 0.6
                                ),
                            )
                        ]
                    )
                    await uow.commit()
        finally:
            await engine.dispose()
        async with api_client(db, **SETTINGS) as http:
            analyst = bearer("analyst", mine.client.tenant_id, sub="m14-models")
            page = (await http.get("/v1/models", headers=analyst)).json()
            assert [m["model_version"] for m in page["models"]] == ["v1"]
            assert page["models"][0]["role"] == "active"
            assert "pr_auc" in page["models"][0]["training_metrics"]["model"]
            assert [c["client_id"] for c in page["metrics_clients"]] == [str(mine.client.id)]
            assert page["client_id"] == str(mine.client.id)
            week = page["runs"][0]["models"][0]["weeks"][0]
            assert (week["week_start"], week["recall_flag"]) == ("2026-10-05", 0.375)
            r = await http.get(
                "/v1/models", params={"client_id": str(other.client.id)}, headers=analyst
            )
            assert r.status_code == 404  # another tenant's client
            admin = (await http.get("/v1/models", headers=bearer("admin", None))).json()
            assert {str(mine.client.id), str(other.client.id)} <= {
                c["client_id"] for c in admin["metrics_clients"]
            }

    asyncio.run(scenario())
