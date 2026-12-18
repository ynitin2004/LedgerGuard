"""Demo merchant control (ADR-055): start, stop and attack requests from the console.

The demo merchant (``scripts/demo_merchant.py``) is a client of the public API like any
merchant. The console controls it only through this small shared state; nothing here
touches financial state, decisions or the hot path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

AttackKind = Literal["card_testing", "account_takeover", "device_ring"]
ATTACK_KINDS: tuple[AttackKind, ...] = ("card_testing", "account_takeover", "device_ring")

# Bounds the console can ask for. The simulator stops on its own when the time is up, so
# a forgotten session cannot spend the LLM budget for hours.
MAX_RUN_MINUTES = 30
ATTACK_COOLDOWN_S = 20


@dataclass(frozen=True, slots=True)
class AttackRecord:
    kind: str
    at: datetime
    payments: int
    decisions: dict[str, int]


@dataclass(frozen=True, slots=True)
class DemoStatus:
    simulator_online: bool
    running: bool
    running_until: datetime | None
    rate_per_s: float
    sent: int
    decisions: dict[str, int]
    labels_reported: int
    # The simulator's own ground truth against the API's real decisions, this session:
    # fraud_sent/approved/review/decline and legit_sent/approved/review/decline.
    scorecard: dict[str, int] = field(default_factory=dict)
    attacks: list[AttackRecord] = field(default_factory=list)
    pending_attacks: int = 0
    cooldown_s: int = 0


class AttackCoolingDownError(Exception):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(f"another attack was requested less than {ATTACK_COOLDOWN_S} s ago")
        self.retry_after_s = retry_after_s


class DemoControl(Protocol):
    async def status(self) -> DemoStatus: ...

    async def start(self, minutes: int, requested_by: str) -> DemoStatus: ...

    async def stop(self, requested_by: str) -> DemoStatus: ...

    async def request_attack(self, kind: AttackKind, requested_by: str) -> DemoStatus:
        """Queue an attack; raises AttackCoolingDownError inside the cooldown."""
        ...
