"""Small shared helpers: money rounding and JSON-safe conversion."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any


def money(value: float) -> float:
    """Every BRL amount in the system goes through here (README §4)."""
    return round(float(value) + 0.0, 2)


def iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat(sep=" ")


def to_jsonable(value: Any) -> Any:
    """Recursively convert facts/findings into something `json.dumps` accepts."""
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ")
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(v) for v in value]
    return value
