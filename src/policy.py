from __future__ import annotations

from src.utils import money


def payment_reconciled(item_total_brl: float, freight_total_brl: float, payment_total_brl: float) -> bool:
    expected = money(item_total_brl + freight_total_brl)
    return abs(payment_total_brl - expected) <= 0.10


class PolicyAgent:
    name = "policy"

    def resolve(self, order_analysis: dict, payment_analysis: dict, delivery_analysis: dict) -> dict:
        status = order_analysis["order_status"]
        item_total = order_analysis["item_total_brl"]
        freight_total = order_analysis["freight_total_brl"]
        payment_total = payment_analysis["payment_total_brl"]
        reconciled = payment_reconciled(item_total, freight_total, payment_total)

        if status == "canceled" and payment_total > 0:
            return self._decision(
                "canceled_order_paid",
                "action_required",
                "ORDER_CANCELED_AFTER_PAYMENT",
                [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}],
                payment_total,
                ["issue_full_refund"],
                0.95,
            )

        if status == "unavailable" and payment_total > 0:
            return self._decision(
                "unavailable_order_paid",
                "action_required",
                "ORDER_UNAVAILABLE_AFTER_PAYMENT",
                [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}],
                payment_total,
                ["issue_full_refund"],
                0.95,
            )

        if delivery_analysis["delivered_late"] and delivery_analysis["seller_handoff_late"]:
            seller_id = (delivery_analysis["late_seller_ids"] or order_analysis["seller_ids"] or ["UNKNOWN_SELLER"])[0]
            return self._decision(
                "late_delivery_seller",
                "action_required",
                "SELLER_HANDOFF_AFTER_LIMIT",
                [{"party_type": "seller", "party_id": seller_id}],
                freight_total,
                ["refund_freight"],
                0.92,
            )

        if delivery_analysis["delivered_late"]:
            return self._decision(
                "late_delivery_logistics",
                "action_required",
                "CARRIER_DELIVERED_AFTER_ESTIMATE",
                [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}],
                freight_total,
                ["refund_freight"],
                0.90,
            )

        if payment_analysis["payment_count"] >= 2 and reconciled:
            return self._decision(
                "valid_split_payment",
                "no_action",
                "MULTIPLE_PAYMENTS_RECONCILED",
                [],
                0.0,
                ["explain_valid_split_payment"],
                0.88,
            )

        return self._decision(
            "unsupported_late_claim",
            "no_action",
            "DELIVERY_WITHIN_ESTIMATE",
            [],
            0.0,
            ["reject_late_refund"],
            0.85 if reconciled else 0.72,
        )

    @staticmethod
    def _decision(
        primary_issue: str,
        case_status: str,
        cause_code: str,
        responsible_parties: list[dict],
        refund: float,
        actions: list[str],
        confidence: float,
    ) -> dict:
        return {
            "primary_issue": primary_issue,
            "case_status": case_status,
            "cause_code": cause_code,
            "responsible_parties": responsible_parties[:3],
            "recommended_refund_brl": money(refund),
            "resolution_actions": actions[:5],
            "confidence": confidence,
        }
