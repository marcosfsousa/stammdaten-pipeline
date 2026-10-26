"""Identifier exact match (D16 item 5): the share of ground-truth rows whose
identifiers come out exactly as typed. Expected values are worked out by hand."""

import pytest

from stammdaten.eval.metrics import identifier_exact_match

TRUTH = [
    {"supplier_article_number": "100-1", "manufacturer_part_number": "100-1", "gtin": "4045454966980"},
    {"supplier_article_number": "100-2", "manufacturer_part_number": "100-2", "gtin": ""},
    {"supplier_article_number": "100-3", "manufacturer_part_number": "100-3", "gtin": "04055143267755"},
    {"supplier_article_number": "100-4", "manufacturer_part_number": "100-4", "gtin": "20000004"},
]


def test_every_identifier_as_typed_is_100_percent():
    result = identifier_exact_match(TRUTH, [dict(t) for t in TRUTH])
    assert (result.matched, result.total, result.rate, result.misses) == (4, 4, 1.0, [])


def test_extra_output_rows_do_not_count():
    extra = {"supplier_article_number": "999", "manufacturer_part_number": "", "gtin": ""}
    assert identifier_exact_match(TRUTH, [dict(t) for t in TRUTH] + [extra]).rate == 1.0


def test_order_of_the_output_does_not_count():
    assert identifier_exact_match(TRUTH, [dict(t) for t in reversed(TRUTH)]).rate == 1.0


@pytest.mark.parametrize("key, field, value", [
    ("100-1", "gtin", "4045454966981"),  # one digit off
    ("100-3", "gtin", "4055143267755"),  # leading zero lost
    ("100-2", "gtin", "0"),  # a value where the truth is empty
    ("100-4", "gtin", ""),  # empty where the truth has one
    ("100-1", "manufacturer_part_number", "100-1 "),  # padded
    ("100-2", "manufacturer_part_number", "100-2".replace("-", "‐")),  # a different hyphen
])
def test_one_changed_identifier_is_a_miss(key, field, value):
    output = [dict(t) for t in TRUTH]
    next(o for o in output if o["supplier_article_number"] == key)[field] = value

    result = identifier_exact_match(TRUTH, output)
    assert (result.matched, result.rate) == (3, 0.75)
    assert result.misses == [(key, field)]


def test_a_row_missing_from_the_output_is_a_miss():
    result = identifier_exact_match(TRUTH, [dict(t) for t in TRUTH[1:]])
    assert (result.matched, result.rate, result.misses) == (3, 0.75, [("100-1", "row.missing")])


def test_a_row_whose_supplier_article_number_changed_is_a_miss():
    output = [dict(t) for t in TRUTH]
    output[0]["supplier_article_number"] = "100-1A"
    assert identifier_exact_match(TRUTH, output).misses == [("100-1", "row.missing")]


def test_a_key_twice_in_the_output_is_a_miss():
    output = [dict(t) for t in TRUTH] + [dict(TRUTH[0])]
    assert identifier_exact_match(TRUTH, output).misses == [("100-1", "row.duplicate")]


def test_an_empty_ground_truth_is_refused():
    with pytest.raises(ValueError):
        identifier_exact_match([], [dict(t) for t in TRUTH])
