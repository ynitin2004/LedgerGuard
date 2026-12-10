"""Released event versions, frozen on disk (M15).

For every (event type, version) in ``SCHEMAS`` this directory holds two files:

- ``<type>.v<n>.schema.json``: the version's shape (field names, JSON types, formats,
  required fields, extra fields forbidden). A released version never changes; a change
  ships as a new version next to it (events/schemas.py).
- ``<type>.v<n>.example.json``: one payload of that version, taken from a real outbox row
  with the ids replaced. Consumers must accept it for as long as the version is in
  the retention window.

Adding a version: add it to ``SCHEMAS``, write its example by hand, then run
``uv run --directory backend python -m tests.contract.released`` to write the missing
shape file. The command never overwrites a file that exists.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ledgerguard.events.schemas import SCHEMAS

RELEASED_DIR = Path(__file__).resolve().parent / "released"
_PROSE = frozenset({"title", "description", "examples"})


_NAMED = frozenset({"properties", "$defs"})  # their keys are field / model names, not prose


def _strip(node: Any) -> Any:
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in sorted(node.items()):
            if k in _PROSE:
                continue
            if k in _NAMED and isinstance(v, dict):
                out[k] = {name: _strip(sub) for name, sub in sorted(v.items())}
            else:
                out[k] = _strip(v)
        return out
    if isinstance(node, list):
        return [_strip(v) for v in node]
    return node


def shape(model: type[BaseModel]) -> dict[str, Any]:
    """The model's whole JSON Schema (``$defs``, enums, patterns, lengths, bounds
    included) without titles, descriptions and examples: rewording a docstring is not a
    breaking change, but renaming, retyping, narrowing or constraining a field is."""
    stripped: dict[str, Any] = _strip(model.model_json_schema())
    return stripped


def stem(event_type: str, version: int) -> str:
    return f"{event_type}.v{version}"


def schema_path(event_type: str, version: int) -> Path:
    return RELEASED_DIR / f"{stem(event_type, version)}.schema.json"


def example_path(event_type: str, version: int) -> Path:
    return RELEASED_DIR / f"{stem(event_type, version)}.example.json"


def load_example(event_type: str, version: int) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(example_path(event_type, version).read_text("utf-8"))
    return data


def released() -> list[tuple[str, int]]:
    return sorted(SCHEMAS)


def write_missing() -> list[Path]:
    written = []
    for event_type, version in released():
        path = schema_path(event_type, version)
        if path.exists():
            continue
        body = json.dumps(shape(SCHEMAS[(event_type, version)]), indent=2, sort_keys=True)
        path.write_text(body + "\n", encoding="utf-8")
        written.append(path)
    return written


if __name__ == "__main__":
    for p in write_missing():
        sys.stdout.write(f"wrote {p.name}\n")
