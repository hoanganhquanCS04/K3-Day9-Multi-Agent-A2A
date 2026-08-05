"""The deterministic core shared by the dry run and the LangGraph pipeline.

Keeping fact collection + policy + assembly here means the multi-agent graph
and the no-LLM baseline can never drift apart: the graph adds LLM reasoning,
trace and cross-checking on top, but the numbers come from the same code.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.data.loader import Dataset
from src.policy.report import build_case_output
from src.policy.rules import Verdict, apply_policy
from src.tools.delivery_tools import collect_delivery_facts
from src.tools.order_tools import collect_order_facts
from src.tools.payment_tools import collect_payment_facts


def read_case(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def resolve_order_id(case: dict[str, Any]) -> str:
    return str(case.get("customer_request", {}).get("claimed_order_id", "")).strip()


def collect_facts(dataset: Dataset, order_id: str) -> dict[str, dict[str, Any]]:
    """Fan-out: three independent domain tool runs over disjoint CSV grants."""
    return {
        "order": collect_order_facts(dataset, order_id),
        "payment": collect_payment_facts(dataset, order_id),
        "delivery": collect_delivery_facts(dataset, order_id),
    }


def decide(facts: dict[str, dict[str, Any]]) -> Verdict:
    return apply_policy(facts["order"], facts["payment"], facts["delivery"])


def resolve_case(
    dataset: Dataset,
    case: dict[str, Any],
    discrepancies: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], Verdict]:
    case_id = case["case_id"]
    order_id = resolve_order_id(case)
    facts = collect_facts(dataset, order_id)
    verdict = decide(facts)
    doc = build_case_output(
        case_id=case_id,
        order_id=order_id,
        order_facts=facts["order"],
        payment_facts=facts["payment"],
        verdict=verdict,
        discrepancies=discrepancies,
    )
    return doc, facts, verdict


def write_output(doc: dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{doc['case_id']}.json"
    with path.open("w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path
