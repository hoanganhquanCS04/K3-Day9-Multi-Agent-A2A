"""Graph nodes: coordinator, three domain agents, policy, verifier, repair."""

from __future__ import annotations

import json
from typing import Any, Callable

from src.config import LLM_ENABLED, POLICY_VERSION
from src.data.loader import Dataset
from src.graph.prompts import SYSTEM_PROMPTS, build_user_prompt
from src.graph.state import CaseState
from src.llm.sync_client import complete_json
from src.policy.report import build_case_output
from src.policy.rules import Verdict, apply_policy
from src.pipeline import collect_facts, resolve_order_id
from src.trace import TraceWriter
from src.util import to_jsonable
from src.verifier import verify

VALID_ISSUES = {
    "canceled_order_paid",
    "unavailable_order_paid",
    "late_delivery_seller",
    "late_delivery_logistics",
    "valid_split_payment",
    "unsupported_late_claim",
}

# Which agent is the domain owner of each ladder rule. Only the owner's dissent
# is allowed to move `confidence`; everyone else's is logged but not binding,
# so an 8B model musing outside its domain cannot degrade a clean verdict.
RULE_OWNER = {
    1: "order_seller_agent",
    2: "order_seller_agent",
    3: "delivery_agent",
    4: "delivery_agent",
    5: "payment_agent",
    6: "delivery_agent",
    0: None,
}

FACT_KEY = {
    "order_seller_agent": "order",
    "payment_agent": "payment",
    "delivery_agent": "delivery",
}
FINDING_KEY = {
    "order_seller_agent": "order_finding",
    "payment_agent": "payment_finding",
    "delivery_agent": "delivery_finding",
}


def _fallback_finding(agent: str, facts: dict[str, Any]) -> dict[str, Any]:
    """What an agent reports when the LLM is unavailable or failed.

    Derived straight from its own facts, so the graph still produces a real
    handoff payload instead of an empty one.
    """
    if agent == "order_seller_agent":
        status = facts.get("order_status")
        anomaly = status in {"canceled", "unavailable"}
        suggestion = (
            "canceled_order_paid"
            if status == "canceled"
            else "unavailable_order_paid"
            if status == "unavailable"
            else "insufficient_evidence"
        )
        return {
            "summary": f"order_status={status}, {facts.get('item_count', 0)} item row(s)",
            "order_status": status,
            "status_anomaly": anomaly,
            "seller_ids": facts.get("seller_ids", []),
            "item_count": facts.get("item_count", 0),
            "suggested_primary_issue": suggestion,
            "reason": "deterministic fallback (no LLM response)",
        }
    if agent == "payment_agent":
        split = bool(facts.get("is_split_payment"))
        reconciled = bool(facts.get("reconciled"))
        return {
            "summary": (
                f"{facts.get('payment_count', 0)} payment row(s), "
                f"difference {facts.get('difference_brl', 0.0)} BRL"
            ),
            "payment_count": facts.get("payment_count", 0),
            "is_split_payment": split,
            "reconciled": reconciled,
            "difference_brl": facts.get("difference_brl", 0.0),
            "suggested_primary_issue": (
                "valid_split_payment" if split and reconciled else "insufficient_evidence"
            ),
            "reason": "deterministic fallback (no LLM response)",
        }
    late = facts.get("delivered_late")
    late_sellers = facts.get("late_seller_ids", [])
    if late is True:
        suggestion = "late_delivery_seller" if late_sellers else "late_delivery_logistics"
        responsible = "seller" if late_sellers else "logistics_provider"
    elif late is False:
        suggestion, responsible = "unsupported_late_claim", "none"
    else:
        suggestion, responsible = "insufficient_evidence", "none"
    return {
        "summary": f"delivered_late={late}, days_late={facts.get('days_late')}",
        "delivered_late": late,
        "responsible": responsible,
        "late_seller_ids": late_sellers,
        "suggested_primary_issue": suggestion,
        "reason": "deterministic fallback (no LLM response)",
    }


def make_coordinator(dataset: Dataset, trace: TraceWriter) -> Callable[[CaseState], CaseState]:
    def coordinator(state: CaseState) -> CaseState:
        case_id = state["case_id"]
        order_id = state["order_id"]
        facts = collect_facts(dataset, order_id)

        for agent, key in FACT_KEY.items():
            trace.emit(
                case_id=case_id,
                from_agent="coordinator",
                to_agent=agent,
                msg_type="task_assignment",
                payload={
                    "policy_version": POLICY_VERSION,
                    "order_id": order_id,
                    "granted_facts": facts[key],
                },
            )
        return {"facts": facts}

    return coordinator


def make_domain_agent(agent: str, trace: TraceWriter) -> Callable[[CaseState], CaseState]:
    fact_key = FACT_KEY[agent]
    finding_key = FINDING_KEY[agent]

    def node(state: CaseState) -> CaseState:
        case_id = state["case_id"]
        facts = state["facts"][fact_key]
        finding: dict[str, Any]
        tokens = 0
        latency = None

        if LLM_ENABLED:
            result = complete_json(
                SYSTEM_PROMPTS[agent],
                build_user_prompt(
                    case_id,
                    state.get("customer_message", ""),
                    json.dumps(to_jsonable(facts), ensure_ascii=False, indent=2),
                ),
            )
            tokens, latency = result.tokens, result.latency_ms
            if result.error or not result.data:
                finding = _fallback_finding(agent, facts)
                finding["source"] = "fallback"
                finding["llm_error"] = result.error
            else:
                finding = dict(result.data)
                finding["source"] = "llm"
        else:
            finding = _fallback_finding(agent, facts)
            finding["source"] = "fallback"

        suggestion = str(finding.get("suggested_primary_issue", "")).strip()
        finding["suggested_primary_issue"] = suggestion
        finding["suggestion_valid"] = suggestion in VALID_ISSUES

        trace.emit(
            case_id=case_id,
            from_agent=agent,
            to_agent="policy_agent",
            msg_type=f"{fact_key}_finding",
            payload=finding,
            latency_ms=latency,
            tokens=tokens or None,
        )
        return {finding_key: finding}

    return node


def make_policy_agent(trace: TraceWriter) -> Callable[[CaseState], CaseState]:
    def policy_agent(state: CaseState) -> CaseState:
        case_id = state["case_id"]
        facts = state["facts"]

        # The policy agent never touches raw CSV — it reasons over the three
        # findings and the facts already handed to it.
        verdict: Verdict = apply_policy(facts["order"], facts["payment"], facts["delivery"])
        owner = RULE_OWNER.get(verdict.rule_id)

        discrepancies: list[dict[str, Any]] = []
        binding: list[dict[str, Any]] = []
        for agent, key in FINDING_KEY.items():
            finding = state.get(key) or {}
            suggestion = finding.get("suggested_primary_issue", "")
            # "insufficient_evidence" is an abstention ("not my domain"), not
            # dissent, so it is not a discrepancy.
            if (
                not suggestion
                or suggestion == verdict.primary_issue
                or suggestion == "insufficient_evidence"
            ):
                continue
            entry = {
                "agent": agent,
                "agent_suggestion": suggestion,
                "engine_verdict": verdict.primary_issue,
                "is_domain_owner": agent == owner,
                "valid_enum": bool(finding.get("suggestion_valid")),
                # Dissent only counts where the engine had something to be
                # unsure about. When every input the rule compares is present,
                # the verdict is arithmetic and the agent is simply mistaken.
                "engine_inputs_complete": verdict.inputs_complete,
            }
            discrepancies.append(entry)
            if (
                entry["is_domain_owner"]
                and entry["valid_enum"]
                and not verdict.inputs_complete
            ):
                binding.append(entry)

        document = build_case_output(
            case_id=case_id,
            order_id=state["order_id"],
            order_facts=facts["order"],
            payment_facts=facts["payment"],
            verdict=verdict,
            discrepancies=binding,
        )

        if discrepancies:
            trace.emit(
                case_id=case_id,
                from_agent="policy_agent",
                to_agent="coordinator",
                msg_type="discrepancy",
                payload={"discrepancies": discrepancies, "binding": len(binding)},
            )

        trace.emit(
            case_id=case_id,
            from_agent="policy_agent",
            to_agent="verifier_agent",
            msg_type="verdict",
            payload={
                "rule_id": verdict.rule_id,
                "primary_issue": verdict.primary_issue,
                "root_cause": verdict.root_cause,
                "rationale": verdict.rationale,
                "degraded": verdict.degraded,
                "document": document,
            },
        )
        return {
            "verdict": {
                "rule_id": verdict.rule_id,
                "primary_issue": verdict.primary_issue,
                "root_cause": verdict.root_cause,
                "rationale": verdict.rationale,
                "degraded": verdict.degraded,
            },
            "discrepancies": discrepancies,
            "document": document,
        }

    return policy_agent


def make_verifier(dataset: Dataset, trace: TraceWriter) -> Callable[[CaseState], CaseState]:
    def verifier(state: CaseState) -> CaseState:
        case_id = state["case_id"]
        report = verify(state["document"], dataset, case_id)
        trace.emit(
            case_id=case_id,
            from_agent="verifier_agent",
            to_agent="coordinator",
            msg_type="validation_report",
            payload=report,
        )
        return {"validation": report}

    return verifier


def make_repair(dataset: Dataset, trace: TraceWriter) -> Callable[[CaseState], CaseState]:
    """Safety net: rebuild the document straight from the engine, ignoring the
    LLM findings entirely, then let the verifier judge it one more time."""

    def repair(state: CaseState) -> CaseState:
        case_id = state["case_id"]
        facts = state["facts"]
        verdict = apply_policy(facts["order"], facts["payment"], facts["delivery"])
        document = build_case_output(
            case_id=case_id,
            order_id=state["order_id"],
            order_facts=facts["order"],
            payment_facts=facts["payment"],
            verdict=verdict,
            discrepancies=[],
        )
        trace.emit(
            case_id=case_id,
            from_agent="coordinator",
            to_agent="policy_agent",
            msg_type="repair_request",
            payload={
                "errors": state.get("validation", {}).get("errors", []),
                "strategy": "rebuild from deterministic engine, drop LLM influence",
            },
        )
        return {
            "document": document,
            "repair_attempts": state.get("repair_attempts", 0) + 1,
        }

    return repair


def route_after_verify(state: CaseState) -> str:
    validation = state.get("validation") or {}
    if validation.get("ok"):
        return "done"
    if state.get("repair_attempts", 0) >= 1:
        return "done"  # one repair round only (PLAN §2)
    return "repair"


def build_initial_state(case: dict[str, Any]) -> CaseState:
    return {
        "case_id": case["case_id"],
        "order_id": resolve_order_id(case),
        "customer_message": case.get("customer_request", {}).get("message", ""),
        "repair_attempts": 0,
    }
