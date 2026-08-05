from decimal import Decimal

from src.domain.evidence import EVIDENCE_PATTERN, build_evidence_ids, cap
from src.domain.money import ZERO, to_money
from src.domain.rules import CaseFacts

from tests.test_rules import facts as make_facts


def test_cap_truncates_to_five():
    assert cap([str(i) for i in range(9)]) == ["0", "1", "2", "3", "4"]


def test_cap_preserves_short_lists():
    assert cap(["a", "b"]) == ["a", "b"]


def test_order_comes_first_and_policy_last():
    ids = build_evidence_ids(make_facts(), ["DELIVERY_WITHIN_ESTIMATE"])
    assert ids[0] == "order:o1"
    assert ids[-1] == "policy:DELIVERY_WITHIN_ESTIMATE"


def test_full_evidence_ordering_walks_order_item_payment_policy():
    ids = build_evidence_ids(make_facts(), ["DELIVERY_WITHIN_ESTIMATE"])
    assert ids == [
        "order:o1",
        "item:o1:1",
        "payment:o1:1",
        "policy:DELIVERY_WITHIN_ESTIMATE",
    ]


def test_seller_ids_appear_only_when_a_seller_is_blamed():
    blamed = build_evidence_ids(
        make_facts(), ["SELLER_HANDOFF_AFTER_LIMIT"], include_sellers=True
    )
    assert blamed == [
        "order:o1",
        "item:o1:1",
        "payment:o1:1",
        "seller:s1",
        "policy:SELLER_HANDOFF_AFTER_LIMIT",
    ]
    cleared = build_evidence_ids(make_facts(), ["CARRIER_DELIVERED_AFTER_ESTIMATE"])
    assert not any(e.startswith("seller:") for e in cleared)


def test_item_and_seller_ids_are_absent_when_there_are_no_items():
    ids = build_evidence_ids(
        make_facts(item_count=0, item_keys=[], seller_ids=[], item_total=ZERO, freight_total=ZERO),
        ["ORDER_UNAVAILABLE_AFTER_PAYMENT"],
    )
    assert ids == ["order:o1", "payment:o1:1", "policy:ORDER_UNAVAILABLE_AFTER_PAYMENT"]


def test_evidence_never_exceeds_ten():
    ids = build_evidence_ids(
        make_facts(
            item_keys=[f"o1:{i}" for i in range(1, 8)],
            payment_keys=[f"o1:{i}" for i in range(1, 8)],
            seller_ids=[f"s{i}" for i in range(1, 8)],
        ),
        ["SELLER_HANDOFF_AFTER_LIMIT"],
        include_sellers=True,
    )
    assert len(ids) == 10
    assert ids[0] == "order:o1"
    assert ids[-1] == "policy:SELLER_HANDOFF_AFTER_LIMIT"


def test_duplicate_sellers_are_collapsed():
    ids = build_evidence_ids(
        make_facts(seller_ids=["s1", "s1", "s2"]),
        ["SELLER_HANDOFF_AFTER_LIMIT"],
        include_sellers=True,
    )
    assert ids.count("seller:s1") == 1
    assert "seller:s2" in ids


def test_every_generated_id_matches_the_allowed_pattern():
    ids = build_evidence_ids(
        make_facts(), ["SELLER_HANDOFF_AFTER_LIMIT"], include_sellers=True
    )
    for evidence_id in ids:
        assert EVIDENCE_PATTERN.match(evidence_id), evidence_id


def test_pattern_rejects_malformed_ids():
    assert EVIDENCE_PATTERN.match("item:abc") is None
    assert EVIDENCE_PATTERN.match("refund:abc:1") is None
    assert EVIDENCE_PATTERN.match("order:") is None
