"""Money helpers. Money is always Decimal; floats are rejected."""
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0.000")


def D(value) -> Decimal:
    if isinstance(value, float):
        raise TypeError("float is not allowed for money; pass str or Decimal")
    if isinstance(value, Decimal):
        return value
    if value is None or value == "":
        return Decimal("0")
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal: {value!r}") from exc


def quantum(precision: int) -> Decimal:
    return Decimal(1).scaleb(-precision)


def q(value, precision: int = 3) -> Decimal:
    """Round half-up to the currency precision (KWD = 3)."""
    return D(value).quantize(quantum(precision), rounding=ROUND_HALF_UP)


def q_up(value, precision: int = 3) -> Decimal:
    return D(value).quantize(quantum(precision), rounding=ROUND_CEILING)


def min_price_for_margin(cost, margin, precision: int = 3) -> Decimal:
    """PRI-02: price = cost / (1 - m), rounded UP to the currency precision.

    Example: cost 0.430, margin 0.30 -> 0.615 KWD.
    """
    cost, margin = D(cost), D(margin)
    if margin >= 1 or margin < 0:
        raise ValueError("margin must be in [0, 1)")
    return q_up(cost / (Decimal(1) - margin), precision)


def gross_margin(net_price, cost) -> Decimal:
    net_price, cost = D(net_price), D(cost)
    if net_price == 0:
        return Decimal("0")
    return (net_price - cost) / net_price


def markup(net_price, cost) -> Decimal:
    net_price, cost = D(net_price), D(cost)
    if cost == 0:
        return Decimal("0")
    return (net_price - cost) / cost
