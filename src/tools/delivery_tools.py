"""Delivery Agent tools — actual delivery vs. estimate, carrier vs. shipping limit."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.data.loader import Dataset

AGENT = "delivery_agent"


def _days_between(later: datetime | None, earlier: datetime | None) -> float | None:
    if later is None or earlier is None:
        return None
    return round((later - earlier).total_seconds() / 86400.0, 2)


def collect_delivery_facts(dataset: Dataset, order_id: str) -> dict[str, Any]:
    view = dataset.view(AGENT)

    order = view.order(order_id)
    if order is None:
        return {
            "order_id": order_id,
            "order_exists": False,
            "delivered_late": None,
            "late_seller_ids": [],
            "shipping_limits": [],
        }

    delivered_customer = order["order_delivered_customer_date"]
    estimated = order["order_estimated_delivery_date"]
    delivered_carrier = order["order_delivered_carrier_date"]

    # A missing timestamp is "no such event", never an inference (PLAN §3).
    delivered_late = (
        None
        if delivered_customer is None or estimated is None
        else delivered_customer > estimated
    )

    shipping_limits = []
    late_seller_ids: list[str] = []
    for row in view.items(order_id):
        limit = row["shipping_limit_date"]
        after_limit = (
            None
            if delivered_carrier is None or limit is None
            else delivered_carrier > limit
        )
        shipping_limits.append(
            {
                "order_item_id": row["order_item_id"],
                "seller_id": row["seller_id"],
                "shipping_limit_date": limit,
                "carrier_handoff_after_limit": after_limit,
            }
        )
        if after_limit and row["seller_id"] not in late_seller_ids:
            late_seller_ids.append(row["seller_id"])

    return {
        "order_id": order_id,
        "order_exists": True,
        "order_status": order["order_status"],
        "delivered_customer_date": delivered_customer,
        "estimated_delivery_date": estimated,
        "delivered_carrier_date": delivered_carrier,
        "delivered_late": delivered_late,
        "days_late": _days_between(delivered_customer, estimated),
        "carrier_handoff_known": delivered_carrier is not None,
        "shipping_limits": shipping_limits,
        "late_seller_ids": late_seller_ids,
    }
