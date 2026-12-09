"""M11 end to end: a device ring payment -> SHARED_DEVICE -> case with device evidence ->
the analyst's related-entities graph, never crossing a tenant."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.api_clients import IssuedApiKey
from ledgerguard.application.events import process_once
from ledgerguard.application.investigation import CaseOpener
from ledgerguard.events.schemas import Envelope
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.integration.test_analyst_api import SETTINGS, bearer
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration

DEVICE = "dev_ring_case_01"


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


async def pay(
    http: httpx.AsyncClient, issued: IssuedApiKey, customer: str, idem: str, **extra: Any
) -> dict[str, Any]:
    resp = await http.post(
        "/v1/transactions",
        json={
            "merchant_id": "m_1",
            "merchant_category": "5411",
            "customer_token": customer,
            "amount_minor": 1250,
            "currency": "USD",
            **extra,
        },
        headers={"X-API-Key": issued.raw_key, "Idempotency-Key": idem},
    )
    assert resp.status_code == 201, resp.text
    return dict(resp.json())


async def open_case(db: Database, transaction_id: str) -> UUID:
    rows = await owner_query(
        db,
        "SELECT event_id, event_type, schema_version, aggregate_id, payload FROM outbox_events "
        "WHERE aggregate_id = :t AND event_type = 'transaction.evaluated'",
        t=transaction_id,
    )
    engine = create_async_engine(db.app_url)
    try:
        factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        await process_once(factory, "investigator", Envelope(*rows[0]), CaseOpener())
    finally:
        await engine.dispose()
    ids = await owner_query(
        db, "SELECT id FROM investigation_cases WHERE transaction_id = :t", t=UUID(transaction_id)
    )
    return UUID(str(ids[0][0]))


def test_a_ring_case_carries_device_evidence_and_a_tenant_scoped_graph(db: Database) -> None:
    async def scenario() -> None:
        a, b = await new_client(db, "ring-a"), await new_client(db, "ring-b")
        async with api_client(db, **SETTINGS) as http:
            # Tenant B first: same device string, other customers, inside A's time window,
            # so only the API-client filter keeps them out of A's evidence and graph.
            for i in range(2):
                await pay(http, b, f"cus_b{i}", f"b{i}", device_id=DEVICE)
            for i in range(3):
                await pay(http, a, f"cus_r{i}", f"a{i}", device_id=DEVICE)
            # The payer also used a second device: two devices in the graph.
            await pay(http, a, "cus_r3", "a-own", device_id="dev_own_phone_3")
            ring = await pay(http, a, "cus_r3", "a3", device_id=DEVICE)
            assert ring["decision"] in {"review", "decline"}
            assert "SHARED_DEVICE" in ring["reason_codes"]

            case_id = await open_case(db, ring["id"])
            ta, tb = a.client.tenant_id, b.client.tenant_id
            case = (
                await http.get(f"/v1/investigations/{case_id}", headers=bearer("analyst", ta))
            ).json()
            graph = await http.get(
                f"/v1/investigations/{case_id}/related", headers=bearer("analyst", ta)
            )
            other_tenant = await http.get(
                f"/v1/investigations/{case_id}/related", headers=bearer("analyst", tb)
            )
            as_merchant = await http.get(
                f"/v1/investigations/{case_id}/related", headers={"X-API-Key": a.raw_key}
            )
            (decision,) = (
                await http.get(
                    f"/v1/transactions/{ring['id']}/decisions", headers={"X-API-Key": a.raw_key}
                )
            ).json()

        (device,) = [e for e in case["evidence"] if e["kind"] == "device_link"]
        assert device["id"] == f"{decision['id']}:DEVICE"  # stable, citable ID
        assert device["device_id"] == DEVICE
        assert device["customers_30d"] == 4
        assert sorted(device["other_customers"]) == ["cus_r0", "cus_r1", "cus_r2"]
        assert device["payments_30d"] == 3  # earlier payments on the device only

        assert graph.status_code == 200
        body = graph.json()
        nodes = {n["id"] for n in body["nodes"]}
        assert nodes == {
            "customer:cus_r0",
            "customer:cus_r1",
            "customer:cus_r2",
            "customer:cus_r3",
            f"device:{DEVICE}",
            "device:dev_own_phone_3",
        }
        assert not any("cus_b" in n for n in nodes)  # tenant B's customers never link
        edges = {(e["source"], e["target"]) for e in body["edges"]}
        assert ("customer:cus_r3", "device:dev_own_phone_3") in edges
        assert ("customer:cus_r0", f"device:{DEVICE}") in edges
        assert body["truncated"] is False

        # Caps: with one customer per device allowed, the payer's own edges survive (they
        # explain why each device is in the graph) and the result says it was cut.
        engine = create_async_engine(db.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            async with factory() as uow:
                capped = await uow.cases.related(UUID(ring["id"]), max_devices=10, max_customers=1)
        finally:
            await engine.dispose()
        assert capped is not None
        assert capped.truncated is True
        payer_edges = {link.device_id for link in capped.links if link.customer_token == "cus_r3"}
        assert payer_edges == {DEVICE, "dev_own_phone_3"}

        assert other_tenant.status_code == 404  # another tenant's case does not exist for it
        assert as_merchant.status_code == 401

    asyncio.run(scenario())


def test_a_payment_without_a_device_has_no_device_evidence(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db, "plain")
        async with api_client(db, **SETTINGS) as http:
            big = await pay(http, issued, "cus_plain", "p1", amount_minor=1_200_000)
            case_id = await open_case(db, big["id"])
            case = (
                await http.get(
                    f"/v1/investigations/{case_id}",
                    headers=bearer("analyst", issued.client.tenant_id),
                )
            ).json()
            graph = (
                await http.get(
                    f"/v1/investigations/{case_id}/related",
                    headers=bearer("analyst", issued.client.tenant_id),
                )
            ).json()
        assert not [e for e in case["evidence"] if e["kind"] == "device_link"]
        assert graph["edges"] == []
        assert [n["id"] for n in graph["nodes"]] == ["customer:cus_plain"]

    asyncio.run(scenario())
