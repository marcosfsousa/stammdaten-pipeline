"""Identifier checks (rule 1, D11, D22). Identifiers are checked as the source
holds them, never converted or trimmed; a check returns the failing rule, or
None when the value passes."""

import re

GTIN_LENGTHS = (8, 12, 13, 14)
DIGITS = re.compile(r"[0-9]+")  # ASCII only: str.isdigit() also passes full-width digits


def gtin_check_digit(body: str) -> int:
    """GS1 check digit for the digits before it: weights 3, 1, 3, … from the right."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10


def check_identifier(value, cell_type: str) -> str | None:
    if cell_type == "n":
        return "identifier.number_cell"  # D22: turning a number into text is not a copy
    if not isinstance(value, str) or not value.strip():
        return "identifier.blank"
    return None


def check_gtin(value, cell_type: str) -> str | None:
    rule = check_identifier(value, cell_type)
    if rule is not None:
        return rule
    if not DIGITS.fullmatch(value):
        return "gtin.not_digits"
    if len(value) not in GTIN_LENGTHS:
        return "gtin.length"
    if gtin_check_digit(value[:-1]) != int(value[-1]):
        return "gtin.check_digit"
    return None
