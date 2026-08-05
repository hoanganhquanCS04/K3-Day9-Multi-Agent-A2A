"""Per-domain fact extraction.

Each builder reads only the tables its owning agent is granted, so handing a
narrow DataScope in is what demonstrates the boundary holds. Values are
JSON-safe because these dicts travel inside Finding.facts across the A2A
envelope: Decimal is stringified, datetime is ISO or None.

`full_facts` is for the Verifier alone, which holds the full scope and
rebuilds every fact independently rather than trusting a handoff.
"""

from datetime import datetime

from src.domain.money import SPLIT_TOLERANCE, ZERO, money_sum, to_money
from src.domain.rules import CaseFacts, is_late
from src.domain.scope import DataScope


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _from_iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _dedup(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def order_seller_facts(scope: DataScope, order_id: str) -> dict:
    """Reads orders, order_items, sellers. Answers: did the seller hand off on time?"""
    order = scope.get_order(order_id)
    items = scope.get_items(order_id)
    carrier_at = order.delivered_carrier_at if order else None

    violating_seller_id: str | None = None
    for item in items:
        if carrier_at and item.shipping_limit_at and carrier_at > item.shipping_limit_at:
            violating_seller_id = item.seller_id
            break

    seller_ids = _dedup([item.seller_id for item in items])
    return {
        "order_status": order.order_status if order else "unknown",
        "delivered_carrier_at": _iso(carrier_at),
        "item_total": str(money_sum(item.price for item in items)),
        "freight_total": str(money_sum(item.freight_value for item in items)),
        "item_count": len(items),
        "seller_ids": seller_ids,
        "item_keys": [f"{order_id}:{item.order_item_id}" for item in items],
        "seller_handoff_late": violating_seller_id is not None,
        "violating_seller_id": violating_seller_id,
        "unknown_sellers": [s for s in seller_ids if not scope.seller_exists(s)],
    }


def payment_facts(scope: DataScope, order_id: str) -> dict:
    """Reads order_payments and order_items. Answers: does the money reconcile?"""
    payments = scope.get_payments(order_id)
    items = scope.get_items(order_id)

    payment_total = money_sum(payment.payment_value for payment in payments)
    expected = money_sum(
        [item.price for item in items] + [item.freight_value for item in items]
    )
    difference = payment_total - expected

    return {
        "payment_total": str(payment_total),
        "payment_count": len(payments),
        "payment_keys": [f"{order_id}:{p.payment_sequential}" for p in payments],
        "payment_reconciled": abs(difference) <= SPLIT_TOLERANCE,
        "reconciliation_diff": str(difference),
        "payment_types": _dedup([p.payment_type for p in payments]),
    }


def delivery_facts(scope: DataScope, order_id: str) -> dict:
    """Reads orders. Answers: did the carrier deliver within the estimate?"""
    order = scope.get_order(order_id)
    delivered_at = order.delivered_customer_at if order else None
    estimated_at = order.estimated_delivery_at if order else None
    status = order.order_status if order else "unknown"

    return {
        "delivered_customer_at": _iso(delivered_at),
        "estimated_delivery_at": _iso(estimated_at),
        "late_delivery": is_late(delivered_at, estimated_at),
        "order_status": status,
        "missing_delivery_timestamp": status == "delivered" and delivered_at is None,
    }


def merge_facts(order_id: str, parts: dict[str, dict]) -> CaseFacts:
    """Combine the three findings into the CaseFacts the rule engine consumes.

    `order_status` is taken from the order_seller part; the delivery part
    reports it too, but ownership of order state belongs to order_seller.
    """
    order_seller = parts["order_seller"]
    payment = parts["payment"]
    delivery = parts["delivery"]

    return CaseFacts(
        order_id=order_id,
        order_status=order_seller["order_status"],
        delivered_carrier_at=_from_iso(order_seller["delivered_carrier_at"]),
        delivered_customer_at=_from_iso(delivery["delivered_customer_at"]),
        estimated_delivery_at=_from_iso(delivery["estimated_delivery_at"]),
        late_delivery=delivery["late_delivery"],
        seller_handoff_late=order_seller["seller_handoff_late"],
        violating_seller_id=order_seller["violating_seller_id"],
        item_total=to_money(order_seller["item_total"]),
        freight_total=to_money(order_seller["freight_total"]),
        payment_total=to_money(payment["payment_total"]),
        item_count=order_seller["item_count"],
        payment_count=payment["payment_count"],
        payment_reconciled=payment["payment_reconciled"],
        seller_ids=list(order_seller["seller_ids"]),
        item_keys=list(order_seller["item_keys"]),
        payment_keys=list(payment["payment_keys"]),
    )


def full_facts(scope: DataScope, order_id: str) -> CaseFacts:
    """Rebuild every fact from source. For the Verifier's independent pass."""
    return merge_facts(
        order_id,
        {
            "order_seller": order_seller_facts(scope, order_id),
            "payment": payment_facts(scope, order_id),
            "delivery": delivery_facts(scope, order_id),
        },
    )
