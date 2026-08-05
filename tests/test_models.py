import pytest
from pydantic import ValidationError

from src.models import (
    AffectedEntities,
    Assessment,
    CaseOutput,
    Finding,
    FinancialResolution,
    RankedCause,
    ResponsibleParty,
    RootCauseAnalysis,
)


def _valid_output() -> CaseOutput:
    return CaseOutput(
        case_id="EC_001",
        assessment=Assessment(
            primary_issue="late_delivery_seller",
            case_status="action_required",
            confidence=0.95,
        ),
        affected_entities=AffectedEntities(
            order_ids=["abc"], item_ids=["abc:1"], seller_ids=["s1"], payment_ids=["abc:1"]
        ),
        root_cause_analysis=RootCauseAnalysis(
            ranked_causes=[RankedCause(cause_code="SELLER_HANDOFF_AFTER_LIMIT", rank=1)],
            responsible_parties=[ResponsibleParty(party_type="seller", party_id="s1")],
        ),
        evidence_ids=["order:abc", "policy:SELLER_HANDOFF_AFTER_LIMIT"],
        financial_resolution=FinancialResolution(
            currency="BRL",
            item_total_brl=119.90,
            freight_total_brl=12.04,
            payment_total_brl=131.94,
            recommended_refund_brl=12.04,
        ),
        resolution_actions=["refund_freight"],
    )


def test_valid_output_round_trips_to_dict():
    data = _valid_output().model_dump()
    assert data["case_id"] == "EC_001"
    assert data["financial_resolution"]["currency"] == "BRL"


def test_confidence_above_one_is_rejected():
    with pytest.raises(ValidationError):
        Assessment(primary_issue="late_delivery_seller", case_status="action_required", confidence=1.5)


def test_unknown_primary_issue_is_rejected():
    with pytest.raises(ValidationError):
        Assessment(primary_issue="made_up_issue", case_status="no_action", confidence=0.5)


def test_unknown_case_status_is_rejected():
    with pytest.raises(ValidationError):
        Assessment(primary_issue="unsupported_late_claim", case_status="maybe", confidence=0.5)


def test_entity_set_caps_at_five():
    with pytest.raises(ValidationError):
        AffectedEntities(order_ids=["a", "b", "c", "d", "e", "f"], item_ids=[], seller_ids=[], payment_ids=[])


def test_evidence_caps_at_ten():
    data = _valid_output().model_dump()
    data["evidence_ids"] = [f"order:{i}" for i in range(11)]
    with pytest.raises(ValidationError):
        CaseOutput.model_validate(data)


def test_ranked_causes_cap_at_three():
    with pytest.raises(ValidationError):
        RootCauseAnalysis(
            ranked_causes=[RankedCause(cause_code="DELIVERY_WITHIN_ESTIMATE", rank=i) for i in range(1, 5)],
            responsible_parties=[],
        )


def test_resolution_actions_cap_at_five():
    output = _valid_output().model_dump()
    output["resolution_actions"] = ["refund_freight"] * 6
    with pytest.raises(ValidationError):
        CaseOutput.model_validate(output)


def test_empty_entity_sets_are_allowed():
    entities = AffectedEntities(order_ids=["a"], item_ids=[], seller_ids=[], payment_ids=["a:1"])
    assert entities.item_ids == []


def test_finding_separates_facts_from_llm_fields():
    finding = Finding(
        agent="payment",
        facts={"payment_total": "131.94"},
        observations=["single payment row"],
        domain_confidence=1.0,
        evidence_ids=["payment:abc:1"],
    )
    assert finding.facts["payment_total"] == "131.94"
    assert finding.domain_confidence == 1.0


def test_finding_confidence_is_bounded():
    with pytest.raises(ValidationError):
        Finding(agent="payment", facts={}, observations=[], domain_confidence=2.0, evidence_ids=[])
