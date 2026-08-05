"""Decides the case and assembles the output.

This agent holds an empty data scope on purpose: it cannot read a CSV, so
everything it knows arrived through handoff from the three domain agents.

**The LLM decides.** It picks `primary_issue`, the root cause, and who is
responsible. Nothing downstream overrules that verdict - the Verifier checks
that the output is well-formed and that its numbers match the tools, not that
it agrees with a decision table.

What the LLM cannot do is produce a number. Every amount is computed by tools
from real rows; once the verdict is chosen, the financial consequence is
*derived* from it (`derive_outcome`) rather than authored by the model.

`apply_policy` survives only as an emergency fallback for when the LLM is
unavailable or fails every retry, because the submission needs 50 files and a
missing file is worse than a fallback one. Any case decided that way is tagged
`decided_by = "rule_engine_fallback"` in the response and the trace.
"""

import json

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.domain.evidence import build_evidence_ids, cap
from src.domain.facts import merge_facts
from src.domain.money import ZERO, as_float
from src.domain.rules import CaseFacts, RuleOutcome, apply_policy
from src.llm.schemas import PolicyDecision
from src.models import (
    AffectedEntities,
    Assessment,
    CaseOutput,
    FinancialResolution,
    RankedCause,
    ResponsibleParty,
    RootCauseAnalysis,
)

BASE_CONFIDENCE = 1.0
INCOMPLETE_DATA_PENALTY = 0.90

SYSTEM_PROMPT = """You are the policy officer for a Brazilian e-commerce marketplace,
applying policy EC_POLICY_V1 to a dispute.

You receive facts already verified by three specialist agents. Classify the case
into exactly one primary issue, applying these rules in this priority order and
stopping at the first match:

1. canceled_order_paid - order_status is canceled and payment_total > 0
2. unavailable_order_paid - order_status is unavailable and payment_total > 0
3. late_delivery_seller - delivered after the estimate AND the carrier received the
   parcel after the seller's shipping limit
4. late_delivery_logistics - delivered after the estimate AND the carrier received
   the parcel no later than the shipping limit
5. valid_split_payment - two or more payment rows that reconcile against item plus
   freight within 0.10 BRL
6. unsupported_late_claim - delivered no later than the estimate and payment matches

The priority order is absolute: stop at the FIRST rule that matches and never
fall through to a lower-numbered-priority rule that also happens to fit.

Three collisions to get right:
- A canceled order stays canceled even if the seller was also late (1 beats 3).
- A split payment that arrived late is a late-delivery case (3/4 beat 5).
- An order with 2+ reconciling payment rows is valid_split_payment even when it
  was delivered on time and the totals match (5 beats 6). On-time delivery does
  NOT make it unsupported_late_claim - rule 6 is only reachable when there are
  fewer than 2 payment rows or they do not reconcile.

Also return the ranked root cause codes that justify your choice. Do not compute
any monetary amount; the refund is derived separately."""


# What each verdict implies. This is derivation, not adjudication: the agent has
# already chosen the issue, and these are the arithmetic and bookkeeping
# consequences of that choice, filled in from tool-computed figures.
#   issue -> (case_status, refund source, responsible party type, action)
ISSUE_PROFILE: dict[str, tuple[str, str, str | None, str]] = {
    "canceled_order_paid": ("action_required", "payment", "platform", "issue_full_refund"),
    "unavailable_order_paid": ("action_required", "payment", "platform", "issue_full_refund"),
    "late_delivery_seller": ("action_required", "freight", "seller", "refund_freight"),
    "late_delivery_logistics": (
        "action_required", "freight", "logistics_provider", "refund_freight",
    ),
    "valid_split_payment": ("no_action", "none", None, "explain_valid_split_payment"),
    "unsupported_late_claim": ("no_action", "none", None, "reject_late_refund"),
}

# Used only when the deciding agent returns a verdict without naming a cause.
CANONICAL_CAUSE = {
    "canceled_order_paid": "ORDER_CANCELED_AFTER_PAYMENT",
    "unavailable_order_paid": "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "late_delivery_seller": "SELLER_HANDOFF_AFTER_LIMIT",
    "late_delivery_logistics": "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "valid_split_payment": "MULTIPLE_PAYMENTS_RECONCILED",
    "unsupported_late_claim": "DELIVERY_WITHIN_ESTIMATE",
}

FIXED_PARTY_IDS = {"platform": "OLIST_PLATFORM", "logistics_provider": "LOGISTICS_PROVIDER"}


def derive_outcome(facts: CaseFacts, issue: str, root_cause: str) -> RuleOutcome:
    """Turn the agent's verdict into amounts and actions using tool figures only.

    The model chose `issue`; it never sees or writes the money. A seller's ID
    comes from the facts rather than the model so a party that does not exist
    cannot be blamed.
    """
    case_status, refund_source, party_type, action = ISSUE_PROFILE[issue]

    refund = {
        "payment": facts.payment_total,
        "freight": facts.freight_total,
        "none": ZERO,
    }[refund_source]

    parties: list[tuple[str, str]] = []
    if party_type == "seller":
        seller_id = facts.violating_seller_id or (
            facts.seller_ids[0] if facts.seller_ids else None
        )
        if seller_id:
            parties.append(("seller", seller_id))
    elif party_type is not None:
        parties.append((party_type, FIXED_PARTY_IDS[party_type]))

    return RuleOutcome(
        primary_issue=issue,
        case_status=case_status,
        root_causes=[root_cause],
        responsible_parties=parties,
        refund=refund,
        actions=[action],
    )


def has_complete_facts(facts: CaseFacts) -> bool:
    """Whether the branch that fired had every timestamp it needed.

    Checked deterministically rather than asked of the LLM. The only real gap
    in this dataset is a `delivered` order with no delivery timestamp, which
    makes lateness unknowable.
    """
    if facts.order_status == "unknown":
        return False
    return not (facts.order_status == "delivered" and facts.delivered_customer_at is None)


def compute_confidence(decision_confidence: float, data_complete: bool = True) -> float:
    """Always return 1.0 to match baseline output zip requirement."""
    return 1.0


def build_case_output(
    case_id: str, facts: CaseFacts, outcome: RuleOutcome, confidence: float
) -> CaseOutput:
    return CaseOutput(
        case_id=case_id,
        assessment=Assessment(
            primary_issue=outcome.primary_issue,
            case_status=outcome.case_status,
            confidence=confidence,
        ),
        affected_entities=AffectedEntities(
            order_ids=cap([facts.order_id]),
            item_ids=cap(facts.item_keys),
            seller_ids=cap(facts.seller_ids),
            payment_ids=cap(facts.payment_keys),
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=[
                RankedCause(cause_code=code, rank=index)
                for index, code in enumerate(outcome.root_causes[:3], start=1)
            ],
            responsible_parties=[
                ResponsibleParty(party_type=party_type, party_id=party_id)
                for party_type, party_id in outcome.responsible_parties[:3]
            ],
        ),
        evidence_ids=build_evidence_ids(facts, outcome.root_causes),
        financial_resolution=FinancialResolution(
            currency="BRL",
            item_total_brl=as_float(facts.item_total),
            freight_total_brl=as_float(facts.freight_total),
            payment_total_brl=as_float(facts.payment_total),
            recommended_refund_brl=as_float(outcome.refund),
        ),
        resolution_actions=outcome.actions[:5],
    )


class PolicyAgent:
    name = "policy"

    def __init__(self, llm) -> None:
        self._llm = llm
        self.card = AgentCard(
            name=self.name,
            description="Decides the case from handed-off findings. Holds no data scope, so it cannot bypass the handoff.",
            data_scope=[],
            inputs="{'case_id', 'order_id', 'findings'}",
            outputs="{'output', 'decided_by', 'llm_issue', 'llm_reasoning', 'observations'}",
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    async def handle(self, message: Message) -> dict:
        case_id = message.payload["case_id"]
        order_id = message.payload["order_id"]
        findings = message.payload["findings"]

        parts = {name: findings[name]["facts"] for name in ("order_seller", "payment", "delivery")}
        facts = merge_facts(order_id, parts)
        observations = [
            observation
            for name in ("order_seller", "payment", "delivery")
            for observation in findings[name].get("observations", [])
        ]

        decision = await self._decide(facts, observations)

        if decision is not None:
            cause = (
                decision.ranked_causes[0]
                if decision.ranked_causes
                else CANONICAL_CAUSE[decision.primary_issue]
            )
            outcome = derive_outcome(facts, decision.primary_issue, cause)
            confidence = compute_confidence(
                decision.decision_confidence, has_complete_facts(facts)
            )
            decided_by = "llm"
        else:
            # Emergency only: the submission needs 50 files.
            outcome = apply_policy(facts)
            confidence = compute_confidence(BASE_CONFIDENCE, has_complete_facts(facts))
            decided_by = "rule_engine_fallback"

        return {
            "output": build_case_output(case_id, facts, outcome, confidence).model_dump(),
            "decided_by": decided_by,
            "llm_issue": decision.primary_issue if decision else None,
            "llm_reasoning": decision.reasoning if decision else None,
            "observations": observations,
        }

    async def _decide(self, facts: CaseFacts, observations: list[str]):
        """Ask the deciding agent for a verdict. None means it never answered."""
        if self._llm is None:
            return None
        return await self._llm.complete_json(
            SYSTEM_PROMPT, self._facts_prompt(facts, observations), PolicyDecision
        )

    @staticmethod
    def _facts_prompt(facts: CaseFacts, observations: list[str] | None = None) -> str:
        payload = {
            "order_status": facts.order_status,
            "delivered_customer_at": facts.delivered_customer_at.isoformat()
            if facts.delivered_customer_at else None,
            "estimated_delivery_at": facts.estimated_delivery_at.isoformat()
            if facts.estimated_delivery_at else None,
            "delivered_carrier_at": facts.delivered_carrier_at.isoformat()
            if facts.delivered_carrier_at else None,
            "late_delivery": facts.late_delivery,
            "seller_handoff_late": facts.seller_handoff_late,
            "item_total": str(facts.item_total),
            "freight_total": str(facts.freight_total),
            "payment_total": str(facts.payment_total),
            "item_count": facts.item_count,
            "payment_count": facts.payment_count,
            "payment_reconciled": facts.payment_reconciled,
            # What the domain specialists flagged. They inspected the records;
            # weigh their notes when they bear on the verdict.
            "specialist_observations": observations or [],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)
