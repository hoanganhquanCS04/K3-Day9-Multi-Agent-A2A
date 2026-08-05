from datetime import datetime
from decimal import Decimal

import pytest

from src.domain.money import ZERO, to_money
from src.domain.rules import CaseFacts, apply_policy, is_late

T0 = datetime(2018, 1, 1, 0, 0, 0)
T1 = datetime(2018, 1, 10, 0, 0, 0)


def facts(**overrides) -> CaseFacts:
    base = dict(
        order_id="o1",
        order_status="delivered",
        delivered_carrier_at=T0,
        delivered_customer_at=T0,
        estimated_delivery_at=T1,
        late_delivery=False,
        seller_handoff_late=False,
        violating_seller_id=None,
        item_total=to_money("100.00"),
        freight_total=to_money("10.00"),
        payment_total=to_money("110.00"),
        item_count=1,
        payment_count=1,
        payment_reconciled=True,
        seller_ids=["s1"],
        item_keys=["o1:1"],
        payment_keys=["o1:1"],
    )
    base.update(overrides)
    return CaseFacts(**base)


def test_is_late_requires_both_timestamps():
    assert is_late(T1, T0) is True
    assert is_late(T0, T1) is False
    assert is_late(None, T1) is False
    assert is_late(T1, None) is False
    assert is_late(None, None) is False


def test_equal_timestamps_are_not_late():
    assert is_late(T0, T0) is False


def test_canceled_with_payment_refunds_everything():
    outcome = apply_policy(facts(order_status="canceled", payment_total=to_money("109.34")))
    assert outcome.primary_issue == "canceled_order_paid"
    assert outcome.case_status == "action_required"
    assert outcome.root_causes == ["ORDER_CANCELED_AFTER_PAYMENT"]
    assert outcome.responsible_parties == [("platform", "OLIST_PLATFORM")]
    assert outcome.refund == to_money("109.34")
    assert outcome.actions == ["issue_full_refund"]


def test_unavailable_with_payment_refunds_everything():
    outcome = apply_policy(
        facts(order_status="unavailable", item_count=0, item_total=ZERO,
              freight_total=ZERO, payment_total=to_money("74.70"),
              seller_ids=[], item_keys=[], payment_reconciled=False)
    )
    assert outcome.primary_issue == "unavailable_order_paid"
    assert outcome.root_causes == ["ORDER_UNAVAILABLE_AFTER_PAYMENT"]
    assert outcome.refund == to_money("74.70")
    assert outcome.actions == ["issue_full_refund"]


def test_canceled_beats_late_seller_the_ec008_boundary():
    """EC_008: canceled, carrier already had it, and the seller was past its limit."""
    outcome = apply_policy(
        facts(order_status="canceled", late_delivery=False, seller_handoff_late=True,
              violating_seller_id="s1", delivered_customer_at=None,
              payment_total=to_money("250.57"))
    )
    assert outcome.primary_issue == "canceled_order_paid"


def test_late_with_seller_handoff_refunds_freight():
    outcome = apply_policy(
        facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1")
    )
    assert outcome.primary_issue == "late_delivery_seller"
    assert outcome.case_status == "action_required"
    assert outcome.root_causes == ["SELLER_HANDOFF_AFTER_LIMIT"]
    assert outcome.responsible_parties == [("seller", "s1")]
    assert outcome.refund == to_money("10.00")
    assert outcome.actions == ["refund_freight"]


def test_late_without_seller_handoff_blames_logistics():
    outcome = apply_policy(facts(late_delivery=True, seller_handoff_late=False))
    assert outcome.primary_issue == "late_delivery_logistics"
    assert outcome.root_causes == ["CARRIER_DELIVERED_AFTER_ESTIMATE"]
    assert outcome.responsible_parties == [("logistics_provider", "LOGISTICS_PROVIDER")]
    assert outcome.refund == to_money("10.00")
    assert outcome.actions == ["refund_freight"]


def test_late_seller_falls_back_to_logistics_without_a_named_seller():
    outcome = apply_policy(
        facts(late_delivery=True, seller_handoff_late=True, violating_seller_id=None)
    )
    assert outcome.primary_issue == "late_delivery_logistics"


def test_split_payment_reconciled_needs_no_action():
    outcome = apply_policy(
        facts(payment_count=2, payment_reconciled=True, payment_total=to_money("110.00"))
    )
    assert outcome.primary_issue == "valid_split_payment"
    assert outcome.case_status == "no_action"
    assert outcome.root_causes == ["MULTIPLE_PAYMENTS_RECONCILED"]
    assert outcome.responsible_parties == []
    assert outcome.refund == ZERO
    assert outcome.actions == ["explain_valid_split_payment"]


def test_late_delivery_outranks_split_payment():
    """All nine real split cases are `delivered`; ordering here is load-bearing."""
    outcome = apply_policy(
        facts(late_delivery=True, seller_handoff_late=False, payment_count=2,
              payment_reconciled=True)
    )
    assert outcome.primary_issue == "late_delivery_logistics"


def test_on_time_delivery_rejects_the_claim():
    outcome = apply_policy(facts(late_delivery=False))
    assert outcome.primary_issue == "unsupported_late_claim"
    assert outcome.case_status == "no_action"
    assert outcome.root_causes == ["DELIVERY_WITHIN_ESTIMATE"]
    assert outcome.responsible_parties == []
    assert outcome.refund == ZERO
    assert outcome.actions == ["reject_late_refund"]


def test_canceled_without_payment_is_not_a_refund_case():
    outcome = apply_policy(facts(order_status="canceled", payment_total=ZERO))
    assert outcome.primary_issue == "unsupported_late_claim"


def test_split_payment_needs_at_least_two_rows():
    outcome = apply_policy(facts(payment_count=1, payment_reconciled=True))
    assert outcome.primary_issue == "unsupported_late_claim"


def test_unreconciled_split_payment_is_not_valid_split():
    outcome = apply_policy(facts(payment_count=2, payment_reconciled=False))
    assert outcome.primary_issue == "unsupported_late_claim"


def test_every_branch_names_exactly_one_cause():
    """A ruling blames one thing; extra codes read as evidence against parties it clears."""
    for overrides in (
        dict(order_status="canceled", payment_total=to_money("10.00")),
        dict(order_status="unavailable", payment_total=to_money("10.00")),
        dict(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1"),
        dict(late_delivery=True),
        dict(payment_count=2, payment_reconciled=True),
        dict(),
    ):
        assert len(apply_policy(facts(**overrides)).root_causes) == 1


def test_ranked_causes_never_exceed_three():
    for status in ("canceled", "unavailable", "delivered"):
        outcome = apply_policy(
            facts(order_status=status, late_delivery=True, seller_handoff_late=True,
                  violating_seller_id="s1", payment_total=to_money("1.00"))
        )
        assert len(outcome.root_causes) <= 3
