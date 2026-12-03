"""Opaque keyset cursors: stable, constant-cost pages however deep the client goes."""

from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any


class InvalidCursorError(ValueError):
    """The cursor is not one this API issued."""


def encode_cursor(values: dict[str, Any]) -> str:
    raw = json.dumps(values, default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> dict[str, Any]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidCursorError("malformed cursor") from exc
    if not isinstance(data, dict):
        raise InvalidCursorError("malformed cursor")
    return data
