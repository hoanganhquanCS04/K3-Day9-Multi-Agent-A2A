from __future__ import annotations

import csv
from pathlib import Path


class OlistDataStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.orders_by_id: dict[str, dict] = {}
        self.items_by_order: dict[str, list[dict]] = {}
        self.payments_by_order: dict[str, list[dict]] = {}
        self.sellers_by_id: dict[str, dict] = {}

    def load(self) -> "OlistDataStore":
        self.orders_by_id = {
            row["order_id"]: row
            for row in self._read_csv("olist_orders_dataset.csv")
        }
        self.items_by_order = self._group_by(
            self._read_csv("olist_order_items_dataset.csv"),
            "order_id",
        )
        self.payments_by_order = self._group_by(
            self._read_csv("olist_order_payments_dataset.csv"),
            "order_id",
        )
        self.sellers_by_id = {
            row["seller_id"]: row
            for row in self._read_csv("olist_sellers_dataset.csv")
        }
        return self

    def get_bundle(self, order_id: str) -> dict:
        items = self.items_by_order.get(order_id, [])
        seller_ids = list(dict.fromkeys(row["seller_id"] for row in items if row.get("seller_id")))
        sellers = [self.sellers_by_id[seller_id] for seller_id in seller_ids if seller_id in self.sellers_by_id]

        return {
            "order_id": order_id,
            "order": self.orders_by_id.get(order_id),
            "items": items,
            "payments": self.payments_by_order.get(order_id, []),
            "sellers": sellers,
        }

    def _read_csv(self, filename: str) -> list[dict]:
        path = self.data_dir / filename
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    @staticmethod
    def _group_by(rows: list[dict], key: str) -> dict[str, list[dict]]:
        grouped: dict[str, list[dict]] = {}
        for row in rows:
            grouped.setdefault(row[key], []).append(row)
        return grouped
