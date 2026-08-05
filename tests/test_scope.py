import pytest

from src.domain.scope import AGENT_SCOPES, DataScope, ScopeViolationError


def test_policy_agent_has_an_empty_scope():
    assert AGENT_SCOPES["policy"] == frozenset()


def test_scope_table_matches_the_design():
    assert AGENT_SCOPES["order_seller"] == frozenset({"orders", "order_items", "sellers"})
    assert AGENT_SCOPES["payment"] == frozenset({"order_payments", "order_items"})
    assert AGENT_SCOPES["delivery"] == frozenset({"orders"})
    assert AGENT_SCOPES["verifier"] == frozenset(
        {"orders", "order_items", "order_payments", "sellers"}
    )


def test_policy_scope_raises_on_every_accessor(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["policy"])
    with pytest.raises(ScopeViolationError):
        scope.get_order("e481f51cbdc54678b7cc49136f2d6af7")
    with pytest.raises(ScopeViolationError):
        scope.get_items("e481f51cbdc54678b7cc49136f2d6af7")
    with pytest.raises(ScopeViolationError):
        scope.get_payments("e481f51cbdc54678b7cc49136f2d6af7")
    with pytest.raises(ScopeViolationError):
        scope.seller_exists("anything")


def test_delivery_scope_reads_orders_but_not_payments(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["delivery"])
    assert scope.get_order("e481f51cbdc54678b7cc49136f2d6af7").order_status == "delivered"
    with pytest.raises(ScopeViolationError):
        scope.get_payments("e481f51cbdc54678b7cc49136f2d6af7")


def test_payment_scope_reads_payments_but_not_orders(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["payment"])
    assert len(scope.get_payments("b81ef226f3fe1789b1e8b2acac839d17")) == 1
    with pytest.raises(ScopeViolationError):
        scope.get_order("e481f51cbdc54678b7cc49136f2d6af7")


def test_order_seller_scope_reads_sellers(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["order_seller"])
    item = scope.get_items("00010242fe8c5a6d1ba2dd792cb16214")[0]
    assert scope.seller_exists(item.seller_id) is True
    assert scope.seller_exists("not_a_real_seller") is False


def test_violation_message_names_the_agent_scope_and_table(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["delivery"])
    with pytest.raises(ScopeViolationError, match="order_payments"):
        scope.get_payments("e481f51cbdc54678b7cc49136f2d6af7")


def test_missing_order_returns_none_rather_than_raising(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["delivery"])
    assert scope.get_order("does_not_exist") is None


def test_missing_items_return_empty_list(dataset):
    scope = DataScope(dataset, AGENT_SCOPES["order_seller"])
    assert scope.get_items("does_not_exist") == []
