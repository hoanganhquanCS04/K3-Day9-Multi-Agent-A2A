from __future__ import annotations

import re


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

    def verify(self, output: dict) -> None:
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
