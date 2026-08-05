import copy

import pytest

from src.a2a.message import new_message
from src.agents.policy import PolicyAgent
from src.agents.verifier import VerifierAgent, rebuild_output, resolve_evidence
from src.domain.scope import AGENT_SCOPES, DataScope
from src.models import CaseOutput

from tests.test_policy import findings_for


@pytest.fixture
def scope(dataset):
    return DataScope(dataset, AGENT_SCOPES["verifier"])


def order_id_of(case_by_id, case_id):
    return case_by_id[case_id]["customer_request"]["claimed_order_id"]


async def draft_for(dataset, case_by_id, case_id):
    order_id = order_id_of(case_by_id, case_id)
    result = await PolicyAgent(None).handle(
        new_message(case_id, "coordinator", "policy", "request",
                    {"case_id": case_id, "order_id": order_id,
                     "findings": findings_for(dataset, order_id)})
    )
    return order_id, result["output"]


async def verify(dataset, case_id, order_id, output):
    return await VerifierAgent(dataset).handle(
        new_message(case_id, "coordinator", "verifier", "request",
                    {"case_id": case_id, "order_id": order_id, "output": output})
    )


def test_verifier_holds_the_full_scope(dataset):
    assert sorted(VerifierAgent(dataset).card.data_scope) == [
        "order_items", "order_payments", "orders", "sellers"
    ]


def test_verifier_uses_no_llm(dataset):
    assert VerifierAgent(dataset).card.uses_llm is False


def test_resolve_evidence_accepts_real_ids(scope, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    assert resolve_evidence(scope, f"order:{order_id}") is True
    assert resolve_evidence(scope, f"item:{order_id}:1") is True
    assert resolve_evidence(scope, f"payment:{order_id}:1") is True
    assert resolve_evidence(scope, "policy:SELLER_HANDOFF_AFTER_LIMIT") is True


def test_resolve_evidence_rejects_fabricated_ids(scope, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    assert resolve_evidence(scope, "order:not_a_real_order") is False
    assert resolve_evidence(scope, f"item:{order_id}:99") is False
    assert resolve_evidence(scope, f"payment:{order_id}:99") is False
    assert resolve_evidence(scope, "seller:not_a_real_seller") is False
    assert resolve_evidence(scope, "policy:MADE_UP_CODE") is False
    assert resolve_evidence(scope, "refund:whatever") is False
    assert resolve_evidence(scope, "item:missing_index") is False


async def test_a_clean_draft_passes_untouched(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    result = await verify(dataset, "EC_001", order_id, output)
    assert result["verified"] is True
    assert result["rebuilt"] is False
    assert result["issues"] == []
    assert result["output"] == output


async def test_a_tampered_primary_issue_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["assessment"]["primary_issue"] = "unsupported_late_claim"
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["verified"] is False
    assert result["rebuilt"] is True
    assert result["output"]["assessment"]["primary_issue"] == "late_delivery_seller"
    assert any("primary_issue" in issue for issue in result["issues"])


async def test_a_tampered_refund_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["financial_resolution"]["recommended_refund_brl"] = 9999.0
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["rebuilt"] is True
    assert result["output"]["financial_resolution"]["recommended_refund_brl"] == 12.04


async def test_fabricated_evidence_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["evidence_ids"] = ["order:totally_made_up"]
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["rebuilt"] is True
    assert any("evidence" in issue for issue in result["issues"])
    assert all(resolve_evidence(DataScope(dataset, AGENT_SCOPES["verifier"]), e)
               for e in result["output"]["evidence_ids"])


async def test_a_schema_violation_is_rebuilt(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["assessment"]["confidence"] = 4.2
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["rebuilt"] is True
    CaseOutput.model_validate(result["output"])


async def test_rebuilt_output_preserves_a_valid_confidence(dataset, case_by_id):
    order_id, output = await draft_for(dataset, case_by_id, "EC_001")
    tampered = copy.deepcopy(output)
    tampered["assessment"]["confidence"] = 0.7
    tampered["assessment"]["primary_issue"] = "unsupported_late_claim"
    result = await verify(dataset, "EC_001", order_id, tampered)
    assert result["output"]["assessment"]["confidence"] == 0.7


def test_rebuild_output_works_for_every_case(scope, cases):
    for case in cases:
        output = rebuild_output(
            scope, case["case_id"], case["customer_request"]["claimed_order_id"], 0.95
        )
        CaseOutput.model_validate(output.model_dump())


async def test_all_fifty_drafts_verify_clean(dataset, cases, case_by_id):
    agent = VerifierAgent(dataset)
    for case in cases:
        order_id, output = await draft_for(dataset, case_by_id, case["case_id"])
        result = await agent.handle(
            new_message(case["case_id"], "coordinator", "verifier", "request",
                        {"case_id": case["case_id"], "order_id": order_id, "output": output})
        )
        assert result["verified"] is True, (case["case_id"], result["issues"])
