"""Value normalisation for non-identifier fields (D20, D22). A cell is passed as
(value, cell_type) from the reader, (None, None) when absent. An error cell is
missing, never text, and missing stays missing (rule 3)."""

import re
from decimal import ROUND_HALF_UP, Decimal, Inexact, localcontext

WEIGHT_STEP = Decimal("0.001")
# A plain decimal in text: ASCII digits, an optional point. No comma, exponent,
# underscore or NaN, all of which Decimal() would otherwise accept or misread.
PLAIN_DECIMAL = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")


def _number(value, cell_type) -> Decimal | None:
    """A number from a number cell or a text cell, or None if there is none.
    A float starts from its shortest decimal (repr), as D20 rounds it."""
    if cell_type == "n":
        return Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    if cell_type == "s" and PLAIN_DECIMAL.fullmatch(value.strip()):
        return Decimal(value.strip())
    return None


def normalise_weight(value, cell_type) -> Decimal | None:
    number = _number(value, cell_type)
    if number is None:
        return None  # D20: text with no number in it counts as empty
    return number.quantize(WEIGHT_STEP, rounding=ROUND_HALF_UP)


def normalise_price(price, per) -> tuple[Decimal | None, str | None]:
    """The price per one unit: the price divided by its Preiseinheit, exact.
    Returns (value, None), (None, None) when missing, or (None, rule) to reject."""
    price_value, price_type = price
    if price_type in (None, "e"):
        return None, None
    amount = _number(price_value, price_type)
    if amount is None:
        return None, "price.unreadable"
    per_value, per_type = per
    if per_type in (None, "e"):
        return None, "price.per_missing"
    quantity = _number(per_value, per_type)
    if quantity is None or quantity <= 0 or quantity != quantity.to_integral_value():
        return None, "price.per_invalid"
    with localcontext() as ctx:
        ctx.traps[Inexact] = True
        try:
            # int(): a float Preiseinheit of 1.0 would turn 1500 into 1.50E+3
            return amount / Decimal(int(quantity)), None
        except Inexact:
            return None, "price.inexact"  # D22: no rounding rule


def normalise_text(value, cell_type) -> str | None:
    if cell_type == "n":
        return repr(value) if isinstance(value, float) else str(value)
    if cell_type == "s" and value.strip():
        return value
    return None
