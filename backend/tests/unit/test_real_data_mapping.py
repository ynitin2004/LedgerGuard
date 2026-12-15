"""M16 (ADR-054 section 2): the IEEE-CIS field mapping of ``scripts/evaluate_real_data.py``.

The dataset itself is never in the repository (its rules forbid redistribution); these
tests build a few rows with the same column names.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")
pytest.importorskip("lightgbm")

ROOT = Path(__file__).resolve().parents[2]


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "evaluate_real_data", ROOT / "scripts" / "evaluate_real_data.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


rd = _script()

TRANSACTIONS = """\
TransactionID,isFraud,TransactionDT,TransactionAmt,ProductCD,card1,card2,card3,card4,card5,card6,addr1,P_emaildomain,C1,D1
1,0,86400,10.004,W,1000,111,150,visa,226,debit,315,gmail.com,1,0
2,1,86460,25.5,C,1000,111,150,visa,226,debit,315,,2,3
3,0,90000,7,W,2000,,150,mastercard,102,credit,,yahoo.com,,
4,0,172800,99.99,H,1000,111,150,visa,226,debit,315,gmail.com,4,1.0
"""
IDENTITY = """\
TransactionID,id_01,id_30,id_31,id_33,DeviceType,DeviceInfo
2,-5,Windows 10,chrome 63,1920x1080,desktop,Windows
3,0,,,,,
"""


@pytest.fixture
def data(tmp_path: Path) -> Path:
    # As the competition's zip files unpack: each CSV inside a folder of its own name.
    for name, text in (("train_transaction.csv", TRANSACTIONS), ("train_identity.csv", IDENTITY)):
        (tmp_path / name).mkdir()
        (tmp_path / name / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_mapping(data: Path) -> None:
    payments, y, seconds, raw, columns, counts = rd.load(data)
    assert list(y) == [0, 1, 0, 0]
    assert list(seconds) == [86400, 86460, 90000, 172800]
    first, second, third, _ = payments
    # One card at one billing region is the stand-in for a customer; blanks stay blank.
    assert first.customer_token == "1000|111|150|visa|226|debit|315"
    assert second.customer_token == first.customer_token
    assert third.customer_token == "2000||150|mastercard|102|credit|"
    assert (first.merchant_id, first.merchant_category, first.currency) == ("W", "W", "USD")
    assert (first.amount_minor, second.amount_minor, third.amount_minor) == (1000, 2550, 700)
    assert second.created_at - first.created_at == timedelta(seconds=60)
    assert {p.status for p in payments} == {"settled_sim"}  # the dataset has no failures
    # No identity row, or one with every device field empty, is no device.
    assert first.device_id is None
    assert second.device_id == "desktop|Windows|Windows 10|chrome 63|1920x1080"
    assert third.device_id is None
    assert counts["with_identity_row"] == 2
    assert counts["with_device"] == 1

    # The reference matrix: the label, the id and the time are not features.
    assert not {"TransactionID", "isFraud", "TransactionDT"} & set(columns)
    assert raw.shape == (4, len(columns))
    col = {c: k for k, c in enumerate(columns)}
    assert raw[1, col["TransactionAmt"]] == pytest.approx(25.5)
    assert list(raw[:, col["ProductCD"]]) == [0.0, 1.0, 0.0, 2.0]  # codes by first appearance
    assert math.isnan(raw[1, col["P_emaildomain"]])
    assert math.isnan(raw[2, col["C1"]])
    assert math.isnan(raw[0, col["id_01"]])  # no identity row: every identity column empty
    assert raw[1, col["id_01"]] == -5.0
    assert counts["categorical_columns"] == 9


def test_features_come_from_the_shared_walk_in_file_order(data: Path) -> None:
    payments, *_ = rd.load(data)
    x = rd.platform_features(payments, data / "platform_features.npz")
    at = {f: k for k, f in enumerate(rd.FEATURES)}
    assert "amount_minor" not in at
    assert len(rd.FEATURES) == 13
    # Row 2 is the same card one minute after row 1; row 4 a day later sees both.
    assert list(x[:, at["history_count_30d"]]) == [0, 1, 0, 2]
    assert list(x[:, at["velocity_5m"]]) == [0, 1, 0, 0]
    assert list(x[:, at["is_new_merchant"]]) == [0, 1, 0, 1]
    assert list(x[:, at["has_device"]]) == [0, 1, 0, 0]
    assert not x[:, at["failed_24h"]].any()
    # The cache holds the same values and is used on the next call.
    again = rd.platform_features(payments, data / "platform_features.npz")
    assert (again == x).all()


def test_a_column_mixing_numbers_and_text_is_refused() -> None:
    codes: list[dict[str, float] | None] = [None]
    seen = [False]
    assert rd._encode(["1.5"], codes, seen, ["c"]) == [1.5]
    with pytest.raises(ValueError, match="mixes numbers and text"):
        rd._encode(["visa"], codes, seen, ["c"])


def test_second_run_customer_key_adds_the_cards_start_day(data: Path) -> None:
    payments, *_, counts = rd.load(data, "card_address_start")
    first, second, third, fourth = payments
    card = "1000|111|150|visa|226|debit|315"
    # Day 1 with 0 days since the first payment: start day 1. Same card, 3 days: another.
    assert first.customer_token == f"{card}|1"
    assert second.customer_token == f"{card}|-2"
    # Day 2 with 1 day since the first payment is the first customer again.
    assert fourth.customer_token == first.customer_token
    assert third.customer_token == "2000||150|mastercard|102|credit||"  # no D1: empty part
    assert counts["without_start_day"] == 1
    with pytest.raises(ValueError, match="unknown customer key"):
        rd.load(data, "card")
