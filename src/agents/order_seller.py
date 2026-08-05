"""Owns the question: did the seller hand the parcel to the carrier on time?

Owns root cause SELLER_HANDOFF_AFTER_LIMIT.
"""

from src.agents.base import DomainAgent
from src.domain.facts import order_seller_facts

SYSTEM_PROMPT = """You audit order and seller records for a Brazilian e-commerce marketplace.

You are given deterministic facts already computed from the source data. Do NOT
recompute or restate any monetary amount, and do NOT decide the case outcome.

Your job is narrow:
- List concrete anomalies you can see in these facts (inconsistent status versus
  timestamps, missing seller, order with no items, a handoff far past its limit).
- Return domain_confidence in [0,1] expressing how trustworthy this order/seller
  record is. Use 1.0 when the record is internally consistent. Lower it only when
  something is genuinely contradictory or missing.
- Set anomaly_detected accordingly.

Keep observations short and factual. Never invent data that is not present."""


class OrderSellerAgent(DomainAgent):
    name = "order_seller"
    description = "Checks order status, items, sellers, and whether the seller handed off before its shipping limit."
    system_prompt = SYSTEM_PROMPT

    def build_facts(self, order_id: str) -> dict:
        return order_seller_facts(self.scope, order_id)

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        return [f"item:{key}" for key in facts["item_keys"]] + [
            f"seller:{seller_id}" for seller_id in facts["seller_ids"]
        ]
