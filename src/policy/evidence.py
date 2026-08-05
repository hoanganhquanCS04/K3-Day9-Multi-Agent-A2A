"""Build `evidence_ids` (README §5).

Budget, always <= the 10-ID cap:
    order (1) + item (<=3) + payment (<=3) + seller (<=2) + policy (1)

Every ID is constructed from a row that was actually read out of the CSVs;
the Verifier re-checks existence before anything is written to disk.
"""

from __future__ import annotations

from typing import Any

from src.config import MAX_EVIDENCE
from src.policy.entities import _prioritised_items, _prioritised_sellers
from src.policy.rules import Verdict

MAX_ITEM_EVIDENCE = 3
MAX_PAYMENT_EVIDENCE = 3
MAX_SELLER_EVIDENCE = 2


def build_evidence_ids(
    order_id: str,
    order_facts: dict[str, Any],
    payment_facts: dict[str, Any],
    verdict: Verdict,
) -> list[str]:
    blamed = verdict.late_seller_ids
    evidence: list[str] = []

    if order_facts.get("order_exists"):
        evidence.append(f"order:{order_id}")

    for item in _prioritised_items(order_facts, blamed)[:MAX_ITEM_EVIDENCE]:
        evidence.append(f"item:{order_id}:{item['order_item_id']}")

    for payment in payment_facts.get("payments", [])[:MAX_PAYMENT_EVIDENCE]:
        evidence.append(f"payment:{order_id}:{payment['payment_sequential']}")

    if verdict.root_cause == "SELLER_HANDOFF_AFTER_LIMIT":
        for seller_id in _prioritised_sellers(order_facts, blamed)[:MAX_SELLER_EVIDENCE]:
            evidence.append(f"seller:{seller_id}")

    evidence.append(f"policy:{verdict.root_cause}")

    # De-duplicate while preserving order, then apply the hard cap.
    seen: set[str] = set()
    unique = [e for e in evidence if not (e in seen or seen.add(e))]
    return unique[:MAX_EVIDENCE]
