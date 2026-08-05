"""Run all 50 cases through the LangGraph multi-agent pipeline.

    python run_all.py                 # full multi-agent run
    python run_all.py --no-llm        # deterministic only (same numbers, no API)
    python run_all.py --concurrency 6
    python run_all.py --resume        # skip cases whose output already verifies
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import src.config as config  # noqa: E402
from src.data.loader import load_dataset  # noqa: E402
from src.graph.build import build_graph  # noqa: E402
from src.graph.nodes import build_initial_state  # noqa: E402
from src.pipeline import read_case, write_output  # noqa: E402
from src.trace import TraceWriter  # noqa: E402
from src.verifier import verify  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Multi-agent dispute resolution runner")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--no-llm", action="store_true", help="skip every API call")
    parser.add_argument("--resume", action="store_true", help="keep valid outputs")
    parser.add_argument("--limit", type=int, default=0, help="only run the first N cases")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.no_llm:
        config.LLM_ENABLED = False

    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()

    dataset = load_dataset()
    trace = TraceWriter(config.TRACE_PATH, truncate=True)
    graph = build_graph(dataset, trace)

    case_paths = sorted(config.INPUT_DIR.glob("EC_*.json"))
    if args.limit:
        case_paths = case_paths[: args.limit]

    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    def already_valid(case_id: str) -> bool:
        path = config.OUTPUT_DIR / f"{case_id}.json"
        if not path.exists():
            return False
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False
        return verify(doc, dataset, case_id)["ok"]

    results: dict[str, dict[str, Any]] = {}
    failures: list[str] = []
    llm_calls = 0
    fallback_calls = 0

    def run_case(path: Path) -> tuple[str, dict[str, Any] | None]:
        case = read_case(path)
        case_id = case["case_id"]
        if args.resume and already_valid(case_id):
            return case_id, None
        final = graph.invoke(build_initial_state(case))
        return case_id, final

    with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        for index, (case_id, final) in enumerate(pool.map(run_case, case_paths), start=1):
            if final is None:
                print(f"[{index:>2}/{len(case_paths)}] {case_id}  skipped (already valid)")
                continue

            document = final["document"]
            validation = final.get("validation", {})
            if not validation.get("ok"):
                failures.append(f"{case_id}: {'; '.join(validation.get('errors', []))}")
            write_output(document, config.OUTPUT_DIR)
            results[case_id] = final

            for key in ("order_finding", "payment_finding", "delivery_finding"):
                if (final.get(key) or {}).get("source") == "llm":
                    llm_calls += 1
                else:
                    fallback_calls += 1

            assessment = document["assessment"]
            print(
                f"[{index:>2}/{len(case_paths)}] {case_id}  "
                f"{assessment['primary_issue']:<24} conf={assessment['confidence']} "
                f"refund={document['financial_resolution']['recommended_refund_brl']:>8.2f}"
                + ("  REPAIRED" if final.get("repair_attempts") else "")
            )

    elapsed = time.perf_counter() - started
    finished_at = datetime.now(timezone.utc)

    issues = Counter(
        doc["document"]["assessment"]["primary_issue"] for doc in results.values()
    )
    statuses = Counter(
        doc["document"]["assessment"]["case_status"] for doc in results.values()
    )
    confidences = Counter(
        doc["document"]["assessment"]["confidence"] for doc in results.values()
    )
    disputed = sum(1 for doc in results.values() if doc.get("discrepancies"))

    metadata = {
        "model": config.MODEL_NAME,
        "parameter_size": config.MODEL_PARAM_SIZE,
        "parameter_size_note": config.MODEL_PARAM_SIZE_NOTE,
        "provider": config.MODEL_PROVIDER,
        "framework": "langgraph",
        "policy_version": config.POLICY_VERSION,
        "agents": [
            "coordinator",
            "order_seller_agent",
            "payment_agent",
            "delivery_agent",
            "policy_agent",
            "verifier_agent",
        ],
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "wall_clock_seconds": round(elapsed, 2),
            "cases_processed": len(results),
            "concurrency": args.concurrency,
            "llm_enabled": config.LLM_ENABLED,
            "llm_findings": llm_calls,
            "fallback_findings": fallback_calls,
            "total_tokens": trace.total_tokens,
            "trace_messages": trace.total_messages,
        },
    }
    config.METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.METADATA_PATH.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"\n{len(results)} case(s) in {elapsed:.1f}s   tokens={trace.total_tokens}")
    print(f"llm findings={llm_calls}  fallback findings={fallback_calls}")
    print(f"cases with an agent/engine discrepancy: {disputed}")
    print("\nprimary_issue:", dict(issues.most_common()))
    print("case_status  :", dict(statuses.most_common()))
    print("confidence   :", dict(sorted(confidences.items(), reverse=True)))
    print(f"\nwrote {config.METADATA_PATH}")
    print(f"wrote {config.TRACE_PATH} ({trace.total_messages} messages)")

    if failures:
        print(f"\n{len(failures)} VERIFIER FAILURE(S):")
        for line in failures:
            print(f"  - {line}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
