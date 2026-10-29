from dataclasses import fields, replace
from decimal import Decimal

import pytest

from stammdaten.record import FIELDS, ArticleRecord, FieldKind, FieldValue, Source

SRC = Source(file="prices.xlsx", sheet="Sheet1", column="EAN", row=7)


def fv(value, kind=FieldKind.VERBATIM, confidence=1.0):
    return FieldValue(value=value, source=SRC, kind=kind, confidence=confidence)


def make_record(**overrides):
    values = {
        "supplier_article_number": fv("A-1001"),
        "manufacturer_part_number": fv("MPN-1001"),
        "gtin": fv("02000000000008"),
        "manufacturer": fv("Example GmbH"),
        "name": fv("Test article"),
        "net_purchase_price": fv(Decimal("12.34")),
        "currency": fv("EUR"),
        "unit": fv("Stk"),
        "weight": fv(Decimal("0.005")),
        "weight_unit": fv("kg"),
    }
    values.update(overrides)
    return ArticleRecord(**values)


def test_field_kinds_are_the_four_from_rule_8():
    assert {k.value for k in FieldKind} == {"verbatim", "rule", "lookup", "model"}


@pytest.mark.parametrize("confidence", [-0.01, 1.01, float("nan")])
def test_confidence_outside_unit_interval_is_rejected(confidence):
    with pytest.raises(ValueError):
        fv("x", confidence=confidence)


@pytest.mark.parametrize("confidence", [None, True, "1.0"])
def test_confidence_must_be_a_number(confidence):
    with pytest.raises(TypeError):
        fv("x", confidence=confidence)


def test_kind_must_be_a_field_kind():
    with pytest.raises(TypeError):
        fv("x", kind="verbatim")


def test_float_values_are_rejected():
    # Floats carry binary noise into prices and weights; Decimal or str only.
    with pytest.raises(TypeError):
        fv(0.005)


def test_missing_value_stays_none_and_is_flagged():
    value = fv(None)
    assert value.value is None
    assert value.missing


def test_identifier_keeps_leading_zero():
    record = make_record(gtin=fv("02000000000008"))
    assert record.gtin.value == "02000000000008"


@pytest.mark.parametrize("field", [
    "supplier_article_number", "manufacturer_part_number", "gtin",
])
def test_identifiers_must_be_strings(field):
    # Rule 1: a numeric identifier has already lost its leading zeros.
    with pytest.raises(TypeError):
        make_record(**{field: fv(Decimal("2000000000008"))})


@pytest.mark.parametrize("field", ["net_purchase_price", "weight"])
def test_numeric_fields_must_be_decimal(field):
    with pytest.raises(TypeError):
        make_record(**{field: fv("12,34")})


def test_every_field_carries_rule_8_metadata():
    with pytest.raises(TypeError):
        make_record(name="Test article")


def test_record_fields_are_exactly_the_d8_fields():
    # Format-neutral: a target-format column added to the record fails here.
    assert FIELDS == (
        "supplier_article_number",
        "manufacturer_part_number",
        "gtin",
        "manufacturer",
        "name",
        "net_purchase_price",
        "currency",
        "unit",
        "weight",
        "weight_unit",
    )
    assert tuple(f.name for f in fields(ArticleRecord)) == FIELDS


def test_record_is_immutable():
    record = make_record()
    with pytest.raises(AttributeError):
        record.name = fv("other")
    assert replace(record, name=fv("other")).name.value == "other"


@pytest.mark.parametrize("value", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_non_finite_decimals_are_rejected(value):
    with pytest.raises(ValueError):
        fv(Decimal(value))


# --- the raw value of a repaired identifier (D31)


def test_raw_is_absent_unless_set():
    assert fv("x").raw is None


@pytest.mark.parametrize("raw", [212345678909, "2,01234E+12", 2.01234e12])
def test_raw_keeps_the_source_cell_as_it_was_read(raw):
    assert FieldValue("0212345678909", SRC, FieldKind.RULE, 1.0, raw=raw).raw == raw


@pytest.mark.parametrize("raw", [True, [1], b"1"])
def test_raw_must_be_a_cell_value(raw):
    with pytest.raises(TypeError):
        FieldValue("0212345678909", SRC, FieldKind.RULE, 1.0, raw=raw)


def test_a_missing_value_has_no_raw():
    # Missing stays missing (rule 3): a raw value with no value would be a repair that produced nothing.
    with pytest.raises(ValueError):
        FieldValue(None, SRC, FieldKind.RULE, 0.0, raw=212345678909)
