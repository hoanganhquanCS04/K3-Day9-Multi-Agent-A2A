import pytest

from src.a2a.message import new_message
from src.agents.delivery import DeliveryAgent
from src.agents.order_seller import OrderSellerAgent
from src.agents.payment import PaymentAgent
from src.domain.scope import ScopeViolationError
from src.llm.schemas import DomainAssessment
from src.models import Finding


class StubLLM:
    model = "stub-model"

    def __init__(self, result=None, calls=None):
        self._result = result
        self.calls = calls if calls is not None else []

    async def complete_json(self, system, user, schema):
        self.calls.append((system, user, schema))
        return self._result


def order_id_of(case_by_id, case_id):
    return case_by_id[case_id]["customer_request"]["claimed_order_id"]


async def run(agent, order_id):
    return await agent.handle(
        new_message("EC_TEST", "coordinator", agent.card.name, "request", {"order_id": order_id})
    )


def test_cards_declare_their_data_scope(dataset):
    assert sorted(OrderSellerAgent(dataset, None).card.data_scope) == [
        "order_items", "orders", "sellers"
    ]
    assert sorted(PaymentAgent(dataset, None).card.data_scope) == ["order_items", "order_payments"]
    assert DeliveryAgent(dataset, None).card.data_scope == ["orders"]


def test_cards_record_the_model_when_an_llm_is_present(dataset):
    agent = PaymentAgent(dataset, StubLLM())
    assert agent.card.uses_llm is True
    assert agent.card.model == "stub-model"


async def test_order_seller_returns_a_valid_finding(dataset, case_by_id):
    agent = OrderSellerAgent(dataset, StubLLM(
        DomainAssessment(observations=["handoff late"], domain_confidence=0.9, anomaly_detected=True)
    ))
    finding = Finding.model_validate(await run(agent, order_id_of(case_by_id, "EC_001")))
    assert finding.agent == "order_seller"
    assert finding.facts["item_total"] == "119.90"
    assert finding.observations == ["handoff late"]
    assert finding.domain_confidence == 0.9


async def test_order_seller_evidence_covers_items_and_sellers(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    finding = Finding.model_validate(await run(OrderSellerAgent(dataset, None), order_id))
    assert f"item:{order_id}:1" in finding.evidence_ids
    assert any(e.startswith("seller:") for e in finding.evidence_ids)
    assert not any(e.startswith("payment:") for e in finding.evidence_ids)


async def test_payment_evidence_covers_payment_rows_only(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_004")
    finding = Finding.model_validate(await run(PaymentAgent(dataset, None), order_id))
    assert finding.evidence_ids == [f"payment:{order_id}:1", f"payment:{order_id}:2"]


async def test_delivery_evidence_is_the_order(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_009")
    finding = Finding.model_validate(await run(DeliveryAgent(dataset, None), order_id))
    assert finding.evidence_ids == [f"order:{order_id}"]
    assert finding.facts["late_delivery"] is True


async def test_missing_llm_yields_full_confidence_and_no_observations(dataset, case_by_id):
    finding = Finding.model_validate(
        await run(DeliveryAgent(dataset, None), order_id_of(case_by_id, "EC_002"))
    )
    assert finding.observations == []
    assert finding.domain_confidence == 1.0


async def test_llm_failure_degrades_to_full_confidence(dataset, case_by_id):
    agent = PaymentAgent(dataset, StubLLM(None))
    finding = Finding.model_validate(await run(agent, order_id_of(case_by_id, "EC_004")))
    assert finding.observations == []
    assert finding.domain_confidence == 1.0
    assert finding.facts["payment_count"] == 2


async def test_llm_receives_the_facts_as_user_content(dataset, case_by_id):
    calls: list = []
    agent = DeliveryAgent(dataset, StubLLM(None, calls))
    await run(agent, order_id_of(case_by_id, "EC_009"))
    system, user, schema = calls[0]
    assert schema is DomainAssessment
    assert "late_delivery" in user
    assert "carrier" in system.lower()


async def test_agents_cannot_read_outside_their_scope(dataset, case_by_id):
    """Delivery holds only `orders`; asking it for payment facts must fail."""
    from src.domain.facts import payment_facts

    agent = DeliveryAgent(dataset, None)
    with pytest.raises(ScopeViolationError):
        payment_facts(agent.scope, order_id_of(case_by_id, "EC_004"))


async def test_order_without_items_produces_empty_item_evidence(dataset, case_by_id):
    order_id = order_id_of(case_by_id, "EC_027")
    finding = Finding.model_validate(await run(OrderSellerAgent(dataset, None), order_id))
    assert finding.evidence_ids == []
    assert finding.facts["item_count"] == 0
