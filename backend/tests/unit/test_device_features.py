"""M11 device features, the device_ring generator and rule set 1.1 (pure, no I/O)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ledgerguard.infrastructure.risk_assets import load_model_file, load_policy, load_rules
from ledgerguard.risk.dataset import build_rows
from ledgerguard.risk.engine import RiskEngine
from ledgerguard.risk.features import (
    DeviceHistoryItem,
    HistoryItem,
    PaymentAttempt,
    compute_features,
    velocity_from_history,
)
from ledgerguard.synthetic import SyntheticConfig, SyntheticTxn, generate

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)
DEVICE_FEATURES = (
    "has_device",
    "device_customers_30d",
    "customer_devices_30d",
    "device_new_for_customer",
    "device_failed_24h",
)


def attempt(device: str | None, customer: str = "cus_a") -> PaymentAttempt:
    return PaymentAttempt(2500, "USD", "m_1", "5411", customer_token=customer, device_id=device)


def own(ago: timedelta, device: str | None) -> HistoryItem:
    return HistoryItem(NOW - ago, 2000, "USD", "m_1", "5411", "settled_sim", device_id=device)


def on_device(ago: timedelta, customer: str, status: str = "settled_sim") -> DeviceHistoryItem:
    return DeviceHistoryItem(NOW - ago, customer, status)


def snapshot(
    a: PaymentAttempt, history: list[HistoryItem], device: list[DeviceHistoryItem]
) -> dict[str, float]:
    return compute_features(a, history, NOW, velocity_from_history(history, NOW), device)


def test_no_device_gives_zeros_and_leaves_the_other_features_unchanged() -> None:
    history = [own(timedelta(days=1), "dev_aaaaaaaa")]
    with_device = snapshot(attempt(None), history, [on_device(timedelta(hours=1), "cus_b")])
    before_m11 = compute_features(
        PaymentAttempt(2500, "USD", "m_1", "5411"),
        history,
        NOW,
        velocity_from_history(history, NOW),
    )
    assert all(with_device[f] == 0 for f in DEVICE_FEATURES)
    assert with_device == before_m11


def test_device_customers_count_the_current_customer_and_respect_the_window() -> None:
    device = [
        on_device(timedelta(days=2), "cus_b"),
        on_device(timedelta(days=3), "cus_b"),  # same customer twice counts once
        on_device(timedelta(days=4), "cus_c"),
        on_device(timedelta(days=31), "cus_old"),  # outside 30 days
        on_device(timedelta(days=1), "cus_a"),  # the paying customer
    ]
    f = snapshot(attempt("dev_shared01"), [], device)
    assert f["has_device"] == 1
    assert f["device_customers_30d"] == 3  # a, b, c
    # A device nobody used before: only the paying customer.
    assert snapshot(attempt("dev_fresh001"), [], [])["device_customers_30d"] == 1


def test_device_failures_count_every_customer_in_24_hours() -> None:
    device = [
        on_device(timedelta(hours=1), "cus_b", "failed_sim"),
        on_device(timedelta(hours=2), "cus_c", "failed_sim"),
        on_device(timedelta(hours=3), "cus_c", "settled_sim"),
        on_device(timedelta(hours=25), "cus_d", "failed_sim"),  # older than 24 h
    ]
    assert snapshot(attempt("dev_shared01"), [], device)["device_failed_24h"] == 2


def test_customer_devices_and_new_device() -> None:
    history = [
        own(timedelta(days=1), "dev_phone001"),
        own(timedelta(days=2), "dev_laptop01"),
        own(timedelta(days=3), None),  # an older payment without a device
    ]
    known = snapshot(attempt("dev_phone001"), history, [])
    assert (known["customer_devices_30d"], known["device_new_for_customer"]) == (2, 0)
    new = snapshot(attempt("dev_unknown1"), history, [])
    assert (new["customer_devices_30d"], new["device_new_for_customer"]) == (3, 1)
    # No history, no "new device" signal.
    assert snapshot(attempt("dev_unknown1"), [], [])["device_new_for_customer"] == 0


def test_a_tenant_that_starts_sending_devices_does_not_flag_every_customer() -> None:
    # History from before the client sent device_id: no known device, so not "new".
    history = [own(timedelta(days=1), None), own(timedelta(days=2), None)]
    f = snapshot(attempt("dev_first001"), history, [])
    assert (f["device_new_for_customer"], f["customer_devices_30d"]) == (0, 1)


# sha256 of the pre-M11 generator's output for SyntheticConfig(customers=200, days=10),
# computed with synthetic.py from before commit 5aa9ff1 (fields as in _fingerprint).
PRE_M11_OUTPUT = "cf29231b028120f111ff40058a342fccc1d2149de147779b65dfd70f5740d878"


def _fingerprint(txns: list[SyntheticTxn]) -> str:
    rows = [
        (
            t.customer_token,
            t.merchant_id,
            t.merchant_category,
            t.amount_minor,
            t.currency,
            t.created_at.isoformat(),
            t.status,
            t.is_fraud,
            t.pattern,
        )
        for t in txns
    ]
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def test_default_generator_output_is_unchanged_by_m11() -> None:
    cfg = SyntheticConfig(customers=200, days=10)
    plain = generate(cfg)
    assert _fingerprint(plain) == PRE_M11_OUTPUT
    assert all(t.device_id is None for t in plain)
    with_devices = generate(SyntheticConfig(customers=200, days=10, devices=True))
    no_rings = [t for t in with_devices if t.pattern != "device_ring"]
    key = [(t.customer_token, t.created_at, t.amount_minor, t.status, t.is_fraud) for t in plain]
    assert key == [
        (t.customer_token, t.created_at, t.amount_minor, t.status, t.is_fraud) for t in no_rings
    ]
    with_id = sum(t.device_id is not None for t in with_devices)
    assert 0.6 < with_id / len(with_devices) < 0.95  # device_id is optional (share 0.8)


def test_device_rings_are_new_customers_on_one_device() -> None:
    txns = generate(SyntheticConfig(customers=300, days=10, devices=True, device_rings=5))
    rings: dict[str, set[str]] = {}
    for t in txns:
        if t.pattern == "device_ring":
            assert t.is_fraud
            assert t.device_id is not None
            rings.setdefault(t.device_id, set()).add(t.customer_token)
    assert len(rings) == 5
    assert all(5 <= len(c) <= 15 for c in rings.values())
    legit_tokens = {t.customer_token for t in txns if t.pattern != "device_ring"}
    assert not any(c & legit_tokens for c in rings.values())  # tokens never seen before


def test_rings_reach_the_shared_device_threshold_and_households_do_not() -> None:
    txns = generate(SyntheticConfig(customers=600, days=15, devices=True, device_rings=10))
    rows = build_rows(txns)
    ring = [r for r in rows if r.is_fraud and r.customer_token.startswith("cus_r")]
    legit = [r for r in rows if not r.is_fraud]
    assert max(r.features["device_customers_30d"] for r in legit) <= 3  # households of 2-3
    assert sum(r.features["device_customers_30d"] >= 4 for r in ring) > len(ring) / 2


@pytest.fixture(scope="module")
def engines() -> tuple[RiskEngine, RiskEngine]:
    model = load_model_file(ROOT / "models" / "lr-v1.json")
    policy = load_policy(ROOT, "1.0")
    return (
        RiskEngine(rules=load_rules(ROOT, "1.0"), model=model, policy=policy),
        RiskEngine(rules=load_rules(ROOT, "1.1"), model=model, policy=policy),
    )


def test_rule_set_1_1_is_1_0_plus_two_device_rules() -> None:
    old, new = load_rules(ROOT, "1.0"), load_rules(ROOT, "1.1")
    assert new.rules[: len(old.rules)] == old.rules
    assert [r.code for r in new.rules[len(old.rules) :]] == ["SHARED_DEVICE", "DEVICE_FAIL_BURST"]


def test_without_a_device_1_1_decides_exactly_like_1_0(
    engines: tuple[RiskEngine, RiskEngine],
) -> None:
    old, new = engines
    for row in build_rows(generate(SyntheticConfig(customers=150, days=10))):
        a, b = old.evaluate(row.features), new.evaluate(row.features)
        assert (a.decision, a.score, a.reason_codes) == (b.decision, b.score, b.reason_codes)


@pytest.mark.parametrize(
    ("feature", "value", "code"),
    [
        ("device_customers_30d", 3, None),
        ("device_customers_30d", 4, "SHARED_DEVICE"),
        ("device_failed_24h", 4, None),
        ("device_failed_24h", 5, "DEVICE_FAIL_BURST"),
    ],
)
def test_device_rule_thresholds(
    engines: tuple[RiskEngine, RiskEngine], feature: str, value: int, code: str | None
) -> None:
    base = build_rows(generate(SyntheticConfig(customers=50, days=5)))[-1].features
    outcome = engines[1].evaluate({**base, "has_device": 1, feature: value})
    device_codes = {"SHARED_DEVICE", "DEVICE_FAIL_BURST"} & set(outcome.reason_codes)
    assert device_codes == ({code} if code else set())


def test_a_pre_m11_snapshot_still_replays_under_1_0(
    engines: tuple[RiskEngine, RiskEngine],
) -> None:
    # Decisions stored before M11 have no device keys; their versions (rules@1.0, lr-v1)
    # never read them, so verify-decisions keeps working on old rows.
    row = build_rows(generate(SyntheticConfig(customers=50, days=5)))[-1].features
    old_snapshot = {k: v for k, v in row.items() if k not in DEVICE_FEATURES}
    assert engines[0].evaluate(old_snapshot) == engines[0].evaluate(row)
