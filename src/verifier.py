"""Verifier Agent — the hard gate before anything is written to `output/`.

Checks schema shape, the README §6 caps, `confidence` range, 2-decimal money,
refund/status consistency, and — most importantly — that every emitted ID can
actually be found in the CSVs. A fabricated `evidence_id` is scored as a false
positive, so it must never survive this function.
"""

from __future__ import annotations

import re
from typing import Any

from src.config import (
    MAX_ACTIONS,
    MAX_CAUSES,
    MAX_ENTITY_IDS,
    MAX_EVIDENCE,
    MAX_PARTIES,
)
from src.data.loader import Dataset
from src.util import money

AGENT = "verifier_agent"

PRIMARY_ISSUES = {
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
}
ROOT_CAUSES = {
    "SELLER_HANDOFF_AFTER_LIMIT",
    "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "ORDER_CANCELED_AFTER_PAYMENT",
    "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "MULTIPLE_PAYMENTS_RECONCILED",
    "DELIVERY_WITHIN_ESTIMATE",
}
ACTIONS = {
    "issue_full_refund",
    "refund_freight",
    "explain_valid_split_payment",
    "reject_late_refund",
}
PARTY_TYPES = {"platform", "seller", "logistics_provider"}

CASE_ID_RE = re.compile(r"^EC_\d{3}$")
MONEY_FIELDS = (
    "item_total_brl",
    "freight_total_brl",
    "payment_total_brl",
    "recommended_refund_brl",
)


def _is_rounded(value: Any) -> bool:
    return isinstance(value, (int, float)) and money(value) == round(float(value), 2)


def verify(
    doc: dict[str, Any], dataset: Dataset, expected_case_id: str
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    def need(condition: bool, message: str) -> bool:
        if not condition:
            errors.append(message)
        return condition

    # ---- case_id -----------------------------------------------------------
    case_id = doc.get("case_id")
    need(case_id == expected_case_id, f"case_id {case_id!r} != {expected_case_id!r}")
    need(bool(CASE_ID_RE.match(str(case_id))), f"case_id {case_id!r} malformed")

    # ---- assessment --------------------------------------------------------
    assessment = doc.get("assessment") or {}
    issue = assessment.get("primary_issue")
    need(issue in PRIMARY_ISSUES, f"primary_issue {issue!r} not in EC_POLICY_V1")
    status = assessment.get("case_status")
    need(
        status in {"action_required", "no_action"},
        f"case_status {status!r} invalid",
    )
    confidence = assessment.get("confidence")
    need(
        isinstance(confidence, (int, float)) and 0.0 <= float(confidence) <= 1.0,
        f"confidence {confidence!r} outside [0, 1]",
    )

    # ---- financial ---------------------------------------------------------
    financial = doc.get("financial_resolution") or {}
    need(financial.get("currency") == "BRL", "currency must be BRL")
    for field in MONEY_FIELDS:
        value = financial.get(field)
        if not need(isinstance(value, (int, float)), f"{field} missing or non-numeric"):
            continue
        need(_is_rounded(value), f"{field}={value!r} not rounded to 2 decimals")
        need(float(value) >= 0.0, f"{field}={value!r} is negative")

    refund = financial.get("recommended_refund_brl")
    if isinstance(refund, (int, float)):
        expected_status = "action_required" if money(refund) > 0 else "no_action"
        need(
            status == expected_status,
            f"case_status {status!r} inconsistent with refund {refund}",
        )

    # ---- root cause & parties ---------------------------------------------
    rca = doc.get("root_cause_analysis") or {}
    causes = rca.get("ranked_causes") or []
    need(len(causes) <= MAX_CAUSES, f"{len(causes)} ranked_causes exceeds {MAX_CAUSES}")
    need(len(causes) >= 1, "ranked_causes is empty")
    for entry in causes:
        need(
            entry.get("cause_code") in ROOT_CAUSES,
            f"cause_code {entry.get('cause_code')!r} unknown",
        )
        need(isinstance(entry.get("rank"), int), "rank must be an int")

    parties = rca.get("responsible_parties") or []
    need(
        len(parties) <= MAX_PARTIES,
        f"{len(parties)} responsible_parties exceeds {MAX_PARTIES}",
    )
    for party in parties:
        ptype, pid = party.get("party_type"), party.get("party_id")
        need(ptype in PARTY_TYPES, f"party_type {ptype!r} unknown")
        if ptype == "seller":
            need(dataset.has_seller(str(pid)), f"seller party {pid!r} not in sellers")
        elif ptype == "platform":
            need(pid == "OLIST_PLATFORM", f"platform party_id {pid!r} unexpected")
        elif ptype == "logistics_provider":
            need(pid == "LOGISTICS_PROVIDER", f"logistics party_id {pid!r} unexpected")

    # ---- actions -----------------------------------------------------------
    actions = doc.get("resolution_actions") or []
    need(1 <= len(actions) <= MAX_ACTIONS, f"resolution_actions count {len(actions)}")
    for action in actions:
        need(action in ACTIONS, f"resolution_action {action!r} unknown")

    # ---- affected entities: caps + real existence --------------------------
    entities = doc.get("affected_entities") or {}
    for key in ("order_ids", "item_ids", "seller_ids", "payment_ids"):
        values = entities.get(key)
        if not need(isinstance(values, list), f"affected_entities.{key} missing"):
            continue
        need(
            len(values) <= MAX_ENTITY_IDS,
            f"affected_entities.{key} has {len(values)} > {MAX_ENTITY_IDS}",
        )
        need(len(set(values)) == len(values), f"affected_entities.{key} has duplicates")

    for oid in entities.get("order_ids", []):
        need(dataset.has_order(str(oid)), f"order_id {oid!r} not in orders")
    for sid in entities.get("seller_ids", []):
        need(dataset.has_seller(str(sid)), f"seller_id {sid!r} not in sellers")
    for composite in entities.get("item_ids", []):
        oid, _, suffix = str(composite).rpartition(":")
        need(
            suffix.isdigit() and dataset.has_item(oid, int(suffix)),
            f"item_id {composite!r} does not exist",
        )
    for composite in entities.get("payment_ids", []):
        oid, _, suffix = str(composite).rpartition(":")
        need(
            suffix.isdigit() and dataset.has_payment(oid, int(suffix)),
            f"payment_id {composite!r} does not exist",
        )

    # ---- evidence: format + existence -------------------------------------
    evidence = doc.get("evidence_ids")
    if need(isinstance(evidence, list), "evidence_ids missing"):
        need(
            len(evidence) <= MAX_EVIDENCE,
            f"{len(evidence)} evidence_ids exceeds {MAX_EVIDENCE}",
        )
        need(len(set(evidence)) == len(evidence), "evidence_ids has duplicates")
        for eid in evidence:
            error = _evidence_error(str(eid), dataset)
            if error:
                errors.append(error)

    if not errors and issue == "late_delivery_seller" and not parties:
        warnings.append("late_delivery_seller without a responsible seller")

    return {"ok": not errors, "errors": errors, "warnings": warnings}


def _evidence_error(eid: str, dataset: Dataset) -> str | None:
    parts = eid.split(":")
    kind = parts[0]

    if kind == "order" and len(parts) == 2:
        return None if dataset.has_order(parts[1]) else f"evidence {eid!r}: order missing"
    if kind == "item" and len(parts) == 3 and parts[2].isdigit():
        return (
            None
            if dataset.has_item(parts[1], int(parts[2]))
            else f"evidence {eid!r}: item missing"
        )
    if kind == "payment" and len(parts) == 3 and parts[2].isdigit():
        return (
            None
            if dataset.has_payment(parts[1], int(parts[2]))
            else f"evidence {eid!r}: payment missing"
        )
    if kind == "seller" and len(parts) == 2:
        return (
            None if dataset.has_seller(parts[1]) else f"evidence {eid!r}: seller missing"
        )
    if kind == "policy" and len(parts) == 2:
        return None if parts[1] in ROOT_CAUSES else f"evidence {eid!r}: unknown cause"
    return f"evidence {eid!r}: malformed ID"
