from __future__ import annotations

from src.utils import as_decimal, money


def payment_reconciled(item_total_brl: float, freight_total_brl: float, payment_total_brl: float) -> bool:
    expected = as_decimal(money(as_decimal(item_total_brl) + as_decimal(freight_total_brl)))
    difference = abs(as_decimal(payment_total_brl) - expected)
    return difference <= as_decimal("0.10")


class PolicyAgent:
    name = "policy"

    def evaluate_rules(
        self,
        order_analysis: dict,
        payment_analysis: dict,
        delivery_analysis: dict,
    ) -> dict:
        status = order_analysis["order_status"]
        payment_total = payment_analysis["payment_total_brl"]
        reconciled = payment_reconciled(
            order_analysis["item_total_brl"],
            order_analysis["freight_total_brl"],
            payment_total,
        )
        delivered_late = delivery_analysis["delivered_late"]
        seller_handoff_late = delivery_analysis["seller_handoff_late"]

        supported = {
            "canceled_order_paid": status == "canceled" and payment_total > 0,
            "unavailable_order_paid": status == "unavailable" and payment_total > 0,
            "late_delivery_seller": delivered_late and seller_handoff_late,
            "late_delivery_logistics": delivered_late and not seller_handoff_late,
            "valid_split_payment": payment_analysis["payment_count"] >= 2 and reconciled,
            "unsupported_late_claim": not delivered_late and reconciled,
        }
        selected_issue = next((issue for issue, is_supported in supported.items() if is_supported), None)
        if selected_issue is None:
            selected_issue = "unsupported_late_claim"
        return {
            "supported_rules": supported,
            "selected_issue": selected_issue,
            "payment_reconciled": reconciled,
        }

    def resolve(self, order_analysis: dict, payment_analysis: dict, delivery_analysis: dict) -> dict:
        status = order_analysis["order_status"]
        item_total = order_analysis["item_total_brl"]
        freight_total = order_analysis["freight_total_brl"]
        payment_total = payment_analysis["payment_total_brl"]
        reconciled = payment_reconciled(item_total, freight_total, payment_total)
        rule_evaluation = self.evaluate_rules(order_analysis, payment_analysis, delivery_analysis)

        if status == "canceled" and payment_total > 0:
            return self._with_evaluation(self._decision(
                "canceled_order_paid",
                "action_required",
                "ORDER_CANCELED_AFTER_PAYMENT",
                [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}],
                payment_total,
                ["issue_full_refund"],
                0.95,
            ), rule_evaluation)

        if status == "unavailable" and payment_total > 0:
            return self._with_evaluation(self._decision(
                "unavailable_order_paid",
                "action_required",
                "ORDER_UNAVAILABLE_AFTER_PAYMENT",
                [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}],
                payment_total,
                ["issue_full_refund"],
                0.95,
            ), rule_evaluation)

        if delivery_analysis["delivered_late"] and delivery_analysis["seller_handoff_late"]:
            seller_id = (delivery_analysis["late_seller_ids"] or order_analysis["seller_ids"] or ["UNKNOWN_SELLER"])[0]
            return self._with_evaluation(self._decision(
                "late_delivery_seller",
                "action_required",
                "SELLER_HANDOFF_AFTER_LIMIT",
                [{"party_type": "seller", "party_id": seller_id}],
                freight_total,
                ["refund_freight"],
                0.92,
            ), rule_evaluation)

        if delivery_analysis["delivered_late"]:
            return self._with_evaluation(self._decision(
                "late_delivery_logistics",
                "action_required",
                "CARRIER_DELIVERED_AFTER_ESTIMATE",
                [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}],
                freight_total,
                ["refund_freight"],
                0.90,
            ), rule_evaluation)

        if payment_analysis["payment_count"] >= 2 and reconciled:
            return self._with_evaluation(self._decision(
                "valid_split_payment",
                "no_action",
                "MULTIPLE_PAYMENTS_RECONCILED",
                [],
                0.0,
                ["explain_valid_split_payment"],
                0.88,
            ), rule_evaluation)

        return self._with_evaluation(self._decision(
            "unsupported_late_claim",
            "no_action",
            "DELIVERY_WITHIN_ESTIMATE",
            [],
            0.0,
            ["reject_late_refund"],
            0.85 if reconciled else 0.72,
        ), rule_evaluation)

    @staticmethod
    def _with_evaluation(decision: dict, rule_evaluation: dict) -> dict:
        decision["rule_evaluation"] = rule_evaluation
        return decision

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
