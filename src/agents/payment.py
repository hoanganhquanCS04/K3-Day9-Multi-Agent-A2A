"""Owns the question: does the money reconcile?

Owns root cause MULTIPLE_PAYMENTS_RECONCILED.
"""

from src.agents.base import DomainAgent
from src.domain.facts import payment_facts

SYSTEM_PROMPT = """You audit payment records for a Brazilian e-commerce marketplace.

All amounts have already been computed exactly using decimal arithmetic. Do NOT
perform arithmetic yourself, do NOT restate totals, and do NOT decide the case
outcome.

Your job is narrow:
- List concrete anomalies you can see (a reconciliation difference outside the
  0.10 BRL tolerance, payments present with no items, an unusual mix of payment
  types across rows).
- Return domain_confidence in [0,1] for how trustworthy this payment record is.
  Use 1.0 when the rows are internally consistent.
- Set anomaly_detected accordingly.

Keep observations short and factual. Never invent data that is not present."""


class PaymentAgent(DomainAgent):
    name = "payment"
    description = "Reconciles payment rows against item price plus freight within a 0.10 BRL tolerance."
    system_prompt = SYSTEM_PROMPT

    def build_facts(self, order_id: str) -> dict:
        return payment_facts(self.scope, order_id)

    def build_evidence(self, order_id: str, facts: dict) -> list[str]:
        return [f"payment:{key}" for key in facts["payment_keys"]]
