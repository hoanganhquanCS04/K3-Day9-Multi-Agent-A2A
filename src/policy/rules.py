"""EC_POLICY_V1 ladder — the deterministic arbiter of the whole system.

Rules are evaluated top to bottom and the first match wins (README §4).
The LLM agents may argue; this module decides.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.config import MAX_PARTIES

PLATFORM_PARTY = {"party_type": "platform", "party_id": "OLIST_PLATFORM"}
LOGISTICS_PARTY = {"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}


@dataclass
class Verdict:
    primary_issue: str
    root_cause: str
    action: str
    responsible_parties: list[dict[str, str]] = field(default_factory=list)
    refund_basis: str = "none"  # payment_total | freight_total | none
    late_seller_ids: list[str] = field(default_factory=list)
    degraded: bool = False
    # True when every field the matched rule compares was present in the CSV.
    # If so the decision is pure arithmetic and an agent disagreeing with it is
    # simply wrong, so its dissent must not move `confidence`.
    inputs_complete: bool = True
    rule_id: int = 0
    rationale: str = ""


def apply_policy(
    order_facts: dict[str, Any],
    payment_facts: dict[str, Any],
    delivery_facts: dict[str, Any],
) -> Verdict:
    status = order_facts.get("order_status")
    payment_total = payment_facts.get("payment_total_brl", 0.0)
    delivered_late = delivery_facts.get("delivered_late")
    late_sellers = list(delivery_facts.get("late_seller_ids", []))
    carrier_known = bool(delivery_facts.get("carrier_handoff_known"))
    has_items = order_facts.get("item_count", 0) > 0

    # Every timestamp the late-delivery rules compare is present, so rules 3/4
    # rest on nothing but date arithmetic.
    timing_complete = (
        delivery_facts.get("delivered_customer_date") is not None
        and delivery_facts.get("estimated_delivery_date") is not None
        and carrier_known
        and has_items
        and all(
            row.get("shipping_limit_date") is not None
            for row in delivery_facts.get("shipping_limits", [])
        )
    )

    if not order_facts.get("order_exists", False):
        return Verdict(
            primary_issue="unsupported_late_claim",
            root_cause="DELIVERY_WITHIN_ESTIMATE",
            action="reject_late_refund",
            degraded=True,
            inputs_complete=False,
            rule_id=0,
            rationale="claimed_order_id not found in orders table",
        )

    # Rule 1 — canceled order that was already paid for.
    if status == "canceled" and payment_total > 0:
        return Verdict(
            primary_issue="canceled_order_paid",
            root_cause="ORDER_CANCELED_AFTER_PAYMENT",
            action="issue_full_refund",
            responsible_parties=[dict(PLATFORM_PARTY)],
            refund_basis="payment_total",
            rule_id=1,
            rationale=f"order_status=canceled with payment_total={payment_total:.2f}",
        )

    # Rule 2 — unavailable order that was already paid for.
    if status == "unavailable" and payment_total > 0:
        return Verdict(
            primary_issue="unavailable_order_paid",
            root_cause="ORDER_UNAVAILABLE_AFTER_PAYMENT",
            action="issue_full_refund",
            responsible_parties=[dict(PLATFORM_PARTY)],
            refund_basis="payment_total",
            rule_id=2,
            rationale=f"order_status=unavailable with payment_total={payment_total:.2f}",
        )

    # Rule 3 — delivered late and the seller missed its handoff deadline.
    if delivered_late is True and late_sellers:
        return Verdict(
            primary_issue="late_delivery_seller",
            root_cause="SELLER_HANDOFF_AFTER_LIMIT",
            action="refund_freight",
            responsible_parties=[
                {"party_type": "seller", "party_id": sid}
                for sid in late_sellers[:MAX_PARTIES]
            ],
            refund_basis="freight_total",
            late_seller_ids=late_sellers,
            inputs_complete=timing_complete,
            rule_id=3,
            rationale=(
                "delivered_customer_date > estimated and carrier handoff after "
                f"shipping_limit_date for seller(s) {', '.join(late_sellers)}"
            ),
        )

    # Rule 4 — delivered late but the seller handed off on time (or we cannot
    # prove otherwise, in which case we do not blame the seller).
    if delivered_late is True:
        return Verdict(
            primary_issue="late_delivery_logistics",
            root_cause="CARRIER_DELIVERED_AFTER_ESTIMATE",
            action="refund_freight",
            responsible_parties=[dict(LOGISTICS_PARTY)],
            refund_basis="freight_total",
            degraded=not (carrier_known and has_items),
            inputs_complete=timing_complete,
            rule_id=4,
            rationale=(
                "delivered_customer_date > estimated and no seller handed off "
                "after its shipping_limit_date"
            ),
        )

    # Rule 5 — several payment rows that reconcile against item + freight.
    if payment_facts.get("is_split_payment") and payment_facts.get("reconciled"):
        return Verdict(
            primary_issue="valid_split_payment",
            root_cause="MULTIPLE_PAYMENTS_RECONCILED",
            action="explain_valid_split_payment",
            refund_basis="none",
            rule_id=5,
            rationale=(
                f"{payment_facts['payment_count']} payment rows reconcile within "
                f"{payment_facts['tolerance_brl']:.2f} BRL"
            ),
        )

    # Rule 6 — delivered on time and the money adds up: the claim is unsupported.
    if delivered_late is False and payment_facts.get("reconciled"):
        return Verdict(
            primary_issue="unsupported_late_claim",
            root_cause="DELIVERY_WITHIN_ESTIMATE",
            action="reject_late_refund",
            refund_basis="none",
            inputs_complete=delivery_facts.get("delivered_customer_date") is not None
            and delivery_facts.get("estimated_delivery_date") is not None,
            rule_id=6,
            rationale="delivered_customer_date <= estimated and payments reconcile",
        )

    # Nothing matched cleanly (e.g. never delivered, or payments do not add up
    # without being a split). No verifiable ground for a refund.
    return Verdict(
        primary_issue="unsupported_late_claim",
        root_cause="DELIVERY_WITHIN_ESTIMATE",
        action="reject_late_refund",
        refund_basis="none",
        degraded=True,
        inputs_complete=False,
        rule_id=0,
        rationale=(
            f"no ladder rule matched (status={status}, delivered_late={delivered_late}, "
            f"reconciled={payment_facts.get('reconciled')})"
        ),
    )
