"""T4.3 — independent audit of `output/` before submission.

Deliberately re-derives expectations from `input/` + the CSVs rather than
trusting anything the pipeline stored. Exits 1 on any error.

    python -m scripts.audit
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import INPUT_DIR, OUTPUT_DIR  # noqa: E402
from src.data.loader import load_dataset  # noqa: E402
from src.pipeline import read_case, resolve_order_id  # noqa: E402
from src.util import money  # noqa: E402
from src.verifier import verify  # noqa: E402


def main() -> int:
    dataset = load_dataset()
    errors: list[str] = []

    expected_ids = sorted(p.stem for p in INPUT_DIR.glob("EC_*.json"))
    actual_files = sorted(p.name for p in OUTPUT_DIR.glob("*"))
    expected_files = [f"{cid}.json" for cid in expected_ids]

    missing = sorted(set(expected_files) - set(actual_files))
    extra = sorted(set(actual_files) - set(expected_files))
    if missing:
        errors.append(f"missing output files: {', '.join(missing)}")
    if extra:
        errors.append(f"unexpected files in output/: {', '.join(extra)}")

    issues: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    confidences: Counter[float] = Counter()
    total_refund = 0.0

    for case_id in expected_ids:
        out_path = OUTPUT_DIR / f"{case_id}.json"
        if not out_path.exists():
            continue
        try:
            doc = json.loads(out_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{case_id}: not valid JSON ({exc})")
            continue

        report = verify(doc, dataset, case_id)
        for message in report["errors"]:
            errors.append(f"{case_id}: {message}")

        # Cross-check the order actually claimed by the input file.
        case = read_case(INPUT_DIR / f"{case_id}.json")
        claimed = resolve_order_id(case)
        order_ids = doc.get("affected_entities", {}).get("order_ids", [])
        if order_ids and order_ids[0] != claimed:
            errors.append(
                f"{case_id}: order_ids[0]={order_ids[0]!r} != claimed {claimed!r}"
            )
        if not dataset.has_order(claimed):
            errors.append(f"{case_id}: claimed_order_id {claimed!r} absent from CSV")

        # Independent recomputation of the money, straight from the CSVs.
        items = dataset.order_items.get(claimed, [])
        payments = dataset.order_payments.get(claimed, [])
        expected_money = {
            "item_total_brl": money(sum(r["price"] for r in items)),
            "freight_total_brl": money(sum(r["freight_value"] for r in items)),
            "payment_total_brl": money(sum(r["payment_value"] for r in payments)),
        }
        financial = doc.get("financial_resolution", {})
        for field, expected_value in expected_money.items():
            if financial.get(field) != expected_value:
                errors.append(
                    f"{case_id}: {field}={financial.get(field)} but CSV says {expected_value}"
                )

        assessment = doc.get("assessment", {})
        issues[assessment.get("primary_issue", "?")] += 1
        statuses[assessment.get("case_status", "?")] += 1
        confidences[assessment.get("confidence", -1)] += 1
        total_refund += financial.get("recommended_refund_brl", 0.0)

    print(f"audited {len(expected_ids)} case(s) in {OUTPUT_DIR}")
    print("\nprimary_issue")
    for key, count in issues.most_common():
        print(f"  {key:<28} {count:>3}")
    print("\ncase_status")
    for key, count in statuses.most_common():
        print(f"  {key:<28} {count:>3}")
    print("\nconfidence")
    for key, count in sorted(confidences.items(), reverse=True):
        print(f"  {key:<28} {count:>3}")
    print(f"\ntotal recommended refund: {total_refund:.2f} BRL")

    if errors:
        print(f"\nAUDIT FAILED — {len(errors)} error(s):")
        for line in errors:
            print(f"  - {line}")
        return 1

    print("\nAUDIT PASSED — output/ is submission-ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
