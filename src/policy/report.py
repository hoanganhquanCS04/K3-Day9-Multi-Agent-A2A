"""Assemble the final output document from facts + verdict."""

from __future__ import annotations

from typing import Any

from src.config import MAX_ACTIONS, MAX_CAUSES, MAX_PARTIES
from src.policy.entities import build_affected_entities
from src.policy.evidence import build_evidence_ids
from src.policy.finance import build_financial_resolution, case_status_for
from src.policy.rules import Verdict

CONFIDENCE_CLEAN = 0.95
CONFIDENCE_DISPUTED = 0.85
CONFIDENCE_DEGRADED = 0.70


def compute_confidence(verdict: Verdict, discrepancies: list[dict[str, Any]]) -> float:
    """Deterministic — the LLM never gets to invent this number."""
    if verdict.degraded:
        return CONFIDENCE_DEGRADED
    if discrepancies:
        return CONFIDENCE_DISPUTED
    return CONFIDENCE_CLEAN


def build_case_output(
    case_id: str,
    order_id: str,
    order_facts: dict[str, Any],
    payment_facts: dict[str, Any],
    verdict: Verdict,
    discrepancies: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    discrepancies = discrepancies or []
    financial = build_financial_resolution(order_facts, payment_facts, verdict)

    return {
        "case_id": case_id,
        "assessment": {
            "primary_issue": verdict.primary_issue,
            "case_status": case_status_for(financial["recommended_refund_brl"]),
            "confidence": compute_confidence(verdict, discrepancies),
        },
        "affected_entities": build_affected_entities(
            order_id, order_facts, payment_facts, verdict
        ),
        "root_cause_analysis": {
            "ranked_causes": [{"cause_code": verdict.root_cause, "rank": 1}][
                :MAX_CAUSES
            ],
            "responsible_parties": verdict.responsible_parties[:MAX_PARTIES],
        },
        "evidence_ids": build_evidence_ids(
            order_id, order_facts, payment_facts, verdict
        ),
        "financial_resolution": financial,
        "resolution_actions": [verdict.action][:MAX_ACTIONS],
    }
