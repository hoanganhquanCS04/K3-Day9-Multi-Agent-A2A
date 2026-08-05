from __future__ import annotations

import re

from src.policy import payment_reconciled


class VerifierAgent:
    name = "verifier"

    VALID_ISSUES = {
        "canceled_order_paid",
        "unavailable_order_paid",
        "late_delivery_seller",
        "late_delivery_logistics",
        "valid_split_payment",
        "unsupported_late_claim",
    }
    VALID_STATUSES = {"action_required", "no_action"}

    ISSUE_MAP = {
        "canceled_order_paid": ("ORDER_CANCELED_AFTER_PAYMENT", "action_required", ["issue_full_refund"]),
        "unavailable_order_paid": ("ORDER_UNAVAILABLE_AFTER_PAYMENT", "action_required", ["issue_full_refund"]),
        "late_delivery_seller": ("SELLER_HANDOFF_AFTER_LIMIT", "action_required", ["refund_freight"]),
        "late_delivery_logistics": ("CARRIER_DELIVERED_AFTER_ESTIMATE", "action_required", ["refund_freight"]),
        "valid_split_payment": ("MULTIPLE_PAYMENTS_RECONCILED", "no_action", ["explain_valid_split_payment"]),
        "unsupported_late_claim": ("DELIVERY_WITHIN_ESTIMATE", "no_action", ["reject_late_refund"]),
    }

    def verify(self, output: dict, facts: dict | None = None) -> None:
        required = {
            "case_id",
            "assessment",
            "affected_entities",
            "root_cause_analysis",
            "evidence_ids",
            "financial_resolution",
            "resolution_actions",
        }
        missing = required - set(output)
        if missing:
            raise ValueError(f"missing output keys: {sorted(missing)}")

        assessment = output["assessment"]
        if assessment["primary_issue"] not in self.VALID_ISSUES:
            raise ValueError(f"invalid primary_issue: {assessment['primary_issue']}")
        if assessment["case_status"] not in self.VALID_STATUSES:
            raise ValueError(f"invalid case_status: {assessment['case_status']}")
        if not 0 <= assessment["confidence"] <= 1:
            raise ValueError("confidence must be in [0, 1]")

        entities = output["affected_entities"]
        for key in ("order_ids", "item_ids", "seller_ids", "payment_ids"):
            if len(entities[key]) > 5:
                raise ValueError(f"too many {key}")

        if len(output["evidence_ids"]) > 10:
            raise ValueError("too many evidence_ids")
        policy_evidence = f"policy:{output['root_cause_analysis']['ranked_causes'][0]['cause_code']}"
        if policy_evidence not in output["evidence_ids"]:
            raise ValueError(f"missing policy evidence: {policy_evidence}")
        for evidence_id in output["evidence_ids"]:
            if not self._valid_evidence_id(evidence_id):
                raise ValueError(f"invalid evidence_id format: {evidence_id}")

        if len(output["root_cause_analysis"]["ranked_causes"]) > 3:
            raise ValueError("too many ranked causes")
        if len(output["root_cause_analysis"]["responsible_parties"]) > 3:
            raise ValueError("too many responsible parties")
        if len(output["resolution_actions"]) > 5:
            raise ValueError("too many resolution actions")
        self._verify_issue_mapping(output)

        if facts:
            self._verify_financial_policy(output, facts)

    @staticmethod
    def _valid_evidence_id(evidence_id: str) -> bool:
        patterns = (
            r"^order:[0-9a-f]+$",
            r"^item:[0-9a-f]+:\d+$",
            r"^payment:[0-9a-f]+:\d+$",
            r"^seller:[0-9a-f]+$",
            r"^policy:[A-Z_]+$",
        )
        return any(re.match(pattern, evidence_id) for pattern in patterns)

    def _verify_issue_mapping(self, output: dict) -> None:
        issue = output["assessment"]["primary_issue"]
        expected_cause, expected_status, expected_actions = self.ISSUE_MAP[issue]
        actual_cause = output["root_cause_analysis"]["ranked_causes"][0]["cause_code"]
        if actual_cause != expected_cause:
            raise ValueError(f"cause {actual_cause} does not match issue {issue}")
        if output["assessment"]["case_status"] != expected_status:
            raise ValueError(f"case_status does not match issue {issue}")
        if output["resolution_actions"] != expected_actions:
            raise ValueError(f"actions do not match issue {issue}")

    def _verify_financial_policy(self, output: dict, facts: dict) -> None:
        issue = output["assessment"]["primary_issue"]
        financial = output["financial_resolution"]
        item_total = facts["order_analysis"]["item_total_brl"]
        freight_total = facts["order_analysis"]["freight_total_brl"]
        payment_total = facts["payment_analysis"]["payment_total_brl"]
        refund = financial["recommended_refund_brl"]

        if financial["item_total_brl"] != item_total:
            raise ValueError("item_total does not match facts")
        if financial["freight_total_brl"] != freight_total:
            raise ValueError("freight_total does not match facts")
        if financial["payment_total_brl"] != payment_total:
            raise ValueError("payment_total does not match facts")

        if issue in {"canceled_order_paid", "unavailable_order_paid"} and refund != payment_total:
            raise ValueError("full refund issue must refund payment total")
        if issue in {"late_delivery_seller", "late_delivery_logistics"} and refund != freight_total:
            raise ValueError("late delivery issue must refund freight total")
        if issue in {"valid_split_payment", "unsupported_late_claim"} and refund != 0.0:
            raise ValueError("no-action issue must not refund")

        if issue == "valid_split_payment":
            if facts["payment_analysis"]["payment_count"] < 2:
                raise ValueError("valid_split_payment requires multiple payment rows")
            if not payment_reconciled(item_total, freight_total, payment_total):
                raise ValueError("valid_split_payment requires reconciled payment total")
