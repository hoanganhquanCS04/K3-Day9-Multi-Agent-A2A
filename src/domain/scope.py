"""Per-agent data access control.

Agent boundaries in this system are defined by which tables an agent may
read, not by whether it calls an LLM. The Policy Agent's scope is empty on
purpose: it cannot reach the data, so it must rely on handed-off Findings.
"""

from src.domain.loader import Dataset, ItemRow, OrderRow, PaymentRow

AGENT_SCOPES: dict[str, frozenset[str]] = {
    "intake": frozenset(),
    "coordinator": frozenset(),
    "order_seller": frozenset({"orders", "order_items", "sellers"}),
    "payment": frozenset({"order_payments", "order_items"}),
    "delivery": frozenset({"orders"}),
    "policy": frozenset(),
    "verifier": frozenset({"orders", "order_items", "order_payments", "sellers"}),
}


class ScopeViolationError(RuntimeError):
    """Raised when an agent reaches for a table outside its granted scope."""


class DataScope:
    """A read-only view of the Dataset limited to the granted tables."""

    def __init__(self, dataset: Dataset, allowed: frozenset[str]) -> None:
        self._dataset = dataset
        self._allowed = allowed

    @property
    def allowed(self) -> frozenset[str]:
        return self._allowed

    def _check(self, table: str) -> None:
        if table not in self._allowed:
            granted = ", ".join(sorted(self._allowed)) or "<none>"
            raise ScopeViolationError(
                f"access to '{table}' denied; scope grants: {granted}"
            )

    def get_order(self, order_id: str) -> OrderRow | None:
        self._check("orders")
        return self._dataset.orders.get(order_id)

    def get_items(self, order_id: str) -> list[ItemRow]:
        self._check("order_items")
        return self._dataset.items.get(order_id, [])

    def get_payments(self, order_id: str) -> list[PaymentRow]:
        self._check("order_payments")
        return self._dataset.payments.get(order_id, [])

    def seller_exists(self, seller_id: str) -> bool:
        self._check("sellers")
        return seller_id in self._dataset.seller_ids
