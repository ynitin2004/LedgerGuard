"""M13 outcomes (ADR-051): ``POST /v1/outcomes`` into the append-only ``labels`` table,
through the API as the least-privilege role."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.application.api_clients import IssuedApiKey
from ledgerguard.application.datasets import load_dataset
from ledgerguard.infrastructure.db.engine import create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from tests.pg import Database, api_client, migrated_database, new_client, owner_query

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    with migrated_database() as database:
        yield database


async def pay(http: httpx.AsyncClient, issued: IssuedApiKey, key: str) -> dict[str, Any]:
    resp = await http.post(
        "/v1/transactions",
        json={
            "merchant_id": "m_1",
            "merchant_category": "5411",
            "customer_token": "cus_outcome",
            "amount_minor": 1500,
            "currency": "USD",
        },
        headers={"X-API-Key": issued.raw_key, "Idempotency-Key": key},
    )
    assert resp.status_code == 201
    body: dict[str, Any] = resp.json()
    return body


async def report(
    http: httpx.AsyncClient, issued: IssuedApiKey, key: str, **body: Any
) -> httpx.Response:
    return await http.post(
        "/v1/outcomes",
        json=body,
        headers={"X-API-Key": issued.raw_key, "Idempotency-Key": key},
    )


def now_iso(delta: timedelta = timedelta(0)) -> str:
    return (datetime.now(UTC) + delta).isoformat()


def test_a_chargeback_is_recorded_once_with_server_time(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            txn = await pay(http, issued, "p-1")
            body = {"transaction_id": txn["id"], "kind": "chargeback", "reference": "cb_001"}
            body["occurred_at"] = txn["created_at"]
            first = await report(http, issued, "o-1", **body)
            assert first.status_code == 201, first.text
            view = first.json()
            assert (view["kind"], view["label"], view["reference"]) == (
                "chargeback",
                "fraud",
                "cb_001",
            )
            # Retry with the same key and body: the stored response, nothing new.
            again = await report(http, issued, "o-1", **body)
            assert (again.status_code, again.headers.get("Idempotent-Replayed")) == (201, "true")
            assert again.json() == view
            # Same key, different body: 409 idempotency conflict.
            changed = await report(http, issued, "o-1", **(body | {"kind": "refund"}))
            assert changed.json()["type"] == "urn:ledgerguard:problem:idempotency-key-reused"
            # Same reference under a new key: the outcome was already reported.
            dup = await report(http, issued, "o-2", **body)
            assert dup.status_code == 409
            assert dup.json()["type"] == "urn:ledgerguard:problem:outcome-reference-exists"
        rows = await owner_query(
            db,
            "SELECT kind, label, source, actor, available_at >= occurred_at, "
            "available_at > now() - interval '1 minute' FROM labels WHERE transaction_id = :t",
            t=txn["id"],
        )
        assert rows == [("chargeback", "fraud", "merchant", None, True, True)]
        audit = await owner_query(
            db,
            "SELECT count(*) FROM audit_events WHERE action = 'outcome.recorded' "
            "AND resource_id = :t",
            t=txn["id"],
        )
        assert audit[0][0] == 1

    asyncio.run(scenario())


def test_kinds_imply_their_labels(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            txn = await pay(http, issued, "p-1")
            got = {}
            for i, kind in enumerate(["confirmed_legit", "refund", "dispute_opened"]):
                resp = await report(
                    http,
                    issued,
                    f"o-{i}",
                    transaction_id=txn["id"],
                    kind=kind,
                    occurred_at=txn["created_at"],
                    reference=f"ref-{i}",
                )
                assert resp.status_code == 201, resp.text
                got[kind] = resp.json()["label"]
        assert got == {"confirmed_legit": "legit", "refund": None, "dispute_opened": None}

    asyncio.run(scenario())


def test_rejected_outcomes_leave_nothing_behind(db: Database) -> None:
    async def scenario() -> None:
        issued, other = await new_client(db), await new_client(db, "other")
        async with api_client(db) as http:
            txn = await pay(http, issued, "p-1")
            theirs = await pay(http, other, "p-1")
            base = {"transaction_id": txn["id"], "kind": "chargeback", "reference": "cb"}
            cases = [
                (
                    base | {"occurred_at": now_iso(timedelta(hours=1))},
                    422,
                    "invalid-outcome",
                ),  # > skew
                (base | {"occurred_at": now_iso(-timedelta(days=1))}, 422, "invalid-outcome"),
                (base | {"occurred_at": "2026-12-09T10:00:00"}, 422, "validation-error"),
                (
                    base | {"occurred_at": now_iso(), "kind": "analyst_disposition"},
                    422,
                    "validation-error",
                ),
                (
                    base | {"occurred_at": txn["created_at"], "label": "legit"},
                    422,
                    "validation-error",
                ),
                (
                    base | {"occurred_at": theirs["created_at"], "transaction_id": theirs["id"]},
                    404,
                    "transaction-not-found",
                ),
                (
                    base | {"occurred_at": txn["created_at"], "transaction_id": str(uuid4())},
                    404,
                    "transaction-not-found",
                ),
            ]
            for i, (body, status, problem) in enumerate(cases):
                resp = await report(http, issued, f"bad-{i}", **body)
                assert resp.status_code == status, (i, resp.text)
                assert resp.json()["type"] == f"urn:ledgerguard:problem:{problem}", i
            # The rejected requests did not keep their keys: valid retries under the key of
            # a refused outcome (422) and of a not-found transaction (404) both work.
            valid = base | {"occurred_at": txn["created_at"]}
            ok = await report(http, issued, "bad-0", **valid)
            assert ok.status_code == 201, ok.text
            ok = await report(http, issued, "bad-6", **(valid | {"reference": "cb-2"}))
            assert ok.status_code == 201, ok.text
        count = await owner_query(
            db, "SELECT count(*) FROM labels WHERE client_id = :c", c=issued.client.id
        )
        assert count[0][0] == 2

    asyncio.run(scenario())


def test_payment_and_outcome_keys_do_not_collide(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            txn = await pay(http, issued, "shared-key")
            # A payment key that looks like a prefixed outcome key cannot collide either:
            # the prefix ends in a space, which no client key may contain.
            other = await pay(http, issued, "outcome:shared-key")
            for key, t in (("shared-key", txn), ("outcome:shared-key", other)):
                resp = await report(
                    http,
                    issued,
                    key,
                    transaction_id=t["id"],
                    kind="refund",
                    occurred_at=t["created_at"],
                    reference=f"rf-{key}",
                )
                assert resp.status_code == 201, resp.text
            spaced = await http.post(
                "/v1/transactions",
                json={
                    "merchant_id": "m_1",
                    "merchant_category": "5411",
                    "customer_token": "cus_outcome",
                    "amount_minor": 100,
                    "currency": "USD",
                },
                headers={"X-API-Key": issued.raw_key, "Idempotency-Key": "outcome shared-key"},
            )
            assert spaced.status_code == 422  # a space is never part of a client key

    asyncio.run(scenario())


def test_the_same_instant_in_another_offset_replays(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            txn = await pay(http, issued, "p-1")
            at = datetime.fromisoformat(txn["created_at"])
            body = {"transaction_id": txn["id"], "kind": "chargeback", "reference": "cb-tz"}
            first = await report(http, issued, "tz", **body, occurred_at=at.isoformat())
            shifted = at.astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat()
            again = await report(http, issued, "tz", **body, occurred_at=shifted)
        assert first.status_code == 201, first.text
        assert (again.status_code, again.headers.get("Idempotent-Replayed")) == (201, "true")

    asyncio.run(scenario())


def test_labels_are_append_only_and_consistent(db: Database) -> None:
    async def scenario() -> None:
        issued = await new_client(db)
        async with api_client(db) as http:
            txn = await pay(http, issued, "p-1")
            resp = await report(
                http,
                issued,
                "o-1",
                transaction_id=txn["id"],
                kind="chargeback",
                occurred_at=txn["created_at"],
                reference="cb-ao",
            )
            assert resp.status_code == 201
        app = create_async_engine(db.app_url)
        try:
            for sql in ("UPDATE labels SET label = 'legit'", "DELETE FROM labels"):
                with pytest.raises(DBAPIError, match="permission denied"):
                    async with app.begin() as conn:
                        await conn.execute(text(sql))
        finally:
            await app.dispose()
        insert = (
            "INSERT INTO labels (client_id, transaction_id, kind, label, source, external_id, "
            "occurred_at) VALUES (:c, :t, :k, :l, :s, :e, now())"
        )
        params = {"c": issued.client.id, "t": txn["id"]}
        for kind, label, source in (
            ("chargeback", "legit", "merchant"),  # a chargeback is never legitimate
            ("chargeback", None, "merchant"),  # ... and always carries its label
            ("confirmed_legit", None, "merchant"),
            ("refund", "fraud", "merchant"),  # a refund carries no label
            ("chargeback", "fraud", "analyst"),  # analysts only write dispositions
            ("analyst_disposition", "fraud", "merchant"),  # ... and only analysts do
            ("analyst_disposition", None, "analyst"),  # a disposition needs a label
        ):
            with pytest.raises(IntegrityError, match="ck_labels"):
                await owner_query(
                    db, insert, **params, k=kind, l=label, s=source, e=f"x-{kind}-{source}"
                )

    asyncio.run(scenario())


def test_the_dataset_is_cut_at_a_time_as_the_app_role(db: Database) -> None:
    """``load_dataset`` (ADR-051): one client's payments and labels as known at a cut-off."""

    async def scenario() -> None:
        issued = await new_client(db)
        other = await new_client(db, "other")
        async with api_client(db) as http:
            ids = {
                name: (await pay(http, issued, f"ds-{name}"))["id"]
                for name in ("cb", "late", "legit", "analyst", "young")
            }
            foreign = (await pay(http, other, "ds-foreign"))["id"]
        # Backdate as the owner: payments 40/40/35/30/5 days old.
        for name, days in (("cb", 40), ("late", 40), ("legit", 35), ("analyst", 30), ("young", 5)):
            await owner_query(
                db,
                "UPDATE transactions SET created_at = now() - make_interval(days => :d) "
                "WHERE id = :t",
                d=days,
                t=ids[name],
            )
        await owner_query(
            db,
            "UPDATE transactions SET created_at = now() - interval '40 days' WHERE id = :t",
            t=foreign,
        )
        insert = (
            "INSERT INTO labels (client_id, transaction_id, kind, label, source, external_id, "
            "occurred_at, available_at) VALUES (:c, :t, :k, :l, :s, :e, "
            "now() - make_interval(days => :d), now() - make_interval(days => :d))"
        )
        for name, kind, label, source, days in (
            ("cb", "chargeback", "fraud", "merchant", 20),
            ("late", "chargeback", "fraud", "merchant", 0),  # arrives after the first cut-off
            ("legit", "confirmed_legit", "legit", "merchant", 25),
            ("analyst", "analyst_disposition", "fraud", "analyst", 29),
            ("young", "chargeback", "fraud", "merchant", 1),
        ):
            await owner_query(
                db,
                insert,
                c=issued.client.id,
                t=ids[name],
                k=kind,
                l=label,
                s=source,
                e=f"ds-{name}",
                d=days,
            )
        await owner_query(
            db,
            insert,
            c=other.client.id,
            t=foreign,
            k="chargeback",
            l="fraud",
            s="merchant",
            e="ds-foreign",
            d=20,
        )
        engine = create_async_engine(db.app_url)
        try:
            factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
            now = datetime.now(UTC)
            day_ago = await load_dataset(factory, issued.client.id, cutoff=now - timedelta(days=1))
            assert {r.transaction_id: r.is_fraud for r in day_ago.rows} == {
                ids["cb"]: True,
                ids["late"]: False,  # its chargeback was not known yet
                ids["legit"]: False,
                ids["analyst"]: False,  # analyst labels only when asked
            }
            assert (day_ago.fraud, day_ago.legit, day_ago.assumed_legit) == (1, 1, 2)
            assert day_ago.excluded_young == 1
            later = await load_dataset(
                factory, issued.client.id, cutoff=now + timedelta(seconds=5), include_analyst=True
            )
            assert {r.transaction_id: r.is_fraud for r in later.rows} == {
                ids["cb"]: True,
                ids["late"]: True,
                ids["legit"]: False,
                ids["analyst"]: True,
            }
            assert (later.fraud, later.legit, later.assumed_legit, later.excluded_young) == (
                3,
                1,
                0,
                1,
            )
            # ``since`` narrows the rows, not the history.
            recent = await load_dataset(
                factory, issued.client.id, cutoff=now, since=now - timedelta(days=36)
            )
            assert {r.transaction_id for r in recent.rows} == {ids["legit"], ids["analyst"]}
            # The first row still sees the 40-day-old payments as history (read from
            # ``since - HISTORY_WINDOW``): same features as in the full cut.
            first = {r.transaction_id: r.features for r in day_ago.rows}
            assert (
                next(r for r in recent.rows if r.transaction_id == ids["legit"]).features
                == (first[ids["legit"]])
            )
            assert first[ids["legit"]] != first[ids["cb"]]
        finally:
            await engine.dispose()

    asyncio.run(scenario())
