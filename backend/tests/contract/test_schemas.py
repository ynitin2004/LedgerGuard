"""Contract tests, schema side (M15; no Docker).

Every released (event type, version) has a frozen shape and an example on disk; the
model in code still has that exact shape; the example survives the Kafka round trip
(headers + JSON body) and parses; anything outside the released set is poison.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest

from ledgerguard.events.schemas import SCHEMAS, Envelope, PoisonMessageError
from tests.contract.released import (
    RELEASED_DIR,
    load_example,
    released,
    schema_path,
    shape,
    stem,
)

RELEASED = released()


def test_the_released_set_matches_the_files_on_disk() -> None:
    expected = {f"{stem(t, v)}.{kind}.json" for t, v in RELEASED for kind in ("schema", "example")}
    on_disk = {p.name for p in RELEASED_DIR.glob("*.json")}
    # A file without a SCHEMAS entry means a released version was removed from code:
    # consumers would dead-letter every event of it still in the retention window.
    assert on_disk == expected


@pytest.mark.parametrize(("event_type", "version"), RELEASED)
def test_a_released_version_keeps_its_frozen_shape(event_type: str, version: int) -> None:
    frozen = json.loads(schema_path(event_type, version).read_text("utf-8"))
    assert shape(SCHEMAS[(event_type, version)]) == frozen, (
        f"{event_type} v{version} is released and must not change; "
        f"add v{version + 1} next to it instead"
    )


@pytest.mark.parametrize(("event_type", "version"), RELEASED)
def test_the_example_covers_every_field_and_survives_the_wire(
    event_type: str, version: int
) -> None:
    payload = load_example(event_type, version)
    frozen = json.loads(schema_path(event_type, version).read_text("utf-8"))
    assert sorted(payload) == sorted(frozen["properties"])  # optional fields included too

    sent = Envelope(uuid4(), event_type, version, str(payload["transaction_id"]), payload, "c-1")
    received = Envelope.from_message(sent.aggregate_id.encode(), sent.value(), dict(sent.headers()))
    assert received == sent
    event = received.parse()
    assert isinstance(event, SCHEMAS[(event_type, version)])
    assert json.loads(event.model_dump_json()).keys() == payload.keys()


@pytest.mark.parametrize(("event_type", "version"), RELEASED)
def test_an_extra_or_missing_field_is_poison(event_type: str, version: int) -> None:
    payload = load_example(event_type, version)
    extra: dict[str, Any] = {**payload, "unexpected": 1}
    missing = {k: v for k, v in payload.items() if k != "client_id"}
    for body in (extra, missing):
        with pytest.raises(PoisonMessageError):
            Envelope(uuid4(), event_type, version, "a", body).parse()


@pytest.mark.parametrize(("event_type", "version"), RELEASED)
def test_an_unreleased_version_is_poison(event_type: str, version: int) -> None:
    payload = load_example(event_type, version)
    unreleased = max(v for t, v in RELEASED if t == event_type) + 1
    with pytest.raises(PoisonMessageError, match="unknown schema"):
        Envelope(uuid4(), event_type, unreleased, "a", payload).parse()
