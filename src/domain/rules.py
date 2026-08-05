"""EC_POLICY_V1 as a pure decision table.

Imports nothing from src/llm or src/agents so it stays independently
testable and can serve as the fallback whenever an LLM path fails.

Branch order is load-bearing:
  - `canceled` is checked before the late branches (see EC_008: canceled,
    carrier already took it, seller past its shipping limit).
  - `valid_split_payment` is checked after both late branches, because all
    nine real split-payment cases carry status `delivered`.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from src.domain.money import ZERO


def is_late(delivered_customer_at: datetime | None,
            estimated_delivery_at: datetime | None) -> bool:
    """True only when both timestamps exist and delivery landed after the estimate."""
    if delivered_customer_at is None or estimated_delivery_at is None:
        return False
    return delivered_customer_at > estimated_delivery_at


@dataclass(frozen=True, slots=True)
class CaseFacts:
    """Deterministic facts merged from the three domain agents' findings."""

    order_id: str
    order_status: str
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_at: datetime | None
    late_delivery: bool
    seller_handoff_late: bool
    violating_seller_id: str | None
    item_total: Decimal
    freight_total: Decimal
    payment_total: Decimal
    item_count: int
    payment_count: int
    payment_reconciled: bool
    seller_ids: list[str]
    item_keys: list[str]
    payment_keys: list[str]


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    primary_issue: str
    case_status: str
    root_causes: list[str]
    responsible_parties: list[tuple[str, str]]
    refund: Decimal
    actions: list[str]


def apply_policy(facts: CaseFacts) -> RuleOutcome:
    if facts.order_status == "canceled" and facts.payment_total > ZERO:
        return RuleOutcome(
            primary_issue="canceled_order_paid",
            case_status="action_required",
            root_causes=["ORDER_CANCELED_AFTER_PAYMENT"],
            responsible_parties=[("platform", "OLIST_PLATFORM")],
            refund=facts.payment_total,
            actions=["issue_full_refund"],
        )

    if facts.order_status == "unavailable" and facts.payment_total > ZERO:
        return RuleOutcome(
            primary_issue="unavailable_order_paid",
            case_status="action_required",
            root_causes=["ORDER_UNAVAILABLE_AFTER_PAYMENT"],
            responsible_parties=[("platform", "OLIST_PLATFORM")],
            refund=facts.payment_total,
            actions=["issue_full_refund"],
        )

    if facts.late_delivery and facts.seller_handoff_late and facts.violating_seller_id:
        # One cause only. CARRIER_DELIVERED_AFTER_ESTIMATE is true here too, but it
        # is Delivery's code for the *logistics* branch; naming it as a second cause
        # blames the carrier for a delay the rule already attributed to the seller.
        return RuleOutcome(
            primary_issue="late_delivery_seller",
            case_status="action_required",
            root_causes=["SELLER_HANDOFF_AFTER_LIMIT"],
            responsible_parties=[("seller", facts.violating_seller_id)],
            refund=facts.freight_total,
            actions=["refund_freight"],
        )

    if facts.late_delivery:
        return RuleOutcome(
            primary_issue="late_delivery_logistics",
            case_status="action_required",
            root_causes=["CARRIER_DELIVERED_AFTER_ESTIMATE"],
            responsible_parties=[("logistics_provider", "LOGISTICS_PROVIDER")],
            refund=facts.freight_total,
            actions=["refund_freight"],
        )

    if facts.payment_count >= 2 and facts.payment_reconciled:
        return RuleOutcome(
            primary_issue="valid_split_payment",
            case_status="no_action",
            root_causes=["MULTIPLE_PAYMENTS_RECONCILED"],
            responsible_parties=[],
            refund=ZERO,
            actions=["explain_valid_split_payment"],
        )

    return RuleOutcome(
        primary_issue="unsupported_late_claim",
        case_status="no_action",
        root_causes=["DELIVERY_WITHIN_ESTIMATE"],
        responsible_parties=[],
        refund=ZERO,
        actions=["reject_late_refund"],
    )
