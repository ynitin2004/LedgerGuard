"""M14 (ADR-052): case due times and separation of duties on escalated cases (pure domain)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from ledgerguard.domain.cases import (
    OPEN_STATES,
    ActionNotPermittedError,
    check_permitted,
    sla_for,
)


def test_sla_by_priority() -> None:
    assert sla_for(1) == timedelta(hours=4)  # engine declines first
    assert sla_for(2) == timedelta(hours=24)


@pytest.mark.parametrize("status", sorted(OPEN_STATES - {"escalated"} | {"closed"}))
@pytest.mark.parametrize("action", ["assign", "approve", "decline", "escalate", "note"])
def test_no_restriction_outside_escalation(status: str, action: str) -> None:
    check_permitted(status, action, actor_id="a", actor_role="analyst", assigned_to="b")


@pytest.mark.parametrize("action", ["assign", "approve", "decline", "note"])
def test_admin_may_do_anything_on_an_escalated_case(action: str) -> None:
    check_permitted("escalated", action, actor_id="root", actor_role="admin", assigned_to=None)


def test_escalated_case_analyst_rules() -> None:
    def check(action: str, actor: str, assigned_to: str | None) -> None:
        check_permitted(
            "escalated", action, actor_id=actor, actor_role="analyst", assigned_to=assigned_to
        )

    check("approve", "bea", "bea")  # the assignee closes
    check("decline", "bea", "bea")
    check("note", "ana", "bea")  # anyone may add a note
    for action, actor, assigned in [
        ("approve", "ana", "bea"),
        ("decline", "ana", None),
        ("assign", "bea", "bea"),  # not even the assignee reassigns
        ("assign", "ana", None),
    ]:
        with pytest.raises(ActionNotPermittedError):
            check(action, actor, assigned)
