"""M5 acceptance on real Postgres: negative auth (wrong role, wrong tenant), case queue
with cursor pagination, the action state machine, overrides as new decision rows, and an
audit row for every action."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import httpx
import jwt
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.api_clients import IssuedApiKey
from ledgerguard.application.events import process_once
from ledgerguard.application.investigation import CaseOpener
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration

SECRET = "integration-jwt-secret-0123456789abcdef0123"
SETTINGS: dict[str, Any] = {"jwt_secret": SECRET, "api_key_cache_ttl_s": 0}


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def bearer(role: str, tenant: UUID | None, sub: str = "analyst-1", **extra: Any) -> dict[str, str]:
    meta: dict[str, Any] = {"role": role}
    if tenant:
        meta["tenant_id"] = str(tenant)
    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": sub,
        "exp": int(time.time()) + 600,
        "app_metadata": meta,
        **extra,
    }
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


async def cases_for(
    db: Database, http: httpx.AsyncClient, issued: IssuedApiKey, customer: str
) -> list[UUID]:
    """Burst (review) + big payment (decline) -> two cases. Returns case ids."""
    txns = []
    for i, amount in enumerate([300, 300, 300, 300, 300, 1_200_000]):
        body = (
            await http.post(
                "/v1/transactions",
                json={
                    "merchant_id": "m_1",
                    "merchant_category": "5411",
                    "customer_token": customer,
                    "amount_minor": amount,
                    "currency": "USD",
                },
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": f"{customer}-{i}"},
            )
        ).json()
        if body["decision"] in ("review", "decline"):
            txns.append(body["id"])
    rows = await owner_query(
        db,
        "SELECT event_id, event_type, schema_version, aggregate_id, payload FROM outbox_events "
        "WHERE aggregate_id = ANY(:t)",
        t=txns,
    )
    engine = create_async_engine(db.app_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        for r in rows:
            await process_once(factory, "investigator", Envelope(*r), CaseOpener())
    finally:
        await engine.dispose()
    ids = await owner_query(
        db,
        "SELECT id FROM investigation_cases WHERE transaction_id = ANY(:t)",
        t=[UUID(t) for t in txns],
    )
    return [r[0] for r in ids]


def test_auth_negatives_wrong_role_and_wrong_tenant(db: Database) -> None:
    async def scenario() -> None:
        alice, bob = await new_client(db, "alice"), await new_client(db, "bob")
        async with api_client(db, **SETTINGS) as http:
            case_id = (await cases_for(db, http, alice, "cus_auth"))[0]
            ta, tb = alice.client.tenant_id, bob.client.tenant_id
            # Merchant API key is not an analyst credential.
            r = await http.get("/v1/investigations", headers={"X-API-Key": alice.raw_key})
            assert r.status_code == 401
            # Analyst cannot use admin endpoints.
            r = await http.get("/v1/admin/api-clients", headers=bearer("analyst", ta))
            assert r.status_code == 403
            assert r.json()["type"] == "urn:ledgerguard:problem:forbidden"
            # Bob's analyst sees none of Alice's cases, and gets 404 (not 403) for them.
            listed = (await http.get("/v1/investigations", headers=bearer("analyst", tb))).json()
            assert all(item["id"] != str(case_id) for item in listed["items"])
            for resp in (
                await http.get(f"/v1/investigations/{case_id}", headers=bearer("analyst", tb)),
                await http.post(
                    f"/v1/investigations/{case_id}/actions",
                    json={"action": "approve"},
                    headers=bearer("analyst", tb),
                ),
            ):
                assert resp.status_code == 404
            # Expired token.
            r = await http.get(
                "/v1/investigations", headers=bearer("analyst", ta, exp=int(time.time()) - 600)
            )
            assert r.status_code == 401
        status = await owner_query(
            db, "SELECT status FROM investigation_cases WHERE id = :c", c=case_id
        )
        assert status[0][0] == "open"  # bob's attempted approve changed nothing

    asyncio.run(scenario())


def test_queue_pages_with_cursors_and_filters(db: Database) -> None:
    async def scenario() -> None:
        tenant_client = await new_client(db, "pager")
        async with api_client(db, **SETTINGS) as http:
            for n in range(3):
                await cases_for(db, http, tenant_client, f"cus_page{n}")
            headers = bearer("analyst", tenant_client.client.tenant_id)
            seen: list[str] = []
            cursor = None
            while True:
                params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
                page = (await http.get("/v1/investigations", params=params, headers=headers)).json()
                seen += [item["id"] for item in page["items"]]
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            assert len(seen) == len(set(seen)) == 6  # 3 x (review + decline), no repeats
            priorities = [
                item["priority"]
                for item in (
                    await http.get("/v1/investigations", params={"limit": 100}, headers=headers)
                ).json()["items"]
            ]
            assert priorities == sorted(priorities)  # declines (1) first
            declines = (
                await http.get("/v1/investigations", params={"priority": 1}, headers=headers)
            ).json()["items"]
            assert len(declines) == 3
            # The queue shows amount and merchant from the case's own payment evidence.
            assert declines[0]["payment"] == {
                "amount_minor": 1_200_000,
                "currency": "USD",
                "merchant": "m_1",
                "mcc": "5411",
            }
            bad = await http.get(
                "/v1/investigations", params={"cursor": "garbage!"}, headers=headers
            )
            assert bad.status_code == 400

    asyncio.run(scenario())


def test_actions_follow_the_state_machine_and_are_all_audited(db: Database) -> None:
    async def scenario() -> None:
        merchant = await new_client(db, "actions")
        async with api_client(db, **SETTINGS) as http:
            case_ids = await cases_for(db, http, merchant, "cus_actions")
            case_id = case_ids[0]
            headers = bearer("analyst", merchant.client.tenant_id, sub="ana")
            url = f"/v1/investigations/{case_id}/actions"
            steps = [
                ({"action": "assign"}, 200),
                ({"action": "note", "note": "Customer called; card not with them."}, 200),
                ({"action": "escalate"}, 200),  # clears the assignee (M14, ADR-052)
                ({"action": "escalate"}, 409),  # already escalated
                ({"action": "decline", "note": "Confirmed fraud."}, 403),  # no longer assignee
            ]
            for body, expected in steps:
                r = await http.post(url, json=body, headers=headers)
                assert r.status_code == expected, (body, r.text)
            # An admin hands the escalated case back to ana, who may then close it.
            r = await http.post(
                url,
                json={"action": "assign", "assignee": "ana"},
                headers=bearer("admin", None, sub="root"),
            )
            assert r.status_code == 200, r.text
            steps = [
                ({"action": "decline", "note": "Confirmed fraud."}, 200),
                ({"action": "approve"}, 409),  # closed: only notes now
                ({"action": "note", "note": "Chargeback filed."}, 200),
            ]
            for body, expected in steps:
                r = await http.post(url, json=body, headers=headers)
                assert r.status_code == expected, (body, r.text)
            detail = (await http.get(f"/v1/investigations/{case_id}", headers=headers)).json()
        assert detail["status"] == "closed"
        assert detail["assigned_to"] == "ana"
        assert detail["current_decision"] == "decline"
        assert [a["action"] for a in detail["actions"]] == [
            "assign",
            "note",
            "escalate",
            "assign",
            "decline",
            "note",
        ]
        txn = (
            await owner_query(
                db, "SELECT transaction_id FROM investigation_cases WHERE id = :c", c=case_id
            )
        )[0][0]
        decisions = await owner_query(
            db,
            "SELECT decision, policy_version, reason_codes FROM risk_decisions "
            "WHERE transaction_id = :t ORDER BY created_at",
            t=txn,
        )
        assert len(decisions) == 2  # original kept, override appended
        assert decisions[1][0] == "decline"
        assert decisions[1][1].endswith("+analyst_override")
        assert decisions[1][2][-1] == "ANALYST_OVERRIDE"
        audited = await owner_query(
            db,
            "SELECT action FROM audit_events WHERE resource_type = 'investigation_case' "
            "AND resource_id = :c ORDER BY created_at",
            c=str(case_id),
        )
        assert [a for (a,) in audited] == [
            "case.assign",
            "case.note",
            "case.escalate",
            "case.assign",
            "case.decline",
            "case.note",
        ]
        event = await owner_query(
            db,
            "SELECT payload FROM outbox_events "
            "WHERE event_type = 'transaction.decision_overridden' "
            "AND aggregate_id = :t",
            t=str(txn),
        )
        assert event[0][0]["decision"] == "decline"
        assert event[0][0]["actor_id"] == "ana"

    asyncio.run(scenario())


def test_overview_is_tenant_scoped_and_risk_config_shows_the_served_engine(db: Database) -> None:
    async def scenario() -> None:
        mine, other = await new_client(db, "ov-mine"), await new_client(db, "ov-other")
        async with api_client(db, **SETTINGS) as http:
            await cases_for(db, http, mine, "cus_overview")
            analyst = bearer("analyst", mine.client.tenant_id)
            view = (await http.get("/v1/overview", headers=analyst)).json()
            assert view["scope"] == "tenant"
            assert sum(view["decisions"].values()) == 6  # every payment, engine decision
            assert view["decisions"]["decline"] >= 1
            assert view["decisions"]["review"] >= 1
            assert (
                sum(sum(h[d] for d in ("approve", "review", "decline")) for h in view["hourly"])
                == 6
            )
            assert "HIGH_AMOUNT_ABS" in {r["code"] for r in view["top_reasons"]}
            assert sum(view["cases_by_status"].values()) == 2
            assert "llm" not in view  # spend is admin-only

            stranger = bearer("analyst", other.client.tenant_id)
            empty = (await http.get("/v1/overview", headers=stranger)).json()
            assert sum(empty["decisions"].values()) == 0
            assert empty["cases_by_status"] == {}

            resp = await http.get("/v1/overview?hours=1", headers=bearer("admin", None))
            assert resp.status_code == 200, resp.text
            admin = resp.json()
            assert admin["scope"] == "all_tenants"
            assert admin["window_hours"] == 1
            assert set(admin["llm"]) == {"spend_usd", "budget_usd"}
            bad = await http.get("/v1/overview?hours=169", headers=analyst)
            assert bad.status_code == 422

            config = (await http.get("/v1/risk/config", headers=analyst)).json()
            assert config["policy_version"].startswith("rules@")
            assert (
                config["thresholds"]["review_threshold"] < config["thresholds"]["decline_threshold"]
            )
            assert config["rules"]["rules"]
            assert set(config["model"]["coefficients"])
            assert (await http.get("/v1/risk/config")).status_code == 401

    asyncio.run(scenario())


def test_approve_and_decline_record_analyst_labels(db: Database) -> None:
    """M13 (ADR-051): an override also appends an analyst label, in the same transaction;
    notes and assignments do not."""

    async def scenario() -> None:
        merchant = await new_client(db, "labels")
        async with api_client(db, **SETTINGS) as http:
            first_case, second_case = (await cases_for(db, http, merchant, "cus_labels"))[:2]
            headers = bearer("analyst", merchant.client.tenant_id, sub="lab")
            for case_id, body in (
                (first_case, {"action": "assign"}),
                (first_case, {"action": "note", "note": "Looks fine."}),
                (first_case, {"action": "approve"}),
                (second_case, {"action": "decline"}),
            ):
                r = await http.post(
                    f"/v1/investigations/{case_id}/actions", json=body, headers=headers
                )
                assert r.status_code == 200, r.text
        rows = await owner_query(
            db,
            "SELECT c.id, l.kind, l.label, l.source, l.actor, l.external_id = d.id::text, "
            "l.available_at = l.occurred_at "
            "FROM labels l JOIN investigation_cases c ON c.transaction_id = l.transaction_id "
            "JOIN risk_decisions d ON d.transaction_id = l.transaction_id "
            "AND d.policy_version LIKE '%+analyst_override' "
            "WHERE l.client_id = :m ORDER BY l.recorded_at",
            m=merchant.client.id,
        )
        assert rows == [
            (first_case, "analyst_disposition", "legit", "analyst", "lab", True, True),
            (second_case, "analyst_disposition", "fraud", "analyst", "lab", True, True),
        ]
        audited = await owner_query(
            db,
            "SELECT a.metadata->>'label_id' = l.id::text FROM audit_events a "
            "JOIN investigation_cases c ON a.resource_id = c.id::text "
            "JOIN labels l ON l.transaction_id = c.transaction_id "
            "WHERE a.action IN ('case.approve', 'case.decline') AND c.client_id = :m",
            m=merchant.client.id,
        )
        assert audited == [(True,), (True,)]

    asyncio.run(scenario())
