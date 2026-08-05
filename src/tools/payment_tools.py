"""Payment Agent tools — reconcile payment rows against item + freight."""

from __future__ import annotations

from typing import Any

from src.config import PAYMENT_TOLERANCE_BRL
from src.data.loader import Dataset
from src.util import money

AGENT = "payment_agent"


def collect_payment_facts(dataset: Dataset, order_id: str) -> dict[str, Any]:
    view = dataset.view(AGENT)

    payments = view.payments(order_id)
    # The access matrix grants this agent only price + freight_value on items,
    # which is exactly what reconciliation needs.
    items = view.items(order_id)

    payment_total = money(sum(row["payment_value"] for row in payments))
    item_total = money(sum(row["price"] for row in items))
    freight_total = money(sum(row["freight_value"] for row in items))
    expected = money(item_total + freight_total)
    difference = money(payment_total - expected)

    return {
        "order_id": order_id,
        "payment_count": len(payments),
        "payments": [
            {
                "payment_sequential": row["payment_sequential"],
                "payment_type": row["payment_type"],
                "payment_installments": row["payment_installments"],
                "payment_value": money(row["payment_value"]),
            }
            for row in payments
        ],
        "payment_total_brl": payment_total,
        "item_total_brl": item_total,
        "freight_total_brl": freight_total,
        "expected_total_brl": expected,
        "difference_brl": difference,
        "is_split_payment": len(payments) >= 2,
        "reconciled": abs(difference) <= PAYMENT_TOLERANCE_BRL,
        "tolerance_brl": PAYMENT_TOLERANCE_BRL,
    }
