"""The console's demo-merchant switch, /v1/demo (ADR-055): who may use it, and its errors."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from fastapi.testclient import TestClient

from apps.api.main import create_app
from ledgerguard.application.demo import (
    ATTACK_COOLDOWN_S,
    AttackCoolingDownError,
    AttackKind,
    DemoStatus,
)
from tests.helpers import make_settings

SECRET = "demo-control-test-secret-0123456789abcdef"
DEMO_TENANT = uuid4()


class FakeControl:
    def __init__(self, online: bool = True) -> None:
        self.online = online
        self.running_until: datetime | None = None
        self.attacks: list[str] = []
        self.cooling = False

    async def status(self) -> DemoStatus:
        return DemoStatus(
            simulator_online=self.online,
            running=self.running_until is not None,
            running_until=self.running_until,
            rate_per_s=2.0 if self.running_until else 0.0,
            sent=0,
            decisions={},
            labels_reported=0,
        )

    async def start(self, minutes: int, requested_by: str) -> DemoStatus:
        self.running_until = datetime.now(UTC) + timedelta(minutes=minutes)
        return await self.status()

    async def stop(self, requested_by: str) -> DemoStatus:
        self.running_until = None
        return await self.status()

    async def request_attack(self, kind: AttackKind, requested_by: str) -> DemoStatus:
        if self.cooling:
            raise AttackCoolingDownError(7)
        self.cooling = True
        self.attacks.append(kind)
        return await self.status()


def token(role: str, tenant: UUID | None) -> str:
    meta: dict[str, Any] = {"role": role}
    if tenant is not None:
        meta["tenant_id"] = str(tenant)
    claims = {
        "iss": "ledgerguard-dev",
        "aud": "authenticated",
        "sub": f"{role}-1",
        "exp": int(time.time()) + 600,
        "app_metadata": meta,
    }
    return "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")


def client(control: FakeControl | None, demo_tenant: UUID | None = DEMO_TENANT) -> TestClient:
    app = create_app(make_settings(jwt_secret=SECRET, demo_tenant_id=demo_tenant), probes=[])
    if control is not None:
        app.state.demo_control = control
    return TestClient(app)


def test_demo_tenant_analyst_and_admin_can_use_it_others_get_404() -> None:
    with client(FakeControl()) as http:
        own = http.get("/v1/demo", headers={"Authorization": token("analyst", DEMO_TENANT)})
        admin = http.get("/v1/demo", headers={"Authorization": token("admin", None)})
        other = http.get("/v1/demo", headers={"Authorization": token("analyst", uuid4())})
        anonymous = http.get("/v1/demo")
    assert own.status_code == 200
    assert own.json()["simulator_online"] is True
    assert admin.status_code == 200
    assert other.status_code == 404
    assert anonymous.status_code == 401


def test_without_a_demo_tenant_the_endpoint_does_not_exist() -> None:
    with client(None, demo_tenant=None) as http:
        resp = http.get("/v1/demo", headers={"Authorization": token("admin", None)})
    assert resp.status_code == 404


def test_start_stop_and_the_run_length_bound() -> None:
    control = FakeControl()
    auth = {"Authorization": token("analyst", DEMO_TENANT)}
    with client(control) as http:
        started = http.post("/v1/demo/start", json={"minutes": 5}, headers=auth)
        too_long = http.post("/v1/demo/start", json={"minutes": 31}, headers=auth)
        stopped = http.post("/v1/demo/stop", headers=auth)
    assert started.status_code == 200
    assert started.json()["running"] is True
    assert too_long.status_code == 422
    assert stopped.json()["running"] is False


def test_attacks_need_the_simulator_and_respect_the_cooldown() -> None:
    auth = {"Authorization": token("analyst", DEMO_TENANT)}
    offline = FakeControl(online=False)
    with client(offline) as http:
        resp = http.post("/v1/demo/attacks", json={"kind": "card_testing"}, headers=auth)
    assert resp.status_code == 503
    assert offline.attacks == []

    control = FakeControl()
    with client(control) as http:
        first = http.post("/v1/demo/attacks", json={"kind": "device_ring"}, headers=auth)
        second = http.post("/v1/demo/attacks", json={"kind": "card_testing"}, headers=auth)
        unknown = http.post("/v1/demo/attacks", json={"kind": "phishing"}, headers=auth)
    assert first.status_code == 202
    assert second.status_code == 409
    assert second.headers["retry-after"] == "7"
    assert second.json()["type"] == "urn:ledgerguard:problem:demo-cooldown"
    assert unknown.status_code == 422
    assert control.attacks == ["device_ring"]
    assert ATTACK_COOLDOWN_S >= 10
