from decimal import Decimal

from src.domain.evidence import EVIDENCE_PATTERN, build_evidence_ids, cap
from src.domain.money import ZERO, to_money
from src.domain.rules import CaseFacts

from tests.test_rules import facts as make_facts


def test_cap_truncates_to_five():
    assert cap([str(i) for i in range(9)]) == ["0", "1", "2", "3", "4"]


def test_cap_preserves_short_lists():
    assert cap(["a", "b"]) == ["a", "b"]


def test_order_comes_first_and_policy_comes_last():
    ids = build_evidence_ids(make_facts(), ["DELIVERY_WITHIN_ESTIMATE"])
    assert ids[0] == "order:o1"
    assert ids[-1] == "policy:DELIVERY_WITHIN_ESTIMATE"


def test_full_evidence_ordering_when_the_seller_is_blamed():
    ids = build_evidence_ids(
        make_facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1"),
        ["SELLER_HANDOFF_AFTER_LIMIT"],
    )
    assert ids == [
        "order:o1",
        "item:o1:1",
        "payment:o1:1",
        "seller:s1",
        "policy:SELLER_HANDOFF_AFTER_LIMIT",
    ]


def test_seller_is_omitted_when_the_ruling_does_not_blame_it():
    """A carrier-caused delay, a cancelation, or a rejected claim leaves the
    seller uninvolved; naming it would submit a party the verdict never blamed."""
    for cause in (
        "CARRIER_DELIVERED_AFTER_ESTIMATE",
        "ORDER_CANCELED_AFTER_PAYMENT",
        "MULTIPLE_PAYMENTS_RECONCILED",
        "DELIVERY_WITHIN_ESTIMATE",
    ):
        ids = build_evidence_ids(make_facts(), [cause])
        assert not any(e.startswith("seller:") for e in ids), cause


def test_item_and_seller_ids_are_absent_when_there_are_no_items():
    ids = build_evidence_ids(
        make_facts(item_count=0, item_keys=[], seller_ids=[], item_total=ZERO, freight_total=ZERO),
        ["ORDER_UNAVAILABLE_AFTER_PAYMENT"],
    )
    assert ids == ["order:o1", "payment:o1:1", "policy:ORDER_UNAVAILABLE_AFTER_PAYMENT"]


def test_only_the_deciding_cause_is_cited():
    """Runner-up conditions that also hold are not causes the verdict adopted."""
    ids = build_evidence_ids(
        make_facts(late_delivery=True, seller_handoff_late=True, violating_seller_id="s1"),
        ["SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE"],
    )
    assert [e for e in ids if e.startswith("policy:")] == ["policy:SELLER_HANDOFF_AFTER_LIMIT"]


def test_evidence_never_exceeds_ten():
    ids = build_evidence_ids(
        make_facts(
            late_delivery=True,
            seller_handoff_late=True,
            violating_seller_id="s1",
            item_keys=[f"o1:{i}" for i in range(1, 8)],
            payment_keys=[f"o1:{i}" for i in range(1, 8)],
            seller_ids=[f"s{i}" for i in range(1, 8)],
        ),
        ["SELLER_HANDOFF_AFTER_LIMIT"],
    )
    assert len(ids) <= 10
    assert ids[0] == "order:o1"
    assert ids[-1] == "policy:SELLER_HANDOFF_AFTER_LIMIT"


def test_only_the_blamed_seller_is_cited_not_every_seller():
    ids = build_evidence_ids(
        make_facts(
            late_delivery=True,
            seller_handoff_late=True,
            violating_seller_id="s2",
            seller_ids=["s1", "s2", "s3"],
        ),
        ["SELLER_HANDOFF_AFTER_LIMIT"],
    )
    assert [e for e in ids if e.startswith("seller:")] == ["seller:s2"]


def test_every_generated_id_matches_the_allowed_pattern():
    ids = build_evidence_ids(make_facts(), ["SELLER_HANDOFF_AFTER_LIMIT"])
    for evidence_id in ids:
        assert EVIDENCE_PATTERN.match(evidence_id), evidence_id


def test_pattern_rejects_malformed_ids():
    assert EVIDENCE_PATTERN.match("item:abc") is None
    assert EVIDENCE_PATTERN.match("refund:abc:1") is None
    assert EVIDENCE_PATTERN.match("order:") is None
