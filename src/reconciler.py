from __future__ import annotations

from copy import deepcopy

from src.policy import payment_reconciled
from src.utils import money


ISSUE_MAP = {
    "canceled_order_paid": {
        "cause_code": "ORDER_CANCELED_AFTER_PAYMENT",
        "case_status": "action_required",
        "actions": ["issue_full_refund"],
    },
    "unavailable_order_paid": {
        "cause_code": "ORDER_UNAVAILABLE_AFTER_PAYMENT",
        "case_status": "action_required",
        "actions": ["issue_full_refund"],
    },
    "late_delivery_seller": {
        "cause_code": "SELLER_HANDOFF_AFTER_LIMIT",
        "case_status": "action_required",
        "actions": ["refund_freight"],
    },
    "late_delivery_logistics": {
        "cause_code": "CARRIER_DELIVERED_AFTER_ESTIMATE",
        "case_status": "action_required",
        "actions": ["refund_freight"],
    },
    "valid_split_payment": {
        "cause_code": "MULTIPLE_PAYMENTS_RECONCILED",
        "case_status": "no_action",
        "actions": ["explain_valid_split_payment"],
    },
    "unsupported_late_claim": {
        "cause_code": "DELIVERY_WITHIN_ESTIMATE",
        "case_status": "no_action",
        "actions": ["reject_late_refund"],
    },
}


class ReconciliationAgent:
    name = "reconciliation"

    def reconcile(
        self,
        candidate_decision: dict,
        llm_review: dict,
        order_analysis: dict,
        payment_analysis: dict,
        delivery_analysis: dict,
    ) -> tuple[dict, dict]:
        highest_issue = self.highest_supported_issue(order_analysis, payment_analysis, delivery_analysis)

        if llm_review.get("verdict") != "PATCH":
            return candidate_decision, {"patch_accepted": False, "reason": llm_review.get("reason", "no patch")}

        patch = llm_review.get("patch") or {}
        issue = patch.get("primary_issue")
        if issue not in ISSUE_MAP:
            return candidate_decision, {"patch_accepted": False, "reason": f"invalid patch issue: {issue}"}

        if issue != highest_issue:
            return candidate_decision, {
                "patch_accepted": False,
                "reason": f"patch issue {issue} is not highest-priority supported issue {highest_issue}",
            }

        if not self._issue_supported(issue, order_analysis, payment_analysis, delivery_analysis):
            return candidate_decision, {"patch_accepted": False, "reason": f"patch issue not supported by computed facts: {issue}"}

        normalized = self._decision_for_issue(issue, order_analysis, payment_analysis, delivery_analysis)
        return normalized, {"patch_accepted": True, "reason": llm_review.get("reason", "")}

    def highest_supported_issue(self, order_analysis: dict, payment_analysis: dict, delivery_analysis: dict) -> str:
        for issue in ISSUE_MAP:
            if self._issue_supported(issue, order_analysis, payment_analysis, delivery_analysis):
                return issue
        return "unsupported_late_claim"

    def _issue_supported(self, issue: str, order_analysis: dict, payment_analysis: dict, delivery_analysis: dict) -> bool:
        status = order_analysis["order_status"]
        payment_total = payment_analysis["payment_total_brl"]
        reconciled = payment_reconciled(
            order_analysis["item_total_brl"],
            order_analysis["freight_total_brl"],
            payment_total,
        )

        if issue == "canceled_order_paid":
            return status == "canceled" and payment_total > 0
        if issue == "unavailable_order_paid":
            return status == "unavailable" and payment_total > 0
        if issue == "late_delivery_seller":
            return delivery_analysis["delivered_late"] and delivery_analysis["seller_handoff_late"]
        if issue == "late_delivery_logistics":
            return delivery_analysis["delivered_late"] and not delivery_analysis["seller_handoff_late"]
        if issue == "valid_split_payment":
            return payment_analysis["payment_count"] >= 2 and reconciled and not delivery_analysis["delivered_late"]
        if issue == "unsupported_late_claim":
            return not delivery_analysis["delivered_late"] and reconciled
        return False

    def _decision_for_issue(
        self,
        issue: str,
        order_analysis: dict,
        payment_analysis: dict,
        delivery_analysis: dict,
    ) -> dict:
        config = ISSUE_MAP[issue]
        responsible_parties: list[dict] = []
        refund = 0.0
        confidence = 0.94

        if issue in {"canceled_order_paid", "unavailable_order_paid"}:
            responsible_parties = [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]
            refund = payment_analysis["payment_total_brl"]
            confidence = 0.97
        elif issue == "late_delivery_seller":
            seller_id = (delivery_analysis["late_seller_ids"] or order_analysis["seller_ids"])[0]
            responsible_parties = [{"party_type": "seller", "party_id": seller_id}]
            refund = order_analysis["freight_total_brl"]
            confidence = 0.95
        elif issue == "late_delivery_logistics":
            responsible_parties = [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}]
            refund = order_analysis["freight_total_brl"]
            confidence = 0.94
        elif issue == "valid_split_payment":
            confidence = 0.93
        elif issue == "unsupported_late_claim":
            confidence = 0.91

        decision = deepcopy(config)
        return {
            "primary_issue": issue,
            "case_status": decision["case_status"],
            "cause_code": decision["cause_code"],
            "responsible_parties": responsible_parties,
            "recommended_refund_brl": money(refund),
            "resolution_actions": decision["actions"],
            "confidence": confidence,
        }
