from decimal import Decimal

import pytest

from stammdaten.normalise import normalise_price, normalise_text, normalise_weight

from mess_tags import mess

# A cell is (value, cell_type) as the reader gives it; (None, None) is an absent cell.
ABSENT = (None, None)


# --- weight (D20): rounded half up to 3 decimals, from the shortest decimal


@pytest.mark.parametrize("value, cell_type, expected", [
    (0.0045, "n", "0.005"),  # stored as 0.004499…; rounding repr, not the binary value
    mess("weight.float_noise", 4.0000000000000001e-3, "n", "0.004"),
    (0.0044999, "n", "0.004"),
    (0.0005, "n", "0.001"),  # half up
    (12.3456, "n", "12.346"),
    (0.1, "n", "0.100"),
    (1, "n", "1.000"),  # an int from another file
    (1.0, "n", "1.000"),
    ("1", "s", "1.000"),  # text weights (D20)
    ("150", "s", "150.000"),
    (" 375 ", "s", "375.000"),
    ("0.0045", "s", "0.005"),
    mess("weight.text", "0.25", "s", "0.250"),
])
def test_weight(value, cell_type, expected):
    result = normalise_weight(value, cell_type)
    assert isinstance(result, Decimal)
    assert str(result) == expected  # exactly 3 decimals, no exponent


@pytest.mark.parametrize("value, cell_type", [
    mess("weight.missing", *ABSENT),
    ("#N/A", "e"),  # D22: an error cell is missing, never text
    ("abc", "s"),  # D20: text with no number in it counts as empty
    ("1,5", "s"),
    ("", "s"),
    ("NaN", "s"),
    ("Infinity", "s"),
    ("   ", "s"),
    ("1" * 26, "s"),  # beyond Decimal's precision: missing, not a crashed run
    (1e30, "n"),
])
def test_weight_missing(value, cell_type):
    assert normalise_weight(value, cell_type) is None


# --- price (D20, D22): divided by its Preiseinheit, exact or rejected
# normalise_price returns (value, rule): a Decimal or None, and the failing rule or None.


@pytest.mark.parametrize("price, per, expected", [
    ((12.34, "n"), ("100", "s"), "0.1234"),
    ((12.34, "n"), (100.0, "n"), "0.1234"),
    ((5, "n"), ("1", "s"), "5"),
    (("7.5", "s"), (1, "n"), "7.5"),
    ((0.1, "n"), ("1", "s"), "0.1"),  # from repr, not 0.1000000000000000055…
    mess("price.pack_unit", (1500, "n"), ("100", "s"), "15"),
    ((123.4, "n"), (10, "n"), "12.34"),
    ((1500, "n"), (1.0, "n"), "1500"),  # not 1.50E+3
    ((1, "n"), ("8", "s"), "0.125"),
])
def test_price(price, per, expected):
    value, rule = normalise_price(price, per)
    assert rule is None
    assert str(value) == expected  # the written form, as the Exporter will see it


@pytest.mark.parametrize("price, per", [
    mess("price.missing", ABSENT, ("100", "s")),
    (("#N/A", "e"), ("100", "s")),
    (ABSENT, ABSENT),
    (("   ", "s"), ("100", "s")),  # D22: whitespace only is missing
])
def test_price_missing_stays_missing(price, per):
    assert normalise_price(price, per) == (None, None)


@pytest.mark.parametrize("price, per, rule", [
    ((10, "n"), ("3", "s"), "price.inexact"),  # D22: no rounding rule
    ((1, "n"), (7, "n"), "price.inexact"),
    mess("price.decimal_comma", ("12,50", "s"), ("1", "s"), "price.unreadable"),
    (("NaN", "s"), ("1", "s"), "price.unreadable"),
    (("abc", "s"), ("1", "s"), "price.unreadable"),
    ((12.34, "n"), ("0", "s"), "price.per_invalid"),
    ((12.34, "n"), ("-100", "s"), "price.per_invalid"),
    ((12.34, "n"), ("100.5", "s"), "price.per_invalid"),
    ((12.34, "n"), (2.5, "n"), "price.per_invalid"),
    ((12.34, "n"), ("abc", "s"), "price.per_invalid"),
    ((12.34, "n"), ABSENT, "price.per_missing"),  # a price with no unit can't be read
    ((12.34, "n"), ("#N/A", "e"), "price.per_missing"),
    ((12.34, "n"), ("  ", "s"), "price.per_missing"),
])
def test_price_rejected(price, per, rule):
    assert normalise_price(price, per) == (None, rule)


# --- text fields (name, currency, unit): verbatim


@pytest.mark.parametrize("value, cell_type, expected", [
    ("Verbindungsklemme", "s", "Verbindungsklemme"),
    (" Klemme  2-polig ", "s", " Klemme  2-polig "),  # verbatim, not tidied
    ("Stck", "s", "Stck"),
    mess("unit.variant", "St.", "s", "St."),
    (12345, "n", "12345"),  # a number in a text field: its shortest decimal
    (1.5, "n", "1.5"),
    ("   ", "s", None),
    ("#N/A", "e", None),
    (None, None, None),
])
def test_text(value, cell_type, expected):
    assert normalise_text(value, cell_type) == expected
