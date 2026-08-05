import pytest

from src.a2a.message import new_message
from src.agents.policy import (
    BASE_CONFIDENCE,
    PolicyAgent,
    build_case_output,
    compute_confidence,
    has_complete_facts,
)
from src.domain.facts import delivery_facts, order_seller_facts, payment_facts
from src.domain.money import ZERO, to_money
from src.domain.rules import apply_policy
from src.domain.scope import AGENT_SCOPES, DataScope
from src.llm.schemas import PolicyDecision
from src.models import CaseOutput

from tests.test_rules import facts as make_facts


class ScriptedLLM:
    model = "stub-model"

    def __init__(self, decisions):
        self._decisions = list(decisions)
        self.calls = []

    async def complete_json(self, system, user, schema):
        self.calls.append(user)
        if not self._decisions:
            return None
        return self._decisions.pop(0)


def decision(issue, causes=("DELIVERY_WITHIN_ESTIMATE",)):
    return PolicyDecision(primary_issue=issue, ranked_causes=list(causes), reasoning="because")


def findings_for(dataset, order_id):
    scope = DataScope(dataset, AGENT_SCOPES["verifier"])
    return {
        "order_seller": {"agent": "order_seller", "facts": order_seller_facts(scope, order_id),
                         "observations": [], "domain_confidence": 1.0, "evidence_ids": []},
        "payment": {"agent": "payment", "facts": payment_facts(scope, order_id),
                    "observations": [], "domain_confidence": 1.0, "evidence_ids": []},
        "delivery": {"agent": "delivery", "facts": delivery_facts(scope, order_id),
                     "observations": [], "domain_confidence": 1.0, "evidence_ids": []},
    }


async def run(agent, dataset, case_by_id, case_id):
    order_id = case_by_id[case_id]["customer_request"]["claimed_order_id"]
    return await agent.handle(
        new_message(case_id, "coordinator", "policy", "request",
                    {"case_id": case_id, "order_id": order_id,
                     "findings": findings_for(dataset, order_id)})
    )


def test_policy_agent_has_no_data_scope():
    assert PolicyAgent(None).card.data_scope == []


def test_confidence_is_full_when_the_rule_matched_on_complete_data():
    assert compute_confidence() == 1.0
    assert compute_confidence() == BASE_CONFIDENCE


def test_confidence_drops_when_a_needed_timestamp_is_missing():
    assert compute_confidence(data_complete=False) == 0.9


def test_confidence_stays_within_the_unit_interval():
    assert 0.0 <= compute_confidence(data_complete=False) <= 1.0
    assert 0.0 <= compute_confidence() <= 1.0


def test_has_complete_facts_flags_a_delivered_order_with_no_delivery_timestamp():
    assert has_complete_facts(make_facts()) is True
    assert has_complete_facts(make_facts(delivered_customer_at=None)) is False
    assert has_complete_facts(make_facts(order_status="unknown")) is False


def test_a_canceled_order_without_a_delivery_timestamp_is_still_complete():
    """Cancelation never produces a delivery date; that absence is not a gap."""
    assert has_complete_facts(
        make_facts(order_status="canceled", delivered_customer_at=None)
    ) is True


def test_build_case_output_shapes_a_late_seller_case():
    facts = make_facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1")
    output = build_case_output("EC_001", facts, apply_policy(facts), 0.95)
    assert isinstance(output, CaseOutput)
    assert output.assessment.primary_issue == "late_delivery_seller"
    assert output.assessment.case_status == "action_required"
    assert output.affected_entities.order_ids == ["o1"]
    assert output.affected_entities.item_ids == ["o1:1"]
    assert output.affected_entities.payment_ids == ["o1:1"]
    assert output.financial_resolution.recommended_refund_brl == 10.0
    assert output.financial_resolution.payment_total_brl == 110.0
    assert output.resolution_actions == ["refund_freight"]


def test_build_case_output_cites_one_ranked_cause():
    facts = make_facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1")
    output = build_case_output("EC_001", facts, apply_policy(facts), 1.0)
    assert [c.rank for c in output.root_cause_analysis.ranked_causes] == [1]
    assert output.root_cause_analysis.ranked_causes[0].cause_code == "SELLER_HANDOFF_AFTER_LIMIT"


def test_build_case_output_for_an_order_without_items():
    facts = make_facts(order_status="unavailable", item_count=0, item_total=ZERO,
                       freight_total=ZERO, payment_total=to_money("74.70"),
                       seller_ids=[], item_keys=[], payment_reconciled=False)
    output = build_case_output("EC_027", facts, apply_policy(facts), 0.95)
    assert output.affected_entities.item_ids == []
    assert output.affected_entities.seller_ids == []
    assert output.financial_resolution.item_total_brl == 0.0
    assert output.financial_resolution.freight_total_brl == 0.0
    assert output.financial_resolution.recommended_refund_brl == 74.70


def test_build_case_output_caps_entity_sets():
    facts = make_facts(item_keys=[f"o1:{i}" for i in range(1, 9)],
                       payment_keys=[f"o1:{i}" for i in range(1, 9)],
                       seller_ids=[f"s{i}" for i in range(1, 9)])
    output = build_case_output("EC_X", facts, apply_policy(facts), 0.9)
    assert len(output.affected_entities.item_ids) == 5
    assert len(output.affected_entities.payment_ids) == 5
    assert len(output.affected_entities.seller_ids) == 5
    assert len(output.evidence_ids) <= 10


async def test_agreement_keeps_full_confidence(dataset, case_by_id):
    llm = ScriptedLLM([decision("late_delivery_seller", ["SELLER_HANDOFF_AFTER_LIMIT"])])
    result = await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert result["conflict"] is False
    assert result["output"]["assessment"]["confidence"] == 1.0
    assert len(llm.calls) == 1


async def test_disagreement_triggers_exactly_one_retry(dataset, case_by_id):
    llm = ScriptedLLM([decision("unsupported_late_claim"), decision("unsupported_late_claim")])
    result = await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert len(llm.calls) == 2
    assert result["conflict"] is True
    assert result["rule_issue"] == "late_delivery_seller"
    assert result["llm_issue"] == "unsupported_late_claim"
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"
    # The dissent is recorded but does not discount a verdict the engine proved.
    assert result["output"]["assessment"]["confidence"] == 1.0
    assert result["llm_reasoning"]


async def test_retry_that_agrees_clears_the_conflict(dataset, case_by_id):
    llm = ScriptedLLM([decision("unsupported_late_claim"),
                       decision("late_delivery_seller", ["SELLER_HANDOFF_AFTER_LIMIT"])])
    result = await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert len(llm.calls) == 2
    assert result["conflict"] is False
    assert result["output"]["assessment"]["confidence"] == 1.0


async def test_retry_prompt_carries_the_engine_verdict(dataset, case_by_id):
    llm = ScriptedLLM([decision("unsupported_late_claim"), decision("unsupported_late_claim")])
    await run(PolicyAgent(llm), dataset, case_by_id, "EC_001")
    assert "late_delivery_seller" in llm.calls[1]


async def test_dead_llm_still_produces_the_rule_engine_answer(dataset, case_by_id):
    result = await run(PolicyAgent(ScriptedLLM([])), dataset, case_by_id, "EC_001")
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"
    assert result["conflict"] is False
    assert result["output"]["assessment"]["confidence"] == 1.0


async def test_absent_llm_still_produces_the_rule_engine_answer(dataset, case_by_id):
    result = await run(PolicyAgent(None), dataset, case_by_id, "EC_027")
    assert result["output"]["assessment"]["primary_issue"] == "unavailable_order_paid"
    assert result["llm_issue"] is None


async def test_output_always_validates_against_the_schema(dataset, case_by_id):
    agent = PolicyAgent(None)
    for case_id in ("EC_001", "EC_004", "EC_008", "EC_027", "EC_035"):
        result = await run(agent, dataset, case_by_id, case_id)
        CaseOutput.model_validate(result["output"])
