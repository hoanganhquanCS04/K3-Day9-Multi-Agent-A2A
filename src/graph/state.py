"""Shared state for the LangGraph run.

Each fan-out branch writes its own key, so the three domain agents can run in
parallel without needing a reducer.
"""

from __future__ import annotations

from typing import Any, TypedDict


class CaseState(TypedDict, total=False):
    # Set by the coordinator
    case_id: str
    order_id: str
    customer_message: str
    facts: dict[str, dict[str, Any]]

    # Written by the three domain agents (one key each — no write conflicts)
    order_finding: dict[str, Any]
    payment_finding: dict[str, Any]
    delivery_finding: dict[str, Any]

    # Written by the policy agent
    verdict: dict[str, Any]
    discrepancies: list[dict[str, Any]]
    document: dict[str, Any]

    # Written by the verifier
    validation: dict[str, Any]
    repair_attempts: int
