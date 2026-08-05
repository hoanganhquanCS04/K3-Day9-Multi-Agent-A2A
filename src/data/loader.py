"""CSV loading + the least-privilege read layer every agent goes through.

Only the five tables that the policy ladder actually needs are loaded.
`olist_geolocation_dataset.csv` (62 MB) and the reviews / customers /
category-translation tables are deliberately skipped: no rule in EC_POLICY_V1
reads them, and not loading them keeps startup near-instant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any

import pandas as pd

from src.config import ACCESS_MATRIX, DATA_DIR

CSV_FILES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
}

TIMESTAMP_COLUMNS = {
    "orders": [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_items": ["shipping_limit_date"],
}


class AccessDenied(RuntimeError):
    """Raised when an agent reads a table outside its whitelist."""


def _parse_ts(value: Any) -> datetime | None:
    """Naive parse, no timezone conversion (README §2, last bullet)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text or text.lower() in {"nan", "nat", "none"}:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _rows(df: pd.DataFrame) -> list[dict[str, Any]]:
    return df.to_dict(orient="records")


@dataclass(frozen=True)
class Dataset:
    """In-memory, order_id-indexed view of the five relevant tables."""

    orders: dict[str, dict[str, Any]]
    order_items: dict[str, list[dict[str, Any]]]
    order_payments: dict[str, list[dict[str, Any]]]
    sellers: dict[str, dict[str, Any]]
    products: dict[str, dict[str, Any]]

    def has_order(self, order_id: str) -> bool:
        return order_id in self.orders

    def has_item(self, order_id: str, order_item_id: int) -> bool:
        return any(
            int(row["order_item_id"]) == int(order_item_id)
            for row in self.order_items.get(order_id, [])
        )

    def has_payment(self, order_id: str, sequential: int) -> bool:
        return any(
            int(row["payment_sequential"]) == int(sequential)
            for row in self.order_payments.get(order_id, [])
        )

    def has_seller(self, seller_id: str) -> bool:
        return seller_id in self.sellers

    def view(self, agent: str) -> "RestrictedDataset":
        if agent not in ACCESS_MATRIX:
            raise AccessDenied(f"unknown agent {agent!r}")
        return RestrictedDataset(self, agent)


def _project(row: dict[str, Any], allowed: frozenset[str] | str) -> dict[str, Any]:
    if allowed == "*":
        return dict(row)
    return {k: v for k, v in row.items() if k in allowed}


@dataclass(frozen=True)
class RestrictedDataset:
    """Column-level projection of `Dataset` for exactly one agent.

    This is the enforcement point for the access matrix in `src/config.py`:
    every domain tool receives one of these, never the raw `Dataset`.
    """

    _dataset: Dataset
    agent: str

    def _allowed(self, table: str) -> frozenset[str] | str:
        grants = ACCESS_MATRIX[self.agent]
        if table not in grants:
            raise AccessDenied(f"agent {self.agent!r} may not read table {table!r}")
        return grants[table]

    def order(self, order_id: str) -> dict[str, Any] | None:
        allowed = self._allowed("orders")
        row = self._dataset.orders.get(order_id)
        return None if row is None else _project(row, allowed)

    def items(self, order_id: str) -> list[dict[str, Any]]:
        allowed = self._allowed("order_items")
        return [_project(r, allowed) for r in self._dataset.order_items.get(order_id, [])]

    def payments(self, order_id: str) -> list[dict[str, Any]]:
        allowed = self._allowed("order_payments")
        return [
            _project(r, allowed) for r in self._dataset.order_payments.get(order_id, [])
        ]

    def seller(self, seller_id: str) -> dict[str, Any] | None:
        allowed = self._allowed("sellers")
        row = self._dataset.sellers.get(seller_id)
        return None if row is None else _project(row, allowed)

    def product(self, product_id: str) -> dict[str, Any] | None:
        allowed = self._allowed("products")
        row = self._dataset.products.get(product_id)
        return None if row is None else _project(row, allowed)


@lru_cache(maxsize=1)
def load_dataset() -> Dataset:
    """Load + index every table once per process."""
    frames: dict[str, pd.DataFrame] = {}
    for table, filename in CSV_FILES.items():
        df = pd.read_csv(DATA_DIR / filename, dtype=str, keep_default_na=False)
        for col in TIMESTAMP_COLUMNS.get(table, []):
            df[col] = df[col].map(_parse_ts)
        frames[table] = df

    orders = {row["order_id"]: row for row in _rows(frames["orders"])}

    order_items: dict[str, list[dict[str, Any]]] = {}
    for row in _rows(frames["order_items"]):
        row["order_item_id"] = int(row["order_item_id"])
        row["price"] = float(row["price"])
        row["freight_value"] = float(row["freight_value"])
        order_items.setdefault(row["order_id"], []).append(row)
    for rows in order_items.values():
        rows.sort(key=lambda r: r["order_item_id"])

    order_payments: dict[str, list[dict[str, Any]]] = {}
    for row in _rows(frames["order_payments"]):
        row["payment_sequential"] = int(row["payment_sequential"])
        row["payment_installments"] = int(row["payment_installments"] or 0)
        row["payment_value"] = float(row["payment_value"])
        order_payments.setdefault(row["order_id"], []).append(row)
    for rows in order_payments.values():
        rows.sort(key=lambda r: r["payment_sequential"])

    sellers = {row["seller_id"]: row for row in _rows(frames["sellers"])}
    products = {row["product_id"]: row for row in _rows(frames["products"])}

    return Dataset(
        orders=orders,
        order_items=order_items,
        order_payments=order_payments,
        sellers=sellers,
        products=products,
    )
