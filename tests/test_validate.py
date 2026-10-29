import tomllib
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from stammdaten.validate import check_gtin, check_identifier, gtin_check_digit, repair_gtin

from mess_tags import mess

LITERALS = tomllib.loads(
    (Path(__file__).parent / "fixtures" / "identifier_literals.toml").read_text(encoding="utf-8")
)["literal"]
CELL_TYPE = {"text": "s", "number": "n"}


def literal_id(lit):
    return f"{lit['supplier']}-{lit['field']}-{lit['cell']}"


# --- GTIN check digit


@pytest.mark.parametrize("body, digit", [
    ("400638133393", 1),  # GS1 example GTIN-13 4006381333931
    ("9638507", 4),  # GTIN-8 96385074
    ("03600029145", 2),  # GTIN-12 036000291452
    ("0001234560001", 2),  # GTIN-14 00012345600012
    ("200000000001", 5),  # synthetic, restricted-circulation prefix 2
    ("000000000000", 0),
])
def test_check_digit(body, digit):
    assert gtin_check_digit(body) == digit


@given(st.text(alphabet="0123456789", min_size=1, max_size=13), st.integers(0, 13))
def test_leading_zeros_never_change_the_check_digit(body, zeros):
    # D11's premise: the check digit can't confirm a restored leading zero.
    assert gtin_check_digit("0" * zeros + body) == gtin_check_digit(body)


# --- GTIN validation: returns the failing rule, or None


@pytest.mark.parametrize("value, cell_type, rule", [
    ("4006381333931", "s", None),
    ("96385074", "s", None),
    ("036000291452", "s", None),
    ("00012345600012", "s", None),
    ("2000000000015", "s", None),
    mess("gtin.check_digit", "2000000000016", "s", "gtin.check_digit"),
    ("4006381333932", "s", "gtin.check_digit"),
    ("12345678901", "s", "gtin.length"),  # 11 digits
    ("400638133393100", "s", "gtin.length"),  # 15 digits
    ("4.00638E+12", "s", "gtin.not_digits"),  # scientific notation as text
    mess("gtin.scientific_text", "2,01234E+12", "s", "gtin.not_digits"),  # as German Excel writes it
    ("4006381333931 ", "s", "gtin.not_digits"),  # verbatim: whitespace is not stripped
    ("4006-381333931", "s", "gtin.not_digits"),
    ("４００６３８１３３３９３１", "s", "gtin.not_digits"),  # full-width digits
    mess("gtin.number_cell", 4006381333931, "n", "identifier.number_cell"),  # D22: no conversion to text
    (4.006381333931e12, "n", "identifier.number_cell"),
    mess("gtin.number_cell_lost_zero", 212345678909, "n", "identifier.number_cell"),  # 0212345678909
    mess("gtin.scientific_number", 2.01234e12, "n", "identifier.number_cell"),  # digits already lost
])
def test_check_gtin(value, cell_type, rule):
    assert check_gtin(value, cell_type) == rule


# --- GTIN repair: a number cell that lost its leading zeros (D11, D31)


@pytest.mark.parametrize("value, cell_type, repaired", [
    mess("gtin.number_cell_lost_zero", 212345678909, "n", "0212345678909"),
    (36000291452, "n", "0036000291452"),  # GS1 example GTIN-12 036000291452, two zeros lost
    (96385074, "n", "0000096385074"),  # GTIN-8 as a number: padded to 13; edit picks another length
    (212345678908, "n", None),  # fails the check digit once padded
    mess("gtin.number_cell", 4006381333931, "n", None),  # 13 digits: nothing lost, D31 keeps the Rejection
    (40063813339310, "n", None),  # 14 digits
    mess("gtin.scientific_number", 2.01234e12, "n", None),  # digits already lost
    (212345678909.0, "n", None),  # a float is never repaired, even a whole one
    (0, "n", None),
    (-212345678909, "n", None),
    ("212345678909", "s", None),  # a text cell lost nothing; check_gtin decides
    (212345678909, "s", None),  # only a number cell is repaired, whatever the value's type
    ("#N/A", "e", None),
])
def test_repair_gtin(value, cell_type, repaired):
    assert repair_gtin(value, cell_type) == repaired


@given(st.text(alphabet="0123456789", min_size=11, max_size=11))
def test_repair_restores_a_gtin13_with_a_leading_zero(digits):
    gtin = "0" + digits + str(gtin_check_digit("0" + digits))
    assert repair_gtin(int(gtin), "n") == (gtin if int(gtin) > 0 else None)


@given(st.integers(min_value=-10**15, max_value=10**15))
def test_repair_only_pads(value):
    # The repair's shape: zeros in front of the source's own digits, never a new digit (rule 1).
    repaired = repair_gtin(value, "n")
    if repaired is not None:
        assert len(repaired) == 13 and int(repaired) == value
        assert repaired.lstrip("0") == str(value)
        assert check_gtin(repaired, "s") is None


@pytest.mark.parametrize("lit", [l for l in LITERALS if l["field"] == "gtin"], ids=literal_id)
def test_real_gtins(lit):
    value = lit["value"] if lit["stored_as"] == "text" else int(lit["value"])
    expected = None if lit["stored_as"] == "text" else "identifier.number_cell"
    assert check_gtin(value, CELL_TYPE[lit["stored_as"]]) == expected
    # Stored as a number or not, the real digits carry a correct check digit.
    assert gtin_check_digit(lit["value"][:-1]) == int(lit["value"][-1])


# --- part numbers and supplier article numbers: verbatim, separators untouched (D11)


@pytest.mark.parametrize("value, cell_type, rule", [
    mess("part_number.dash", "2000-115", "s", None),
    mess("part_number.dots", "3100.12.040", "s", None),
    mess("part_number.slash", "77/4K", "s", None),
    mess("part_number.space", "C 205.10.07", "s", None),
    mess("part_number.leading_zero", "0815B", "s", None),
    ("2000-2258/099-000", "s", None),
    ("A 1.2/3-4", "s", None),
    (" 12-3", "s", None),  # verbatim: whitespace is the source's, not ours to strip
    ("   ", "s", "identifier.blank"),
    ("\t", "s", "identifier.blank"),
    mess("part_number.number_cell", 10100, "n", "identifier.number_cell"),
    (134.28, "n", "identifier.number_cell"),
])
def test_check_identifier(value, cell_type, rule):
    assert check_identifier(value, cell_type) == rule


@pytest.mark.parametrize("lit", [l for l in LITERALS if l["field"] == "part_number"], ids=literal_id)
def test_real_part_numbers(lit):
    assert lit["stored_as"] == "text"
    assert check_identifier(lit["value"], "s") is None


def test_literals_are_the_committed_set():
    # D16: 6-8 literals, each with its source file and version.
    assert 6 <= len(LITERALS) <= 8
    assert {l["field"] for l in LITERALS} == {"part_number", "gtin"}
    for lit in LITERALS:
        assert lit["file"] and lit["version"] and len(lit["sha256"]) == 64
