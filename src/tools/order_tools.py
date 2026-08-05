"""Order & Seller Agent tools — status, items, sellers, handoff deadlines."""

from __future__ import annotations

from typing import Any

from src.data.loader import Dataset
from src.util import money

AGENT = "order_seller_agent"


def collect_order_facts(dataset: Dataset, order_id: str) -> dict[str, Any]:
    view = dataset.view(AGENT)

    order = view.order(order_id)
    if order is None:
        return {
            "order_id": order_id,
            "order_exists": False,
            "order_status": None,
            "item_count": 0,
            "items": [],
            "seller_ids": [],
            "unknown_seller_ids": [],
            "item_total_brl": 0.0,
            "freight_total_brl": 0.0,
        }

    items = view.items(order_id)

    seller_ids: list[str] = []
    unknown_sellers: list[str] = []
    for row in items:
        sid = row["seller_id"]
        if sid not in seller_ids:
            seller_ids.append(sid)
            if view.seller(sid) is None:
                unknown_sellers.append(sid)

    return {
        "order_id": order_id,
        "order_exists": True,
        "order_status": order["order_status"],
        "purchase_timestamp": order["order_purchase_timestamp"],
        "approved_at": order["order_approved_at"],
        "item_count": len(items),
        "items": [
            {
                "order_item_id": row["order_item_id"],
                "product_id": row["product_id"],
                "seller_id": row["seller_id"],
                "shipping_limit_date": row["shipping_limit_date"],
                "price": money(row["price"]),
                "freight_value": money(row["freight_value"]),
            }
            for row in items
        ],
        "seller_ids": seller_ids,
        "unknown_seller_ids": unknown_sellers,
        # README §6: no item row => both totals are 0.0
        "item_total_brl": money(sum(row["price"] for row in items)),
        "freight_total_brl": money(sum(row["freight_value"] for row in items)),
    }
