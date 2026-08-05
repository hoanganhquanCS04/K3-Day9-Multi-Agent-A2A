from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.agents import CoordinatorAgent, DeliveryAgent, OrderSellerAgent, PaymentAgent
from src.data_loader import OlistDataStore
from src.output_builder import OutputBuilder
from src.policy import PolicyAgent
from src.verifier import VerifierAgent


ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
LOGGING_DIR = ROOT / "logging"
DATA_DIR = ROOT / "data"


def main() -> None:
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
    verifier = VerifierAgent()
    output_builder = OutputBuilder()

    trace_path = LOGGING_DIR / "trace.jsonl"
    with trace_path.open("w", encoding="utf-8") as trace:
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
            output = output_builder.build(
                case_info,
                bundle,
                order_analysis,
                payment_analysis,
                decision,
            )
            verifier.verify(output)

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
                    verifier.name,
                ],
                "primary_issue": decision["primary_issue"],
                "case_status": decision["case_status"],
                "recommended_refund_brl": decision["recommended_refund_brl"],
                "status": "success",
            }, ensure_ascii=False) + "\n")

    metadata = {
        "model": "deterministic-rule-engine",
        "parameter_size": "0B",
        "framework": "python-stdlib multi-agent pipeline",
        "runtime": "local Python 3.11",
        "policy_version": "EC_POLICY_V1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    with (LOGGING_DIR / "metadata.json").open("w", encoding="utf-8") as handle:
        json.dump(metadata, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
