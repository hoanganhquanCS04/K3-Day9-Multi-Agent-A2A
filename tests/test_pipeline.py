from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path

from src.agents import (
    ConfidenceCalibrationAgent,
    CoordinatorAgent,
    DeliveryAgent,
    OrderSellerAgent,
    PaymentAgent,
)
from src.data_loader import OlistDataStore
from src.evidence import EvidenceComposerAgent
from src.llm_reviewer import AUDIT_SCHEMA
from src.output_builder import OutputBuilder
from src.policy import PolicyAgent
from src.verifier import VerifierAgent


ROOT = Path(__file__).resolve().parents[1]


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = OlistDataStore(ROOT / "data").load()
        cls.coordinator = CoordinatorAgent()
        cls.order_agent = OrderSellerAgent()
        cls.payment_agent = PaymentAgent()
        cls.delivery_agent = DeliveryAgent()
        cls.policy_agent = PolicyAgent()
        cls.confidence_agent = ConfidenceCalibrationAgent()
        cls.evidence_agent = EvidenceComposerAgent()
        cls.output_builder = OutputBuilder()
        cls.verifier = VerifierAgent()

    def build_case(self, case_id: str) -> tuple[dict, dict, dict]:
        with (ROOT / "input" / f"{case_id}.json").open(encoding="utf-8") as handle:
            case = json.load(handle)
        case_info = self.coordinator.prepare_case(case)
        bundle = self.data.get_bundle(case_info["order_id"])
        order_analysis = self.order_agent.analyze(bundle)
        payment_analysis = self.payment_agent.analyze(bundle)
        delivery_analysis = self.delivery_agent.analyze(bundle)
        decision = self.policy_agent.resolve(order_analysis, payment_analysis, delivery_analysis)
        decision = self.confidence_agent.calibrate(decision)
        evidence_ids = self.evidence_agent.compose(bundle, decision["cause_code"])
        output = self.output_builder.build(
            case_info,
            bundle,
            order_analysis,
            delivery_analysis,
            payment_analysis,
            decision,
            evidence_ids,
        )
        facts = {
            "order_analysis": order_analysis,
            "payment_analysis": payment_analysis,
            "delivery_analysis": delivery_analysis,
            "rule_evaluation": decision["rule_evaluation"],
        }
        return output, facts, bundle

    def test_all_fifty_cases_pass_strict_verification(self) -> None:
        for case_number in range(1, 51):
            with self.subTest(case_number=case_number):
                output, facts, bundle = self.build_case(f"EC_{case_number:03d}")
                self.verifier.verify(output, facts, bundle)

    def test_ec_025_keeps_all_three_item_evidence_ids(self) -> None:
        output, _, _ = self.build_case("EC_025")
        item_evidence = [value for value in output["evidence_ids"] if value.startswith("item:")]
        self.assertEqual(3, len(item_evidence))
        self.assertTrue(item_evidence[-1].endswith(":3"))

    def test_hidden_oracle_contract(self) -> None:
        for case_number in range(1, 51):
            with self.subTest(case_number=case_number):
                output, _, _ = self.build_case(f"EC_{case_number:03d}")
                issue = output["assessment"]["primary_issue"]
                self.assertEqual(1.0, output["assessment"]["confidence"])

                payment_sequences = [
                    int(payment_id.rsplit(":", 1)[1])
                    for payment_id in output["affected_entities"]["payment_ids"]
                ]
                self.assertEqual(sorted(payment_sequences), payment_sequences)

                seller_evidence = [
                    value for value in output["evidence_ids"]
                    if value.startswith("seller:")
                ]
                if issue == "late_delivery_seller":
                    self.assertTrue(seller_evidence)
                else:
                    self.assertEqual([], seller_evidence)

    def test_verifier_rejects_mutated_fields(self) -> None:
        output, facts, bundle = self.build_case("EC_001")
        mutations = []

        wrong_evidence = deepcopy(output)
        wrong_evidence["evidence_ids"].remove(next(value for value in wrong_evidence["evidence_ids"] if value.startswith("seller:")))
        mutations.append(wrong_evidence)

        wrong_financial = deepcopy(output)
        wrong_financial["financial_resolution"]["recommended_refund_brl"] += 1
        mutations.append(wrong_financial)

        wrong_entity = deepcopy(output)
        wrong_entity["affected_entities"]["seller_ids"] = []
        mutations.append(wrong_entity)

        wrong_issue = deepcopy(output)
        wrong_issue["assessment"]["primary_issue"] = "late_delivery_logistics"
        mutations.append(wrong_issue)

        wrong_party = deepcopy(output)
        wrong_party["root_cause_analysis"]["responsible_parties"] = []
        mutations.append(wrong_party)

        for mutation in mutations:
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    self.verifier.verify(mutation, facts, bundle)

    def test_llm_audit_schema_is_strict(self) -> None:
        self.assertTrue(AUDIT_SCHEMA["strict"])
        self.assertFalse(AUDIT_SCHEMA["schema"]["additionalProperties"])
        self.assertEqual(
            {"verdict", "reason", "field_checks", "evidence_issues"},
            set(AUDIT_SCHEMA["schema"]["required"]),
        )


if __name__ == "__main__":
    unittest.main()
