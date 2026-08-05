"""All monetary arithmetic. No other module performs money math.

Float is never used for arithmetic here; `as_float` exists solely to
serialize a settled Decimal into JSON.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

CENTS = Decimal("0.01")
ZERO = Decimal("0.00")
SPLIT_TOLERANCE = Decimal("0.10")


def to_money(value) -> Decimal:
    """Parse any numeric or string value into a 2dp Decimal, ROUND_HALF_UP."""
    return Decimal(str(value)).quantize(CENTS, rounding=ROUND_HALF_UP)


def money_sum(values: Iterable) -> Decimal:
    """Sum values as money. Empty input yields ZERO, not an error."""
    total = ZERO
    for value in values:
        total += to_money(value)
    return total.quantize(CENTS, rounding=ROUND_HALF_UP)


def as_float(amount: Decimal) -> float:
    """Convert a settled Decimal to float for JSON output only."""
    return float(amount)
