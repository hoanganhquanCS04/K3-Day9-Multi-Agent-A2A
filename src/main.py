from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.agents import (
    ConfidenceCalibrationAgent,
    CoordinatorAgent,
    DeliveryAgent,
    OrderSellerAgent,
    PaymentAgent,
)
from src.config import load_dotenv, openai_api_key, openai_model
from src.data_loader import OlistDataStore
from src.evidence import EvidenceComposerAgent
from src.llm_reviewer import LLMReviewAgent
from src.output_builder import OutputBuilder
from src.policy import PolicyAgent
from src.reconciler import ReconciliationAgent
from src.verifier import VerifierAgent


ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
LOGGING_DIR = ROOT / "logging"
DATA_DIR = ROOT / "data"


def main() -> None:
    load_dotenv(ROOT / ".env")
    OUTPUT_DIR.mkdir(exist_ok=True)
    LOGGING_DIR.mkdir(exist_ok=True)

    for old_output in OUTPUT_DIR.glob("EC_*.json"):
        old_output.unlink()

    data = OlistDataStore(DATA_DIR).load()
    coordinator = CoordinatorAgent()
    order_agent = OrderSellerAgent()
    payment_agent = PaymentAgent()
    delivery_agent = DeliveryAgent()
    policy_agent = PolicyAgent()
    confidence_agent = ConfidenceCalibrationAgent()
    evidence_agent = EvidenceComposerAgent()
    llm_agent = LLMReviewAgent(openai_api_key(), openai_model())
    reconciliation_agent = ReconciliationAgent()
    verifier = VerifierAgent()
    output_builder = OutputBuilder()

    trace_path = LOGGING_DIR / "trace.jsonl"
    trace_temp_path = LOGGING_DIR / "trace.jsonl.tmp"
    with trace_temp_path.open("w", encoding="utf-8") as trace:
        for input_path in sorted(INPUT_DIR.glob("EC_*.json")):
            with input_path.open("r", encoding="utf-8") as handle:
                case = json.load(handle)

            case_info = coordinator.prepare_case(case)
            bundle = data.get_bundle(case_info["order_id"])
            if not bundle["order"]:
                raise ValueError(f"{case_info['case_id']}: order not found: {case_info['order_id']}")

            order_analysis = order_agent.analyze(bundle)
            payment_analysis = payment_agent.analyze(bundle)
            delivery_analysis = delivery_agent.analyze(bundle)
            decision = policy_agent.resolve(order_analysis, payment_analysis, delivery_analysis)
            decision = confidence_agent.calibrate(decision)
            evidence_ids = evidence_agent.compose(bundle, decision["cause_code"])
            candidate_output = output_builder.build(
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
            verifier.verify(candidate_output, facts, bundle)

            llm_review = llm_agent.review(
                order_analysis,
                payment_analysis,
                delivery_analysis,
                candidate_output,
                decision["rule_evaluation"],
                evidence_ids,
            )
            final_decision, reconciliation = reconciliation_agent.reconcile(
                decision,
                llm_review,
            )
            final_evidence_ids = evidence_agent.compose(bundle, final_decision["cause_code"])
            output = output_builder.build(
                case_info,
                bundle,
                order_analysis,
                delivery_analysis,
                payment_analysis,
                final_decision,
                final_evidence_ids,
            )
            verifier.verify(output, facts, bundle)

            output_path = OUTPUT_DIR / input_path.name
            with output_path.open("w", encoding="utf-8") as handle:
                json.dump(output, handle, ensure_ascii=False, indent=2)
                handle.write("\n")

            trace.write(json.dumps({
                "case_id": case_info["case_id"],
                "order_id": case_info["order_id"],
                "agents": [
                    coordinator.name,
                    order_agent.name,
                    payment_agent.name,
                    delivery_agent.name,
                    policy_agent.name,
                    confidence_agent.name,
                    evidence_agent.name,
                    llm_agent.name,
                    reconciliation_agent.name,
                    verifier.name,
                ],
                "rule_evaluation": decision["rule_evaluation"],
                "deterministic_issue": decision["primary_issue"],
                "llm_verdict": llm_review["verdict"],
                "llm_reason": llm_review["reason"],
                "llm_field_checks": llm_review["field_checks"],
                "llm_evidence_issues": llm_review["evidence_issues"],
                "llm_output_applied": reconciliation["llm_output_applied"],
                "review_required": reconciliation["review_required"],
                "reconciliation_reason": reconciliation["reason"],
                "primary_issue": final_decision["primary_issue"],
                "case_status": final_decision["case_status"],
                "recommended_refund_brl": final_decision["recommended_refund_brl"],
                "status": "success",
            }, ensure_ascii=False) + "\n")

    trace_temp_path.replace(trace_path)

    metadata = {
        "model": openai_model(),
        "parameter_size": "not_disclosed_by_provider",
        "framework": "python-stdlib multi-agent pipeline + OpenAI critic agent",
        "runtime": "local Python 3.11",
        "policy_version": "EC_POLICY_V1",
        "provider": "OpenAI",
        "llm_role": "field_level_audit_only_no_direct_output_mutation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    with (LOGGING_DIR / "metadata.json").open("w", encoding="utf-8") as handle:
        json.dump(metadata, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
