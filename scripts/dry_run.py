"""T2.4 — run all 50 cases through the deterministic engine, no LLM involved.

This is the safety net: after this script passes, `output/` already holds a
submittable set of 50 valid documents.

    python -m scripts.dry_run
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import INPUT_DIR, OUTPUT_DIR  # noqa: E402
from src.data.loader import load_dataset  # noqa: E402
from src.pipeline import read_case, resolve_case, resolve_order_id, write_output  # noqa: E402
from src.verifier import verify  # noqa: E402


def main() -> int:
    started = time.perf_counter()
    dataset = load_dataset()
    print(f"loaded dataset in {time.perf_counter() - started:.1f}s")

    issues: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    failures: list[str] = []
    total_refund = 0.0

    case_paths = sorted(INPUT_DIR.glob("EC_*.json"))
    for path in case_paths:
        case = read_case(path)
        doc, _facts, _verdict = resolve_case(dataset, case)

        report = verify(doc, dataset, case["case_id"])
        if not report["ok"]:
            failures.append(f"{case['case_id']}: {'; '.join(report['errors'])}")

        write_output(doc, OUTPUT_DIR)
        issues[doc["assessment"]["primary_issue"]] += 1
        statuses[doc["assessment"]["case_status"]] += 1
        total_refund += doc["financial_resolution"]["recommended_refund_brl"]

        if not dataset.has_order(resolve_order_id(case)):
            failures.append(f"{case['case_id']}: claimed_order_id not found")

    print(f"\ncases: {len(case_paths)}   elapsed: {time.perf_counter() - started:.1f}s")
    print("\nprimary_issue distribution")
    for issue, count in issues.most_common():
        print(f"  {issue:<28} {count:>3}")
    print("\ncase_status distribution")
    for status, count in statuses.most_common():
        print(f"  {status:<28} {count:>3}")
    print(f"\ntotal recommended refund: {total_refund:.2f} BRL")

    if failures:
        print(f"\n{len(failures)} VERIFIER FAILURE(S):")
        for line in failures:
            print(f"  - {line}")
        return 1

    print("\nverifier: all outputs valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
