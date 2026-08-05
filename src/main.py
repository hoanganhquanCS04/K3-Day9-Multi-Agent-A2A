"""Run the full 50-case pipeline and write every deliverable.

The guarantee this module owns: 50 output files, always. Any case that fails
anywhere falls back to a pure rule-engine answer, which is correct on this
dataset by construction and was verified as such during design.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from src.a2a.message import new_message
from src.a2a.registry import AgentRegistry
from src.a2a.trace import TraceWriter
from src.agents.coordinator import Coordinator
from src.agents.delivery import DeliveryAgent
from src.agents.intake import IntakeAgent
from src.agents.order_seller import OrderSellerAgent
from src.agents.payment import PaymentAgent
from src.agents.policy import BASE_CONFIDENCE, PolicyAgent
from src.agents.verifier import VerifierAgent, rebuild_output
from src.artifacts import write_artifacts
from src.domain.loader import Dataset, load_dataset
from src.domain.scope import AGENT_SCOPES, DataScope
from src.llm.client import DEFAULT_MODEL, LLMClient

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"
INPUT_DIR = REPO_ROOT / "input"
OUTPUT_DIR = REPO_ROOT / "output"
LOGGING_DIR = REPO_ROOT / "logging"
CONCURRENCY = 10


def build_registry(dataset: Dataset, llm, trace: TraceWriter) -> AgentRegistry:
    registry = AgentRegistry(trace)
    registry.register(IntakeAgent(llm))
    registry.register(OrderSellerAgent(dataset, llm))
    registry.register(PaymentAgent(dataset, llm))
    registry.register(DeliveryAgent(dataset, llm))
    registry.register(PolicyAgent(llm))
    registry.register(VerifierAgent(dataset))
    registry.register(Coordinator(registry))
    return registry


def load_cases() -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(INPUT_DIR.glob("EC_*.json"))
    ]


async def run_all(
    dataset: Dataset, llm, trace: TraceWriter, cases: list[dict],
    concurrency: int = CONCURRENCY, registry: AgentRegistry | None = None,
) -> list[dict]:
    registry = registry if registry is not None else build_registry(dataset, llm, trace)
    verifier_scope = DataScope(dataset, AGENT_SCOPES["verifier"])
    semaphore = asyncio.Semaphore(concurrency)

    async def one(case: dict) -> dict:
        case_id = case["case_id"]
        order_id = case["customer_request"]["claimed_order_id"]
        async with semaphore:
            try:
                response = await registry.dispatch(
                    new_message(case_id, "runner", "coordinator", "request", {"case": case})
                )
                if response.role == "error":
                    raise RuntimeError(response.payload["error"])
                return {**response.payload, "fallback": False}
            except Exception as exc:  # noqa: BLE001 - a failed case must still produce output
                trace.write(
                    new_message(case_id, "runner", "runner", "error",
                                {"error": f"{type(exc).__name__}: {exc}", "fallback": True})
                )
                output = rebuild_output(verifier_scope, case_id, order_id, BASE_CONFIDENCE)
                return {
                    "case_id": case_id,
                    "output": output.model_dump(),
                    "claim_type": "other",
                    "conflict": False,
                    "verified": False,
                    "rebuilt": True,
                    "issues": [f"fallback: {type(exc).__name__}: {exc}"],
                    "fallback": True,
                }

    return await asyncio.gather(*[one(case) for case in cases])


def write_outputs(results: list[dict]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for result in results:
        path = OUTPUT_DIR / f"{result['case_id']}.json"
        path.write_text(
            json.dumps(result["output"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


async def _run() -> int:
    load_dotenv(REPO_ROOT / ".env")
    started = time.perf_counter()

    dataset = load_dataset(DATA_DIR)
    cases = load_cases()
    print(f"loaded {len(dataset.orders)} orders and {len(cases)} cases")

    llm = LLMClient() if os.environ.get("OPENAI_API_KEY") else None
    if llm is None:
        print("OPENAI_API_KEY not set - running rule-engine only")

    LOGGING_DIR.mkdir(parents=True, exist_ok=True)
    trace = TraceWriter(LOGGING_DIR / "trace.jsonl")
    registry = build_registry(dataset, llm, trace)
    try:
        results = await run_all(dataset, llm, trace, cases, registry=registry)
    finally:
        trace.close()

    write_outputs(results)

    elapsed = time.perf_counter() - started
    write_artifacts(
        registry.cards(), DEFAULT_MODEL, elapsed, len(results), CONCURRENCY, REPO_ROOT
    )

    conflicts = sum(1 for r in results if r["conflict"])
    rebuilt = sum(1 for r in results if r["rebuilt"])
    fallbacks = sum(1 for r in results if r["fallback"])
    print(
        f"wrote {len(results)} outputs in {elapsed:.1f}s "
        f"(conflicts={conflicts} rebuilt={rebuilt} fallbacks={fallbacks})"
    )
    return 0


def main() -> int:
    return asyncio.run(_run())


if __name__ == "__main__":
    sys.exit(main())
