"""Money helpers. All amounts are Decimal rupees, rounded half-up to the paisa (A14)."""
from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")


def money(value) -> Decimal:
    if isinstance(value, float):
        raise TypeError("floats are not allowed for money")
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


def percent_of(amount: Decimal, percent: int) -> Decimal:
    return money(amount * percent / Decimal(100))
