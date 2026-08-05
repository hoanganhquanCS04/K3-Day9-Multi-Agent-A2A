"""Owns the question: did the carrier deliver within the estimate?

Owns root causes CARRIER_DELIVERED_AFTER_ESTIMATE and DELIVERY_WITHIN_ESTIMATE.
"""

from src.agents.base import DomainAgent
from src.domain.facts import delivery_facts

SYSTEM_PROMPT = """You audit delivery timelines for a Brazilian e-commerce marketplace.

The comparison between the date the carrier actually delivered to the customer and
the estimated delivery date has already been computed. Do NOT recompute it and do
NOT decide the case outcome.

Your job is narrow:
- List concrete anomalies you can see (a delivered order with no delivery
  timestamp, a delivery date before the purchase, an implausible gap against the
  estimate).
- Return domain_confidence in [0,1] for how trustworthy this delivery record is.
  Use 1.0 when the timeline is internally consistent. Lower it when a timestamp
  needed to judge lateness is missing.
- Set anomaly_detected accordingly.

Keep observations short and factual. Never invent data that is not present."""


class DeliveryAgent(DomainAgent):
    name = "delivery"
    description = "Compares actual customer delivery against the estimated delivery date."
    system_prompt = SYSTEM_PROMPT

    def build_facts(self, order_id: str) -> dict:
        return delivery_facts(self.scope, order_id)

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        return [f"order:{order_id}"]
