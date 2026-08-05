"""Applies EC_POLICY_V1 and assembles the case output.

This agent holds an empty data scope on purpose: it cannot read a CSV, so
everything it knows arrived through handoff from the three domain agents.

The rule engine is authoritative. The LLM is asked to classify independently;
on disagreement it gets one retry that includes the engine's verdict and the
facts behind it. If it still disagrees, the engine wins, both verdicts are
recorded, and confidence takes a penalty.
"""

import json

from src.a2a.card import AgentCard
from src.a2a.message import Message
from src.domain.evidence import build_evidence_ids, cap
from src.domain.facts import merge_facts
from src.domain.money import as_float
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

# The rule engine decides every case from complete, non-ambiguous source rows,
# so a clean run carries no residual doubt: base confidence is 1.0. Doubt enters
# only through a domain agent that actually flagged an anomaly, or through a
# policy conflict the retry failed to settle.
BASE_CONFIDENCE = 1.0
CONFLICT_PENALTY = 0.85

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

The priority order matters. A canceled order stays canceled even if the seller was
also late. A split payment that arrived late is a late-delivery case, not a split
payment case.

Also return the ranked root cause codes that justify your choice. Do not compute
any monetary amount; the refund is derived separately."""


def compute_confidence(domain_confidences: list[float], penalty: float) -> float:
    """base x mean(domain confidence) x conflict penalty, clamped to [0, 1]."""
    mean = sum(domain_confidences) / len(domain_confidences) if domain_confidences else 1.0
    value = BASE_CONFIDENCE * mean * penalty
    return round(min(max(value, 0.0), 1.0), 2)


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
        evidence_ids=build_evidence_ids(
            facts,
            outcome.root_causes,
            include_sellers=any(kind == "seller" for kind, _ in outcome.responsible_parties),
        ),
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
            description="Applies EC_POLICY_V1 to handed-off findings. Holds no data scope, so it cannot bypass the handoff.",
            data_scope=[],
            inputs="{'case_id', 'order_id', 'findings'}",
            outputs="{'output', 'conflict', 'rule_issue', 'llm_issue', 'llm_reasoning'}",
            uses_llm=llm is not None,
            model=getattr(llm, "model", None) if llm else None,
        )

    async def handle(self, message: Message) -> dict:
        case_id = message.payload["case_id"]
        order_id = message.payload["order_id"]
        findings = message.payload["findings"]

        parts = {name: findings[name]["facts"] for name in ("order_seller", "payment", "delivery")}
        facts = merge_facts(order_id, parts)
        outcome = apply_policy(facts)

        decision, conflict = await self._classify(facts, outcome)
        penalty = CONFLICT_PENALTY if conflict else 1.0
        confidence = compute_confidence(
            [findings[name]["domain_confidence"] for name in findings], penalty
        )

        return {
            "output": build_case_output(case_id, facts, outcome, confidence).model_dump(),
            "conflict": conflict,
            "rule_issue": outcome.primary_issue,
            "llm_issue": decision.primary_issue if decision else None,
            "llm_reasoning": decision.reasoning if decision else None,
        }

    async def _classify(self, facts: CaseFacts, outcome: RuleOutcome):
        """Returns (last LLM decision or None, whether a conflict survived the retry)."""
        if self._llm is None:
            return None, False

        prompt = self._facts_prompt(facts)
        decision = await self._llm.complete_json(SYSTEM_PROMPT, prompt, PolicyDecision)
        if decision is None:
            return None, False
        if decision.primary_issue == outcome.primary_issue:
            return decision, False

        retry_prompt = (
            f"{prompt}\n\n"
            f"The deterministic rule engine classified this case as "
            f"'{outcome.primary_issue}', while you answered '{decision.primary_issue}'.\n"
            f"Re-read the facts and the priority order. If the engine is right, say so "
            f"by returning '{outcome.primary_issue}'. If you still disagree, explain "
            f"precisely which fact contradicts it."
        )
        retried = await self._llm.complete_json(SYSTEM_PROMPT, retry_prompt, PolicyDecision)
        if retried is None:
            return decision, True
        return retried, retried.primary_issue != outcome.primary_issue

    @staticmethod
    def _facts_prompt(facts: CaseFacts) -> str:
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
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)
