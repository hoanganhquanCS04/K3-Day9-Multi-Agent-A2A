from datetime import datetime
from decimal import Decimal

from src.domain.loader import REQUIRED_TABLES, parse_ts


def test_parse_ts_reads_the_canonical_format():
    assert parse_ts("2017-10-02 10:56:33") == datetime(2017, 10, 2, 10, 56, 33)


def test_parse_ts_returns_none_for_empty_and_whitespace():
    assert parse_ts("") is None
    assert parse_ts("   ") is None


def test_required_tables_excludes_the_heavy_unused_ones():
    assert set(REQUIRED_TABLES) == {"orders", "order_items", "order_payments", "sellers"}


def test_dataset_loads_all_orders(dataset):
    assert len(dataset.orders) == 99441


def test_dataset_has_no_duplicate_order_ids(dataset):
    # dict construction would silently drop dupes, so assert the known row count.
    assert len(dataset.orders) == 99441


def test_dataset_loads_sellers(dataset):
    assert len(dataset.seller_ids) == 3095


def test_known_order_parses_correctly(dataset):
    order = dataset.orders["e481f51cbdc54678b7cc49136f2d6af7"]
    assert order.order_status == "delivered"
    assert order.delivered_customer_at == datetime(2017, 10, 10, 21, 25, 13)
    assert order.estimated_delivery_at == datetime(2017, 10, 18, 0, 0, 0)


def test_item_prices_are_decimal(dataset):
    item = dataset.items["00010242fe8c5a6d1ba2dd792cb16214"][0]
    assert item.price == Decimal("58.90")
    assert item.freight_value == Decimal("13.29")
    assert item.order_item_id == 1


def test_payment_values_are_decimal(dataset):
    payment = dataset.payments["b81ef226f3fe1789b1e8b2acac839d17"][0]
    assert payment.payment_value == Decimal("99.33")
    assert payment.payment_sequential == 1


def test_unavailable_case_order_has_no_items(dataset, case_by_id):
    order_id = case_by_id["EC_027"]["customer_request"]["claimed_order_id"]
    assert dataset.items.get(order_id, []) == []
    assert len(dataset.payments[order_id]) == 1


def test_items_and_payments_are_sorted_by_sequence(dataset, case_by_id):
    order_id = case_by_id["EC_030"]["customer_request"]["claimed_order_id"]
    seqs = [p.payment_sequential for p in dataset.payments[order_id]]
    assert seqs == [1, 2, 3]


def test_all_fifty_claimed_orders_exist(dataset, cases):
    missing = [
        c["case_id"] for c in cases
        if c["customer_request"]["claimed_order_id"] not in dataset.orders
    ]
    assert missing == []
