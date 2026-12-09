"""M11 identifiers through the API into Postgres (ADR-047), as the least-privilege role."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration

IDS = {
    "device_id": "dev_ring_0001",
    "ip_address": "198.51.100.7",
    "email_sha256": "b" * 64,
    "card_fingerprint": "fp_00000042",
}


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


def body(**overrides: Any) -> dict[str, Any]:
    return {
        "merchant_id": "m_7",
        "merchant_category": "5411",
        "customer_token": "cus_ids",
        "amount_minor": 1250,
        "currency": "USD",
        **overrides,
    }


def test_identifiers_are_stored_and_echoed(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            resp = await http.post(
                "/v1/transactions",
                json=body(**IDS),
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": "ids-1"},
            )
            assert resp.status_code == 201
            created = resp.json()
            fetched = (
                await http.get(
                    f"/v1/transactions/{created['id']}", headers={"X-API-Key": issued.raw_key}
                )
            ).json()
        for name, value in IDS.items():
            assert created[name] == value
            assert fetched[name] == value
        rows = await owner_query(
            db,
            "SELECT device_id, host(ip_address), email_sha256, card_fingerprint "
            "FROM transactions WHERE id = :t",
            t=created["id"],
        )
        assert tuple(rows[0]) == tuple(IDS.values())

    asyncio.run(scenario())


def test_old_clients_get_the_same_response_shape(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            resp = await http.post(
                "/v1/transactions",
                json=body(),
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": "old-1"},
            )
        assert resp.status_code == 201
        assert not set(IDS) & set(resp.json())  # no identifier keys at all

    asyncio.run(scenario())


def test_a_different_device_under_the_same_key_is_a_conflict(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        h = {"X-API-Key": issued.raw_key, "Idempotency-Key": "ids-2"}
        async with api_client(db) as http:
            first = await http.post("/v1/transactions", json=body(**IDS), headers=h)
            same = await http.post("/v1/transactions", json=body(**IDS), headers=h)
            other = await http.post(
                "/v1/transactions", json=body(**{**IDS, "device_id": "dev_ring_0002"}), headers=h
            )
        assert first.status_code == same.status_code == 201
        assert same.headers["idempotent-replayed"] == "true"
        assert other.status_code == 409

    asyncio.run(scenario())


def test_a_raw_email_never_reaches_the_database(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            resp = await http.post(
                "/v1/transactions",
                json=body(email_sha256="someone@example.com"),
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": "raw-1"},
            )
        assert resp.status_code == 422
        rows = await owner_query(
            db, "SELECT count(*) FROM transactions WHERE client_id = :c", c=issued.client.id
        )
        assert rows[0][0] == 0

    asyncio.run(scenario())
