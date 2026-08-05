import collections
from decimal import Decimal

import pytest

from src.domain.facts import (
    delivery_facts,
    full_facts,
    merge_facts,
    order_seller_facts,
    payment_facts,
)
from src.domain.money import ZERO
from src.domain.rules import apply_policy
from src.domain.scope import AGENT_SCOPES, DataScope, ScopeViolationError

GOLDEN = {
    "unsupported_late_claim": 9,
    "valid_split_payment": 9,
    "late_delivery_seller": 8,
    "canceled_order_paid": 8,
    "unavailable_order_paid": 8,
    "late_delivery_logistics": 8,
}


@pytest.fixture
def scopes(dataset):
    return {name: DataScope(dataset, AGENT_SCOPES[name]) for name in AGENT_SCOPES}


def order_id_of(case_by_id, case_id):
    return case_by_id[case_id]["customer_request"]["claimed_order_id"]


def test_order_seller_facts_on_a_late_seller_case(scopes, case_by_id):
    facts = order_seller_facts(scopes["order_seller"], order_id_of(case_by_id, "EC_001"))
    assert facts["order_status"] == "delivered"
    assert facts["item_total"] == "119.90"
    assert facts["freight_total"] == "12.04"
    assert facts["item_count"] == 1
    assert facts["seller_handoff_late"] is True
    assert facts["violating_seller_id"] is not None
    assert facts["unknown_sellers"] == []


def test_order_seller_facts_on_an_order_without_items(scopes, case_by_id):
    facts = order_seller_facts(scopes["order_seller"], order_id_of(case_by_id, "EC_027"))
    assert facts["order_status"] == "unavailable"
    assert facts["item_total"] == "0.00"
    assert facts["freight_total"] == "0.00"
    assert facts["item_count"] == 0
    assert facts["seller_ids"] == []
    assert facts["item_keys"] == []
    assert facts["seller_handoff_late"] is False
    assert facts["violating_seller_id"] is None


def test_payment_facts_reconcile_a_split_payment(scopes, case_by_id):
    facts = payment_facts(scopes["payment"], order_id_of(case_by_id, "EC_004"))
    assert facts["payment_count"] == 2
    assert facts["payment_reconciled"] is True
    assert facts["payment_total"] == "211.96"
    assert facts["payment_keys"] == [
        f"{order_id_of(case_by_id, 'EC_004')}:1",
        f"{order_id_of(case_by_id, 'EC_004')}:2",
    ]


def test_payment_facts_on_a_three_row_split(scopes, case_by_id):
    facts = payment_facts(scopes["payment"], order_id_of(case_by_id, "EC_030"))
    assert facts["payment_count"] == 3
    assert facts["payment_reconciled"] is True


def test_payment_facts_do_not_reconcile_without_items(scopes, case_by_id):
    facts = payment_facts(scopes["payment"], order_id_of(case_by_id, "EC_027"))
    assert facts["payment_total"] == "74.70"
    assert facts["payment_reconciled"] is False


def test_delivery_facts_detect_lateness(scopes, case_by_id):
    facts = delivery_facts(scopes["delivery"], order_id_of(case_by_id, "EC_009"))
    assert facts["late_delivery"] is True
    assert facts["delivered_customer_at"] is not None


def test_delivery_facts_on_an_on_time_order(scopes, case_by_id):
    facts = delivery_facts(scopes["delivery"], order_id_of(case_by_id, "EC_002"))
    assert facts["late_delivery"] is False


def test_delivery_facts_handle_a_missing_delivery_timestamp(scopes, case_by_id):
    facts = delivery_facts(scopes["delivery"], order_id_of(case_by_id, "EC_003"))
    assert facts["delivered_customer_at"] is None
    assert facts["late_delivery"] is False


def test_builders_respect_their_scope(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    with pytest.raises(ScopeViolationError):
        order_seller_facts(scopes["delivery"], order_id)
    with pytest.raises(ScopeViolationError):
        payment_facts(scopes["delivery"], order_id)
    with pytest.raises(ScopeViolationError):
        delivery_facts(scopes["payment"], order_id)


def test_policy_scope_cannot_build_any_facts(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    with pytest.raises(ScopeViolationError):
        full_facts(scopes["policy"], order_id)


def test_merge_facts_reassembles_a_case(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    merged = merge_facts(
        order_id,
        {
            "order_seller": order_seller_facts(scopes["order_seller"], order_id),
            "payment": payment_facts(scopes["payment"], order_id),
            "delivery": delivery_facts(scopes["delivery"], order_id),
        },
    )
    assert merged.order_id == order_id
    assert merged.order_status == "delivered"
    assert merged.item_total == Decimal("119.90")
    assert merged.payment_total == Decimal("131.94")
    assert merged.late_delivery is True
    assert merged.seller_handoff_late is True


def test_merge_matches_full_facts(scopes, case_by_id):
    order_id = order_id_of(case_by_id, "EC_001")
    merged = merge_facts(
        order_id,
        {
            "order_seller": order_seller_facts(scopes["order_seller"], order_id),
            "payment": payment_facts(scopes["payment"], order_id),
            "delivery": delivery_facts(scopes["delivery"], order_id),
        },
    )
    assert merged == full_facts(scopes["verifier"], order_id)


def test_ec008_is_canceled_despite_a_late_seller_handoff(scopes, case_by_id):
    facts = full_facts(scopes["verifier"], order_id_of(case_by_id, "EC_008"))
    assert facts.order_status == "canceled"
    assert facts.seller_handoff_late is True
    assert facts.delivered_customer_at is None
    assert facts.late_delivery is False
    assert apply_policy(facts).primary_issue == "canceled_order_paid"


def test_golden_distribution_across_all_fifty_cases(scopes, cases):
    counts = collections.Counter()
    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        counts[apply_policy(facts).primary_issue] += 1
    assert dict(counts) == GOLDEN


def test_no_case_falls_outside_the_decision_table(scopes, cases):
    assert sum(GOLDEN.values()) == 50
    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        assert apply_policy(facts).primary_issue in GOLDEN


def test_every_case_reconciles_or_is_unavailable(scopes, cases):
    from src.domain.money import SPLIT_TOLERANCE

    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        if facts.order_status == "unavailable":
            assert facts.item_total == ZERO
            assert facts.freight_total == ZERO
            continue
        diff = facts.payment_total - (facts.item_total + facts.freight_total)
        assert abs(diff) <= SPLIT_TOLERANCE, case["case_id"]


def test_no_case_has_multiple_sellers(scopes, cases):
    for case in cases:
        facts = full_facts(scopes["verifier"], case["customer_request"]["claimed_order_id"])
        assert len(facts.seller_ids) <= 1, case["case_id"]
