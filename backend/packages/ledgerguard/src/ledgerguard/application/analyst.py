"""Analyst use cases (M5): case queue, case detail, case actions, admin operations.

Every action runs in one database transaction that locks the case row, checks the state
machine, appends a ``case_actions`` row and an ``audit_events`` row, and for approve /
decline appends a new ``risk_decisions`` row plus a ``transaction.decision_overridden``
outbox event (merchants learn about it through webhooks). Nothing is ever updated in
place except the case's own status.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from ledgerguard.application.ports import (
    AnalystRecord,
    ApiClient,
    AuditEvent,
    CaseActionRecord,
    CaseFilters,
    CaseRecord,
    ModelSummary,
    NewLabel,
    Principal,
    UnitOfWork,
    UnitOfWorkFactory,
)
from ledgerguard.domain.cases import check_permitted, next_status, override_decision
from ledgerguard.domain.labels import LabelSource, OutcomeKind, analyst_label
from ledgerguard.domain.pagination import InvalidCursorError, decode_cursor, encode_cursor
from ledgerguard.events.schemas import Envelope, TransactionDecisionOverriddenV1


class CaseNotFoundError(Exception):
    """No case with this id is visible to the caller (missing or another tenant's)."""


class UnknownAssigneeError(Exception):
    """The assignee is not an analyst of the case's tenant (M14, ADR-052)."""


def payment_brief(evidence: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The queue's payment columns, from the case's own payment evidence (no extra query)."""
    for item in evidence:
        if item.get("kind") == "payment":
            return {k: item.get(k) for k in ("amount_minor", "currency", "merchant", "mcc")}
    return None


def engine_score(evidence: list[dict[str, Any]]) -> float | None:
    """The combined risk score the engine decided with, from the case's scores evidence."""
    for item in evidence:
        if item.get("kind") == "scores" and item.get("combined_score") is not None:
            return float(item["combined_score"])
    return None


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def case_view(c: CaseRecord, *, detail: bool = False) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": str(c.id),
        "transaction_id": str(c.transaction_id),
        "tenant_id": None if c.tenant_id is None else str(c.tenant_id),
        "decision": c.decision,
        "current_decision": c.current_decision or c.decision,
        "score": engine_score(c.evidence),
        "priority": c.priority,
        "status": c.status,
        "assigned_to": c.assigned_to,
        "due_at": _iso(c.due_at),
        "customer_token": c.customer_token,
        "payment_at": _iso(c.payment_at),
        "summary": c.summary,
        "payment": payment_brief(c.evidence),
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }
    if detail:
        view |= {
            "evidence": c.evidence,
            "evidence_refs": c.evidence_refs,
            "llm_model": c.llm_model,
            "prompt_version": c.prompt_version,
            "attempts": c.attempts,
            "last_error": c.last_error,
        }
    return view


def action_view(a: CaseActionRecord) -> dict[str, Any]:
    return {
        "action": a.action,
        "actor_id": a.actor_id,
        "actor_role": a.actor_role,
        "note": a.note,
        "from_status": a.from_status,
        "to_status": a.to_status,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


class ListCases:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def __call__(
        self, principal: Principal, filters: CaseFilters, cursor: str | None, limit: int
    ) -> tuple[list[dict[str, Any]], str | None]:
        after = None
        if cursor:
            c = decode_cursor(cursor)
            try:
                after = (int(c["p"]), datetime.fromisoformat(c["t"]), UUID(c["i"]))
            except (KeyError, ValueError) as exc:
                raise InvalidCursorError("malformed cursor") from exc
        async with self._uow_factory() as uow:
            rows = await uow.cases.list_for_tenant(principal.tenant_id, filters, after, limit + 1)
        page, more = rows[:limit], len(rows) > limit
        next_cursor = (
            encode_cursor({"p": page[-1].priority, "t": page[-1].created_at, "i": page[-1].id})
            if more
            else None
        )
        return [case_view(c) for c in page], next_cursor


class GetCase:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def __call__(self, principal: Principal, case_id: UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            case = await uow.cases.get_for_tenant(case_id, principal.tenant_id)
            if case is None:
                raise CaseNotFoundError(str(case_id))
            actions = await uow.case_actions.list_for_case(case_id)
            decisions = await uow.risk_decisions.list_for_transaction(case.transaction_id)
        view = case_view(case, detail=True)
        view["actions"] = [action_view(a) for a in actions]
        view["current_decision"] = decisions[-1].decision if decisions else case.decision
        return view


# Bounds for the related-entities graph; truncated=true says when they were hit. The
# payer's own edges are always kept, so each device stays explained.
RELATED_MAX_DEVICES = 10
RELATED_MAX_CUSTOMERS = 25


class GetRelated:
    """Customers linked to a case through shared devices (M11, ADR-047).

    Two hops from the case's customer: their devices, then every customer seen on those
    devices, within the same API client and the 30 days up to the payment. The case is
    looked up for the caller's tenant first, so another tenant's case is a 404.
    """

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def __call__(self, principal: Principal, case_id: UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            case = await uow.cases.get_for_tenant(case_id, principal.tenant_id)
            if case is None:
                raise CaseNotFoundError(str(case_id))
            graph = await uow.cases.related(
                case.transaction_id,
                max_devices=RELATED_MAX_DEVICES,
                max_customers=RELATED_MAX_CUSTOMERS,
            )
        if graph is None:
            raise CaseNotFoundError(str(case_id))
        devices = sorted({link.device_id for link in graph.links})
        customers = sorted({link.customer_token for link in graph.links} | {graph.customer_token})
        return {
            "case_id": str(case_id),
            "transaction_id": str(case.transaction_id),
            "customer_token": graph.customer_token,
            "device_id": graph.device_id,
            "window": {"days": 30, "until": graph.as_of.isoformat()},
            "nodes": [{"id": f"customer:{c}", "type": "customer"} for c in customers]
            + [{"id": f"device:{d}", "type": "device"} for d in devices],
            "edges": [
                {
                    "source": f"customer:{link.customer_token}",
                    "target": f"device:{link.device_id}",
                    "payments": link.payments,
                    "failed": link.failed,
                    "last_seen": link.last_seen.isoformat(),
                }
                for link in graph.links
            ],
            "truncated": graph.truncated,
        }


class ApplyCaseAction:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def __call__(
        self,
        principal: Principal,
        case_id: UUID,
        *,
        action: str,
        note: str | None,
        assignee: str | None,
        correlation_id: str | None,
    ) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            case = await uow.cases.get_for_tenant(case_id, principal.tenant_id, for_update=True)
            if case is None:
                raise CaseNotFoundError(str(case_id))
            new_status = next_status(case.status, action)  # raises InvalidTransitionError
            check_permitted(  # raises ActionNotPermittedError (M14, ADR-052)
                case.status,
                action,
                actor_id=principal.user_id,
                actor_role=principal.role,
                assigned_to=case.assigned_to,
            )
            metadata: dict[str, Any] = {"from": case.status, "to": new_status}
            override = override_decision(action)
            if override is not None:
                history = await uow.risk_decisions.list_for_transaction(case.transaction_id)
                latest = history[-1]
                decision_id = await uow.risk_decisions.add_override(
                    latest, override, principal.user_id
                )
                # M13 (ADR-051): the disposition is also a label, kept out of training
                # sets by default. The override's decision ID makes it unique.
                label = await uow.labels.add(
                    NewLabel(
                        client_id=case.client_id,
                        transaction_id=case.transaction_id,
                        kind=OutcomeKind.ANALYST_DISPOSITION,
                        label=analyst_label(override),
                        source=LabelSource.ANALYST,
                        external_id=str(decision_id),
                        occurred_at=None,
                        actor=principal.user_id,
                    )
                )
                metadata |= {
                    "previous_decision": latest.decision,
                    "decision": override,
                    "risk_decision_id": str(decision_id),
                    "label_id": None if label is None else str(label.id),
                }
                event = TransactionDecisionOverriddenV1(
                    transaction_id=case.transaction_id,
                    client_id=case.client_id,
                    case_id=case.id,
                    previous_decision=latest.decision,
                    decision=override,
                    risk_decision_id=decision_id,
                    actor_id=principal.user_id,
                    created_at=datetime.now().astimezone(),
                )
                await uow.outbox.add(
                    Envelope(
                        event_id=uuid4(),
                        event_type="transaction.decision_overridden",
                        schema_version=1,
                        aggregate_id=str(case.transaction_id),
                        payload=event.model_dump(mode="json"),
                        correlation_id=correlation_id,
                    ),
                    aggregate_type="transaction",
                )
            assigned = (assignee or principal.user_id) if action == "assign" else None
            if assigned and assigned != principal.user_id:
                target = await uow.analysts.get(assigned)
                if target is None or target.role != "analyst" or target.tenant_id != case.tenant_id:
                    raise UnknownAssigneeError(assigned)
            if assigned:
                metadata["assigned_to"] = assigned
            # Escalation hands the case on: the assignee is cleared, so whoever escalated
            # cannot close it as its assignee; an admin assigns it again (ADR-052).
            unassign = action == "escalate"
            if unassign and case.assigned_to:
                metadata["unassigned"] = case.assigned_to
            await uow.cases.set_status(case.id, new_status, assigned, override, unassign=unassign)
            await uow.case_actions.add(
                CaseActionRecord(
                    case_id=case.id,
                    actor_id=principal.user_id,
                    actor_role=principal.role,
                    action=action,
                    note=note,
                    from_status=case.status,
                    to_status=new_status,
                    correlation_id=correlation_id,
                )
            )
            await uow.audit.add(
                AuditEvent(
                    actor=f"user:{principal.user_id}",
                    action=f"case.{action}",
                    resource_type="investigation_case",
                    resource_id=str(case.id),
                    correlation_id=correlation_id,
                    metadata=metadata,
                )
            )
            await uow.commit()
        return await GetCase(self._uow_factory)(principal, case_id)


# --- analyst directory (M14, ADR-052) ------------------------------------------------------


class RecordAnalyst:
    """Keeps the caller in the analyst directory. Writes only when this process has not yet
    seen the user with these exact claims, so a steady session costs no extra writes."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, max_cached: int = 10_000) -> None:
        self._uow_factory = uow_factory
        self._seen: set[Principal] = set()
        self._max_cached = max_cached

    async def __call__(self, principal: Principal) -> None:
        if principal in self._seen:
            return
        async with self._uow_factory() as uow:
            await uow.analysts.record(principal)
            await uow.commit()
        if len(self._seen) >= self._max_cached:
            self._seen.clear()
        self._seen.add(principal)


def analyst_view(a: AnalystRecord) -> dict[str, Any]:
    return {
        "user_id": a.user_id,
        "role": a.role,
        "tenant_id": None if a.tenant_id is None else str(a.tenant_id),
        "email": a.email,
        "last_seen_at": a.last_seen_at.isoformat(),
    }


async def list_analysts(
    uow_factory: UnitOfWorkFactory, principal: Principal
) -> list[AnalystRecord]:
    """Analysts of the caller's tenant; an admin (no tenant) sees every tenant's analysts."""
    async with uow_factory() as uow:
        return await uow.analysts.list_for_tenant(principal.tenant_id)


# --- admin ---------------------------------------------------------------------------------


async def list_clients(uow_factory: UnitOfWorkFactory) -> list[ApiClient]:
    async with uow_factory() as uow:
        return await uow.api_clients.list_all()


async def set_client_status(
    uow_factory: UnitOfWorkFactory,
    principal: Principal,
    client_id: UUID,
    status: str,
    correlation_id: str | None,
) -> bool:
    async with uow_factory() as uow:
        found = await uow.api_clients.set_status(client_id, status)
        if found:
            await uow.audit.add(
                AuditEvent(
                    f"user:{principal.user_id}",
                    f"api_client.{status}",
                    "api_client",
                    str(client_id),
                    correlation_id,
                )
            )
            await uow.commit()
    return found


async def list_models(uow_factory: UnitOfWorkFactory) -> list[ModelSummary]:
    async with uow_factory() as uow:
        return await uow.models.list_models()


async def activate_model(
    uow_factory: UnitOfWorkFactory, actor: str, version: str, correlation_id: str | None
) -> bool:
    """Make ``version`` decide new payments; every API process swaps it in within
    ``model_refresh_s`` (M12). False if not registered; ModelNotServableError for a tree.
    """
    async with uow_factory() as uow:
        await uow.models.lock_roles()  # concurrent changes wait; `previous` stays true
        if await uow.models.get(version) is None:
            return False
        await uow.audit.add(
            AuditEvent(
                actor,
                "model.activate",
                "model",
                version,
                correlation_id,
                await _roles(uow, version),
            )
        )
        await uow.models.activate(version)
        await uow.commit()
    return True


async def _roles(uow: UnitOfWork, target: str) -> dict[str, Any]:
    """Audit metadata: the version replaced, and whether the target stops being shadow."""
    return {
        "previous": await uow.models.active_version(),
        "shadow_ended": await uow.models.shadow_version() == target,
    }


async def rollback_model(
    uow_factory: UnitOfWorkFactory, actor: str, correlation_id: str | None
) -> str | None:
    """Reactivate the most recently activated other version; None if there is none (M12).

    A toggle, not a history stack: rolling back twice returns to where it started.
    """
    async with uow_factory() as uow:
        await uow.models.lock_roles()
        target = await uow.models.previously_active()
        if target is None:
            return None
        await uow.audit.add(
            AuditEvent(
                actor, "model.rollback", "model", target, correlation_id, await _roles(uow, target)
            )
        )
        await uow.models.activate(target)
        await uow.commit()
    return target
