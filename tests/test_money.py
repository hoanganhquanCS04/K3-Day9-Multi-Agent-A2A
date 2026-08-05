from decimal import Decimal

from src.domain.money import ZERO, SPLIT_TOLERANCE, as_float, money_sum, to_money


def test_to_money_quantizes_to_two_places():
    assert to_money("58.9") == Decimal("58.90")
    assert to_money(13.29) == Decimal("13.29")


def test_to_money_rounds_half_up():
    assert to_money("0.125") == Decimal("0.13")
    assert to_money("0.135") == Decimal("0.14")


def test_money_sum_has_no_float_drift():
    # These are real EC_001 values; float arithmetic yields -0.00 here.
    total = money_sum(["119.90", "12.04"])
    assert total == Decimal("131.94")
    assert total - to_money("131.94") == ZERO


def test_money_sum_of_empty_is_zero():
    assert money_sum([]) == ZERO


def test_as_float_is_json_safe():
    assert as_float(Decimal("0.00")) == 0.0
    assert as_float(Decimal("131.94")) == 131.94


def test_split_tolerance_value():
    assert SPLIT_TOLERANCE == Decimal("0.10")
