"""CSV ingestion for the four tables the decision table actually needs.

Deliberately does not load geolocation (1,000,163 rows / 62 MB), customers,
products, order_reviews, or the category translation: none of them appear in
EC_POLICY_V1, and the evidence ID format cannot reference them anyway.
"""

import csv
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from src.domain.money import to_money

REQUIRED_TABLES = ("orders", "order_items", "order_payments", "sellers")

_FILENAMES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
}

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse_ts(value: str) -> datetime | None:
    """Parse a CSV timestamp. Blank means unknown, which callers treat as False."""
    text = (value or "").strip()
    if not text:
        return None
    return datetime.strptime(text, _TS_FORMAT)


@dataclass(frozen=True, slots=True)
class OrderRow:
    order_id: str
    customer_id: str
    order_status: str
    purchased_at: datetime | None
    approved_at: datetime | None
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_at: datetime | None


@dataclass(frozen=True, slots=True)
class ItemRow:
    order_id: str
    order_item_id: int
    product_id: str
    seller_id: str
    shipping_limit_at: datetime | None
    price: Decimal
    freight_value: Decimal


@dataclass(frozen=True, slots=True)
class PaymentRow:
    order_id: str
    payment_sequential: int
    payment_type: str
    payment_installments: int
    payment_value: Decimal


@dataclass(frozen=True, slots=True)
class Dataset:
    orders: dict[str, OrderRow]
    items: dict[str, list[ItemRow]]
    payments: dict[str, list[PaymentRow]]
    seller_ids: frozenset[str]


def _read(data_dir: Path, table: str):
    path = data_dir / _FILENAMES[table]
    with path.open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def load_dataset(data_dir: Path) -> Dataset:
    orders: dict[str, OrderRow] = {}
    for row in _read(data_dir, "orders"):
        orders[row["order_id"]] = OrderRow(
            order_id=row["order_id"],
            customer_id=row["customer_id"],
            order_status=row["order_status"],
            purchased_at=parse_ts(row["order_purchase_timestamp"]),
            approved_at=parse_ts(row["order_approved_at"]),
            delivered_carrier_at=parse_ts(row["order_delivered_carrier_date"]),
            delivered_customer_at=parse_ts(row["order_delivered_customer_date"]),
            estimated_delivery_at=parse_ts(row["order_estimated_delivery_date"]),
        )

    items: dict[str, list[ItemRow]] = {}
    for row in _read(data_dir, "order_items"):
        items.setdefault(row["order_id"], []).append(
            ItemRow(
                order_id=row["order_id"],
                order_item_id=int(row["order_item_id"]),
                product_id=row["product_id"],
                seller_id=row["seller_id"],
                shipping_limit_at=parse_ts(row["shipping_limit_date"]),
                price=to_money(row["price"]),
                freight_value=to_money(row["freight_value"]),
            )
        )
    for rows in items.values():
        rows.sort(key=lambda r: r.order_item_id)

    payments: dict[str, list[PaymentRow]] = {}
    for row in _read(data_dir, "order_payments"):
        payments.setdefault(row["order_id"], []).append(
            PaymentRow(
                order_id=row["order_id"],
                payment_sequential=int(row["payment_sequential"]),
                payment_type=row["payment_type"],
                payment_installments=int(row["payment_installments"]),
                payment_value=to_money(row["payment_value"]),
            )
        )
    for rows in payments.values():
        rows.sort(key=lambda r: r.payment_sequential)

    seller_ids = frozenset(row["seller_id"] for row in _read(data_dir, "sellers"))

    return Dataset(orders=orders, items=items, payments=payments, seller_ids=seller_ids)
