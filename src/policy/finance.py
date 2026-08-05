"""The single place where BRL amounts are computed and rounded (README §4)."""

from __future__ import annotations

from typing import Any

from src.policy.rules import Verdict
from src.util import money


def build_financial_resolution(
    order_facts: dict[str, Any],
    payment_facts: dict[str, Any],
    verdict: Verdict,
) -> dict[str, Any]:
    item_total = money(order_facts.get("item_total_brl", 0.0))
    freight_total = money(order_facts.get("freight_total_brl", 0.0))
    payment_total = money(payment_facts.get("payment_total_brl", 0.0))

    if verdict.refund_basis == "payment_total":
        refund = payment_total
    elif verdict.refund_basis == "freight_total":
        refund = freight_total
    else:
        refund = 0.0

    return {
        "currency": "BRL",
        "item_total_brl": item_total,
        "freight_total_brl": freight_total,
        "payment_total_brl": payment_total,
        "recommended_refund_brl": money(refund),
    }


def case_status_for(refund_brl: float) -> str:
    return "action_required" if money(refund_brl) > 0 else "no_action"
