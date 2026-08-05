from __future__ import annotations

from src.utils import first_n_unique


def item_evidence_ids(items: list[dict]) -> list[str]:
    return [
        f"item:{row['order_id']}:{int(float(row['order_item_id']))}"
        for row in items
    ]


def payment_evidence_ids(payments: list[dict]) -> list[str]:
    return [
        f"payment:{row['order_id']}:{int(float(row['payment_sequential']))}"
        for row in sorted(
            payments,
            key=lambda row: int(float(row["payment_sequential"])),
        )
    ]


def seller_evidence_ids(items: list[dict]) -> list[str]:
    seller_ids = first_n_unique([row.get("seller_id", "") for row in items], 5)
    return [f"seller:{seller_id}" for seller_id in seller_ids]


class EvidenceComposerAgent:
    name = "evidence_composer"

    def compose(self, bundle: dict, cause_code: str) -> list[str]:
        order = bundle["order"] or {}
        order_id = order.get("order_id")
        if not order_id:
            raise ValueError("cannot compose evidence without an order")

        # Canonical source order is part of the submission contract. Include every
        # source row used by the case while respecting the ten-ID output limit.
        evidence = [f"order:{order_id}"]
        evidence.extend(item_evidence_ids(bundle["items"])[:3])
        evidence.extend(payment_evidence_ids(bundle["payments"])[:3])
        if cause_code == "SELLER_HANDOFF_AFTER_LIMIT":
            evidence.extend(seller_evidence_ids(bundle["items"])[:2])
        evidence = first_n_unique(evidence, 9)
        evidence.append(f"policy:{cause_code}")
        return evidence


def evidence_catalog(bundle: dict, cause_code: str) -> set[str]:
    order = bundle["order"] or {}
    catalog = {
        *item_evidence_ids(bundle["items"]),
        *payment_evidence_ids(bundle["payments"]),
        *seller_evidence_ids(bundle["items"]),
        f"policy:{cause_code}",
    }
    if order.get("order_id"):
        catalog.add(f"order:{order['order_id']}")
    return catalog
