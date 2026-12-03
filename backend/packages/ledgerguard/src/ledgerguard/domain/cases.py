"""Investigation case state machine (blueprint: reject invalid transitions in the domain).

open ─┐
summarizing ─┤ (worker)          assign / note: any non-closed state, no status change
summarized ──┼── escalate ──> escalated
needs_review ┘── approve / decline ──> closed (final; only note afterwards)
"""

from __future__ import annotations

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
