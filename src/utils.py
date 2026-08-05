from __future__ import annotations

from datetime import datetime


def money(value: float) -> float:
    return round(float(value) + 1e-9, 2)


def as_float(value: object) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)


def parse_olist_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return None


def first_n_unique(values: list[str], limit: int) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))[:limit]
