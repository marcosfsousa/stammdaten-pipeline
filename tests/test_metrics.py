"""Identifier exact match (D16 item 5): the share of ground-truth rows whose
identifiers come out exactly as typed. Expected values are worked out by hand."""

from decimal import Decimal

import pytest

from stammdaten.eval.metrics import (
    assignments,
    corrected_by_band,
    corrections,
    field_accuracy_by_kind,
    identifier_exact_match,
    mapping_accuracy,
    rejection_match,
    review_share,
    value_review_truth,
)
from stammdaten.mapping import Column, Constant, Missing, SameAs, SupplierMapping
from stammdaten.record import FIELDS, ArticleRecord, FieldKind, FieldValue, Source
from stammdaten.value_review import Decision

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


# --- Mapping accuracy per column (D25) ---------------------------------------

HEADERS = ("Nr", "Text", "EAN", "Preis", "PE", "Gewicht", "Notiz")


def a_mapping(**overrides):
    fields = {f: Missing() for f in FIELDS}
    fields.update(
        supplier_article_number=Column("Nr"),
        manufacturer_part_number=SameAs("supplier_article_number"),
        gtin=Column("EAN"),
        manufacturer=Constant("ACME GmbH", FieldKind.LOOKUP),
        name=Column("Text"),
        net_purchase_price=Column("Preis", per="PE"),
        weight=Column("Gewicht"),
    )
    fields.update(overrides)
    return SupplierMapping("ACME", fields, HEADERS)


def test_assignments_name_every_header_and_only_columns():
    assert assignments(a_mapping()) == {
        "Nr": frozenset({"supplier_article_number"}),
        "Text": frozenset({"name"}),
        "EAN": frozenset({"gtin"}),
        "Preis": frozenset({"net_purchase_price"}),
        "PE": frozenset({"net_purchase_price.per"}),
        "Gewicht": frozenset({"weight"}),
        "Notiz": frozenset(),  # no field: still a header the proposal can get right
    }


def test_a_header_two_fields_read_holds_both():
    both = assignments(a_mapping(gtin=Column("Nr")))
    assert both["Nr"] == frozenset({"supplier_article_number", "gtin"})
    assert both["EAN"] == frozenset()


def test_the_same_mapping_is_every_column_right():
    result = mapping_accuracy(assignments(a_mapping()), assignments(a_mapping()))
    assert (result.matched, result.total, result.rate, result.misses) == (7, 7, 1.0, [])


def test_a_field_moved_to_another_column_is_two_misses():
    proposed = assignments(a_mapping(name=Column("Notiz")))
    result = mapping_accuracy(assignments(a_mapping()), proposed)
    assert (result.matched, result.total) == (5, 7)
    assert result.misses == [("Text", "column"), ("Notiz", "column")]


def test_a_wrong_per_column_is_a_miss():
    proposed = assignments(a_mapping(net_purchase_price=Column("Preis")))
    assert mapping_accuracy(assignments(a_mapping()), proposed).misses == [("PE", "column")]


def test_a_column_left_out_is_a_miss():
    proposed = assignments(a_mapping(weight=Missing()))
    assert mapping_accuracy(assignments(a_mapping()), proposed).misses == [("Gewicht", "column")]


def test_mappings_of_different_headers_are_refused():
    other = SupplierMapping("ACME", a_mapping().fields, HEADERS + ("Extra",))
    with pytest.raises(ValueError):
        mapping_accuracy(assignments(a_mapping()), assignments(other))


def test_an_empty_mapping_truth_is_refused():
    with pytest.raises(ValueError):
        mapping_accuracy({}, {})


# --- Field accuracy per Field Kind (D25) -------------------------------------

V, R, L = FieldKind.VERBATIM, FieldKind.RULE, FieldKind.LOOKUP
SRC = Source("f.xlsx", "Sheet1", "A", 2)


def fv(value, kind):
    return FieldValue(value, SRC, kind, 1.0)


def gone():
    return FieldValue(None, SRC, V, 0.0)  # what rows.py writes for a missing value


def record(key, gtin="4045454966980", unit="Stck", weight=Decimal("0.007")):
    return ArticleRecord(
        supplier_article_number=fv(key, V),
        manufacturer_part_number=fv(key, R),
        gtin=fv(gtin, V) if gtin is not None else gone(),
        manufacturer=fv("ACME GmbH", L),
        name=fv("Klemme", V),
        net_purchase_price=fv(Decimal("1.5"), R),
        currency=fv("EUR", V),
        unit=fv(unit, V),
        weight=fv(weight, R) if weight is not None else gone(),
        weight_unit=fv("kg", R) if weight is not None else gone(),
    )


def truth_row(key, gtin="4045454966980", unit="Stck", weight="0.007", weight_unit="kg"):
    return {"supplier_article_number": key, "manufacturer_part_number": key, "gtin": gtin,
            "manufacturer": "ACME GmbH", "unit": unit, "weight": weight, "weight_unit": weight_unit}


def lines(result):
    """(matched, total) per line, for comparing with hand-worked numbers."""
    out = {kind.value: (m.matched, m.total) for kind, m in result.by_kind.items()}
    out["missing"] = (result.missing.matched, result.missing.total)
    return out


def test_every_field_right_counts_under_its_output_kind():
    result = field_accuracy_by_kind([truth_row("1-1"), truth_row("1-2")], [record("1-1"), record("1-2")])
    # Per row, the key not counted: gtin, unit (verbatim); part number, weight, weight unit (rule);
    # manufacturer (lookup).
    assert lines(result) == {"verbatim": (4, 4), "rule": (6, 6), "lookup": (2, 2), "missing": (0, 0)}
    assert (result.misses, result.no_output) == ([], [])


def test_a_weight_is_compared_as_its_string():
    truth = [truth_row("1-1", weight="1.000")]
    right = field_accuracy_by_kind(truth, [record("1-1", weight=Decimal("1.000"))])
    wrong = field_accuracy_by_kind(truth, [record("1-1", weight=Decimal("1"))])  # equal as a number
    assert right.by_kind[R].matched == 3
    assert (wrong.by_kind[R].matched, wrong.misses) == (2, [("1-1", "weight")])


@pytest.mark.parametrize("field, value", [
    ("gtin", "04045454966980"),  # a leading zero added
    ("unit", "Stk"),  # the Exporter's unit, not the record's
    ("unit", "Stck "),  # padded
])
def test_one_wrong_verbatim_value_is_a_verbatim_miss(field, value):
    result = field_accuracy_by_kind([truth_row("1-1")], [record("1-1", **{field: value})])
    assert (result.by_kind[V].matched, result.by_kind[V].total) == (1, 2)
    assert result.misses == [("1-1", field)]


def test_a_missing_value_counts_on_its_own_line_not_under_its_kind():
    result = field_accuracy_by_kind([truth_row("1-1", weight="", weight_unit="")], [record("1-1", weight=None)])
    counted = lines(result)
    assert counted["missing"] == (2, 2)  # empty truth, missing value: a match
    assert counted["rule"] == (1, 1)  # only the part number is left under rule
    assert counted["verbatim"] == (2, 2)  # the missing weight is not counted under verbatim


def test_a_missing_value_where_the_truth_has_one_is_a_miss_on_the_missing_line():
    result = field_accuracy_by_kind([truth_row("1-1")], [record("1-1", gtin=None)])
    assert (result.missing.matched, result.missing.total) == (0, 1)
    assert result.misses == [("1-1", "gtin")]


def test_an_empty_truth_where_the_record_has_a_value_is_a_miss():
    result = field_accuracy_by_kind([truth_row("1-1", gtin="")], [record("1-1")])
    assert (result.by_kind[V].matched, result.by_kind[V].total) == (1, 2)
    assert result.misses == [("1-1", "gtin")]


def test_a_row_with_no_record_counts_once_and_under_no_kind():
    result = field_accuracy_by_kind([truth_row("1-1"), truth_row("1-2")], [record("1-1")])
    assert lines(result) == {"verbatim": (2, 2), "rule": (3, 3), "lookup": (1, 1), "missing": (0, 0)}
    assert result.no_output == ["1-2"]


def test_records_not_in_the_truth_do_not_count():
    result = field_accuracy_by_kind([truth_row("1-1")], [record("1-1"), record("9-9", gtin="1")])
    assert (result.misses, result.no_output) == ([], [])


def test_only_fields_the_truth_holds_are_compared():
    truth = [{"supplier_article_number": "1-1", "gtin": "4045454966980"}]
    assert lines(field_accuracy_by_kind(truth, [record("1-1")])) == {"verbatim": (1, 1), "missing": (0, 0)}


def test_a_truth_column_that_is_not_a_field_is_refused():
    with pytest.raises(ValueError):
        field_accuracy_by_kind([{**truth_row("1-1"), "price": "1.5"}], [record("1-1")])


def test_a_key_twice_in_the_records_is_refused():
    with pytest.raises(ValueError):
        field_accuracy_by_kind([truth_row("1-1")], [record("1-1"), record("1-1")])


def test_an_empty_field_truth_is_refused():
    with pytest.raises(ValueError):
        field_accuracy_by_kind([], [record("1-1")])


# --- Share of rows sent to Value Review (D25) --------------------------------

def test_review_share_counts_rows_not_items():
    items = [("1-1", "gtin"), ("1-1", "manufacturer_part_number"), ("1-2", "gtin")]
    result = review_share(8, items)
    assert (result.matched, result.total, result.rate) == (2, 8, 0.25)


def test_no_review_items_is_zero():
    assert review_share(5, []).rate == 0.0


@pytest.mark.parametrize("rows_read, items", [
    (0, []),  # nothing read: no share to give
    (-1, []),
    (1, [("1-1", "gtin"), ("1-2", "gtin")]),  # more rows under review than read
])
def test_impossible_review_counts_are_refused(rows_read, items):
    with pytest.raises(ValueError):
        review_share(rows_read, items)


# --- Mapping Proposals corrected per Confidence band (D12, D25) --------------

def bands(result):
    return [(b.low, b.high, b.corrected, b.total, b.rate) for b in result]


def test_proposals_fall_into_the_default_bands():
    proposals = [(0.0, True), (0.49, True), (0.5, False), (0.89, True), (0.9, False), (1.0, False), (0.95, True)]
    assert bands(corrected_by_band(proposals)) == [
        (0.0, 0.5, 2, 2, 1.0),
        (0.5, 0.9, 1, 2, 0.5),
        (0.9, 1.0, 1, 3, 1 / 3),
    ]


def test_an_empty_band_has_no_rate():
    assert bands(corrected_by_band([(0.95, False)])) == [
        (0.0, 0.5, 0, 0, None), (0.5, 0.9, 0, 0, None), (0.9, 1.0, 0, 1, 0.0),
    ]


def test_bands_can_be_given():
    result = corrected_by_band([(0.3, True), (0.7, False)], edges=(0.0, 0.5, 1.0))
    assert bands(result) == [(0.0, 0.5, 1, 1, 1.0), (0.5, 1.0, 0, 1, 0.0)]


@pytest.mark.parametrize("confidence", [-0.01, 1.01, float("nan"), True, "0.5"])
def test_a_confidence_outside_0_to_1_is_refused(confidence):
    with pytest.raises((ValueError, TypeError)):
        corrected_by_band([(confidence, False)])


@pytest.mark.parametrize("edges", [(0.0, 1.0, 0.5), (0.1, 1.0), (0.0, 0.9), (0.0, 0.5, 0.5, 1.0), (0.0,)])
def test_bands_that_do_not_cover_0_to_1_in_order_are_refused(edges):
    with pytest.raises(ValueError):
        corrected_by_band([], edges=edges)


# --- Corrections per Confidence band, `none` proposals apart (D30, D32) -------

def test_none_proposals_are_counted_apart_from_the_bands():
    result = corrections([(0.95, False), (None, True), (0.3, True), (None, False), (None, True)])
    assert bands(result.bands) == [
        (0.0, 0.5, 1, 1, 1.0), (0.5, 0.9, 0, 0, None), (0.9, 1.0, 0, 1, 0.0),
    ]
    assert (result.none.matched, result.none.total, result.none.rate) == (2, 3, 2 / 3)


def test_a_confidence_of_0_is_in_the_lowest_band_not_with_none():
    # e.g. a column whose values repeat, proposed as the store key (D29 amendment)
    result = corrections([(0.0, True), (0, False)])
    assert bands(result.bands)[0] == (0.0, 0.5, 1, 2, 0.5)
    assert result.none.total == 0


def test_no_none_proposals_has_no_none_rate():
    result = corrections([(0.95, True)])
    assert (result.none.matched, result.none.total, result.none.rate) == (0, 0, None)


def test_corrections_pass_the_band_edges_on():
    result = corrections([(0.3, True), (0.7, False)], edges=(0.0, 0.5, 1.0))
    assert bands(result.bands) == [(0.0, 0.5, 1, 1, 1.0), (0.5, 1.0, 0, 1, 0.0)]


@pytest.mark.parametrize("confidence", [-0.01, float("nan"), "0.5"])
def test_corrections_refuse_a_confidence_the_bands_refuse(confidence):
    with pytest.raises((ValueError, TypeError)):
        corrections([(confidence, False)])


# --- Rejections against the expected ones (D27, D32) --------------------------

EXPECTED = [(28, "name", "name.missing"), (32, "gtin", "gtin.check_digit"),
            (47, "supplier_article_number", "identifier.number_cell")]


def test_every_expected_rejection_logged_is_all_matched():
    result = rejection_match(EXPECTED, list(reversed(EXPECTED)))
    assert (result.matched, result.total, result.rate, result.missing, result.unexpected) == (3, 3, 1.0, [], [])


def test_a_rejection_not_logged_is_missing_and_one_not_expected_is_unexpected():
    logged = [EXPECTED[0], EXPECTED[2], (50, "gtin", "gtin.check_digit")]
    result = rejection_match(EXPECTED, logged)
    assert (result.matched, result.total) == (2, 3)
    assert result.missing == [(32, "gtin", "gtin.check_digit")]
    assert result.unexpected == [(50, "gtin", "gtin.check_digit")]


@pytest.mark.parametrize("logged", [
    [(28, "name", "name.missing"), (32, "gtin", "identifier.number_cell"), EXPECTED[2]],  # other rule
    [(28, "name", "name.missing"), (32, "manufacturer_part_number", "gtin.check_digit"), EXPECTED[2]],  # other field
    [(28, "name", "name.missing"), (33, "gtin", "gtin.check_digit"), EXPECTED[2]],  # other row
])
def test_row_field_and_rule_must_all_agree(logged):
    result = rejection_match(EXPECTED, logged)
    assert (result.matched, len(result.missing), len(result.unexpected)) == (2, 1, 1)


def test_a_rejection_logged_twice_is_matched_once_and_unexpected_once():
    result = rejection_match(EXPECTED, EXPECTED + [EXPECTED[1]])
    assert (result.matched, result.missing, result.unexpected) == (3, [], [EXPECTED[1]])


def test_every_extra_logging_of_a_rejection_is_unexpected():
    result = rejection_match([EXPECTED[1]], [EXPECTED[1]] * 3)
    assert (result.matched, result.unexpected) == (1, [EXPECTED[1], EXPECTED[1]])


def test_no_expected_rejections_has_no_rate_but_names_the_unexpected():
    result = rejection_match([], [EXPECTED[0]])
    assert (result.matched, result.total, result.rate, result.unexpected) == (0, 0, None, [EXPECTED[0]])


@pytest.mark.parametrize("bad", [("28", "name", "name.missing"), (True, "name", "name.missing"),
                                 (28, "name"), (28, "name", "name.missing", "extra")])
@pytest.mark.parametrize("side", ["expected", "logged"])
def test_a_row_that_is_not_a_whole_number_is_refused(bad, side):
    # a row read from the CSV as text would never meet the event's number
    expected, logged = ([bad], []) if side == "expected" else ([], [bad])
    with pytest.raises((ValueError, TypeError)):
        rejection_match(expected, logged)


# --- What the ground truth says about each Value Review item (D31, D32) -------

RAW = 212345678909  # a GTIN-13 with its leading zero lost to a number cell
PROPOSED = "0212345678909"


def item(key="7-1", raw=RAW, proposed=PROPOSED):
    return {"supplier_article_number": key, "raw": raw, "proposed": proposed}


def test_a_proposal_the_truth_holds_is_accepted_and_not_corrected():
    result = value_review_truth([item()], {"7-1": PROPOSED})
    assert result.decisions == {"7-1": (Decision.ACCEPTED, PROPOSED)}
    assert (result.corrected.matched, result.corrected.total, result.corrected.rate) == (0, 1, 0.0)


@pytest.mark.parametrize("truth", ["212345678909", "00212345678909"])  # GTIN-12, GTIN-14
def test_another_padding_in_the_truth_is_an_edit_and_a_correction(truth):
    result = value_review_truth([item()], {"7-1": truth})
    assert result.decisions == {"7-1": (Decision.EDITED, truth)}
    assert (result.corrected.matched, result.corrected.misses) == (1, [("7-1", "edited")])


@pytest.mark.parametrize("truth", [
    None,  # the row is not in the ground truth
    "",  # the ground truth has the row with no GTIN
    "4006381333931",  # a valid GTIN, but not the source's digits: no edit can reach it (rule 1)
])
def test_a_truth_no_padding_reaches_is_a_rejection_and_a_correction(truth):
    truths = {} if truth is None else {"7-1": truth}
    result = value_review_truth([item()], truths)
    assert result.decisions == {"7-1": (Decision.REJECTED, None)}
    assert (result.corrected.matched, result.corrected.misses) == (1, [("7-1", "rejected")])


def test_the_corrected_share_counts_every_item():
    items = [item("7-1"), item("7-2"), item("7-3"), item("7-4")]
    truths = {"7-1": PROPOSED, "7-2": "212345678909", "7-4": PROPOSED}
    result = value_review_truth(items, truths)
    assert [d for d, _ in result.decisions.values()] == [
        Decision.ACCEPTED, Decision.EDITED, Decision.REJECTED, Decision.ACCEPTED]
    assert (result.corrected.matched, result.corrected.total, result.corrected.rate) == (2, 4, 0.5)


def test_no_items_has_no_corrected_rate():
    result = value_review_truth([], {"7-1": PROPOSED})
    assert (result.decisions, result.corrected.total, result.corrected.rate) == ({}, 0, None)


def test_an_item_twice_is_refused():
    with pytest.raises(ValueError):
        value_review_truth([item(), item()], {"7-1": PROPOSED})
