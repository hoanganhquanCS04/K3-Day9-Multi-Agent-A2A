"""Build `affected_entities`, applying the README §6 caps.

Ordering is deterministic. When the verdict blames specific sellers, their
items and IDs are listed first so that the 5-ID cap keeps what matters.
"""

from __future__ import annotations

from typing import Any

from src.config import MAX_ENTITY_IDS
from src.policy.rules import Verdict


def _prioritised_items(
    order_facts: dict[str, Any], blamed: list[str]
) -> list[dict[str, Any]]:
    items = list(order_facts.get("items", []))
    if not blamed:
        return items
    blame_set = set(blamed)
    # Stable partition: blamed sellers first, original order preserved inside.
    return [i for i in items if i["seller_id"] in blame_set] + [
        i for i in items if i["seller_id"] not in blame_set
    ]


def _prioritised_sellers(order_facts: dict[str, Any], blamed: list[str]) -> list[str]:
    sellers = list(order_facts.get("seller_ids", []))
    if not blamed:
        return sellers
    blame_set = set(blamed)
    return [s for s in sellers if s in blame_set] + [
        s for s in sellers if s not in blame_set
    ]


def build_affected_entities(
    order_id: str,
    order_facts: dict[str, Any],
    payment_facts: dict[str, Any],
    verdict: Verdict,
) -> dict[str, list[str]]:
    blamed = verdict.late_seller_ids
    items = _prioritised_items(order_facts, blamed)
    sellers = _prioritised_sellers(order_facts, blamed)

    order_ids = [order_id] if order_facts.get("order_exists") else []

    return {
        "order_ids": order_ids[:MAX_ENTITY_IDS],
        # README §6: no item row => item_ids and seller_ids stay empty.
        "item_ids": [
            f"{order_id}:{item['order_item_id']}" for item in items
        ][:MAX_ENTITY_IDS],
        "seller_ids": sellers[:MAX_ENTITY_IDS],
        "payment_ids": [
            f"{order_id}:{p['payment_sequential']}"
            for p in payment_facts.get("payments", [])
        ][:MAX_ENTITY_IDS],
    }
