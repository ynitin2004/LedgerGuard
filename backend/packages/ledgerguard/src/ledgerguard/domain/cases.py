"""Investigation case state machine (blueprint: reject invalid transitions in the domain).

open ─┐
summarizing ─┤ (worker)          assign / note: any non-closed state, no status change
summarized ──┼── escalate ──> escalated
needs_review ┘── approve / decline ──> closed (final; only note afterwards)
"""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

CaseAction = Literal["assign", "approve", "decline", "escalate", "note"]
ACTIONS: tuple[str, ...] = ("assign", "approve", "decline", "escalate", "note")
OPEN_STATES = frozenset({"open", "summarizing", "summarized", "needs_review", "escalated"})


class InvalidTransitionError(Exception):
    """The action is not allowed in the case's current state."""


def next_status(status: str, action: str) -> str:
    if action not in ACTIONS:
        raise InvalidTransitionError(f"unknown action {action!r}")
    if action == "note":
        return status  # notes are always allowed, even on closed cases
    if status not in OPEN_STATES:
        raise InvalidTransitionError(f"case is {status}; only notes are allowed")
    if action == "assign":
        return status
    if action == "escalate":
        if status == "escalated":
            raise InvalidTransitionError("case is already escalated")
        return "escalated"
    return "closed"  # approve / decline


def override_decision(action: str) -> str | None:
    """The decision an action records as an override, if any."""
    return {"approve": "approve", "decline": "decline"}.get(action)


# --- M14 (ADR-052): due time and separation of duties ---------------------------------------

# Time to a final decision, by priority (1 = engine decline, 2 = review). Stored on the case
# when it opens, so a later change of these values never moves an existing case's due time.
SLA: dict[int, timedelta] = {1: timedelta(hours=4), 2: timedelta(hours=24)}


def sla_for(priority: int) -> timedelta:
    return SLA[priority]


class ActionNotPermittedError(Exception):
    """The caller may not take this action on this case (separation of duties)."""


def check_permitted(
    status: str, action: str, *, actor_id: str, actor_role: str, assigned_to: str | None
) -> None:
    """Escalated cases: only an admin reassigns them, and only the assignee or an admin
    closes them. Escalating clears the assignee (application layer), and without the first
    rule anyone could assign the case to themselves and close it, which would make the
    second meaningless."""
    if status != "escalated" or actor_role == "admin":
        return
    if action == "assign":
        raise ActionNotPermittedError("only an admin can reassign an escalated case")
    if override_decision(action) is not None and assigned_to != actor_id:
        raise ActionNotPermittedError("only the assignee or an admin can close an escalated case")
