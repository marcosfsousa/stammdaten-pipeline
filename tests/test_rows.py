import csv
import tomllib
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from stammdaten.mapping import Column, Constant, Missing, SameAs, SupplierMapping, UnconfirmedMapping, store_confirmed_file
from stammdaten.reader import RawCell, RawRow, read_xlsx
from stammdaten.record import FieldKind, FieldValue, PriceCells, Source
from stammdaten.rows import Held, Rejection, process_rows
from stammdaten.store import Store
from stammdaten.value_review import Decision, ValueReview

from mess_tags import mess
from test_store import Ticker

ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "wago_v0926_fixture.xlsx"
WAGO_TOML = ROOT / "src" / "stammdaten" / "suppliers" / "wago_v0926.toml"
GROUND_TRUTH = ROOT / "src" / "stammdaten" / "eval" / "ground_truth" / "wago_v0926.csv"
LITERALS = ROOT / "tests" / "fixtures" / "identifier_literals.toml"
# Real Kaiser and JUNG part numbers, each with its source file and version there (D16).
REAL_PART_NUMBERS = [l["value"] for l in tomllib.loads(LITERALS.read_text(encoding="utf-8"))["literal"]
                     if l["field"] == "part_number"]

SUPPLIER = "supplier-a"
FILE, SHEET = "list.xlsx", "Sheet1"
HEADERS = ("Nr", "Text", "EAN", "Preis", "PE", "Gewicht")
LETTERS = dict(zip(HEADERS, "ABCDEF"))


def entries(**overrides):
    base = {
        "supplier_article_number": Column("Nr"),
        "manufacturer_part_number": SameAs("supplier_article_number"),
        "gtin": Column("EAN"),
        "manufacturer": Constant("Maker GmbH", FieldKind.LOOKUP),
        "name": Column("Text"),
        "net_purchase_price": Column("Preis", per="PE"),
        "currency": Constant("EUR", FieldKind.LOOKUP),
        "unit": Missing(),
        "weight": Column("Gewicht"),
        "weight_unit": Constant("kg", FieldKind.RULE),
    }
    base.update(overrides)
    return base


def confirm(store, **overrides):
    version = store.save_mapping(SupplierMapping(supplier=SUPPLIER, fields=entries(**overrides), headers=HEADERS))
    store.confirm_mapping(SUPPLIER, version, by="Tester")


def src(header, row):
    return Source(FILE, SHEET, LETTERS[header], row)


def raw(row=2, **cells):
    """A raw row; each cell is (value, cell_type). Omitted headers are absent cells."""
    defaults = {
        "Nr": ("100-1", "s"),
        "Text": ("Synthetic terminal", "s"),
        "EAN": ("2000000000015", "s"),
        "Preis": (12.34, "n"),
        "PE": ("100", "s"),
        "Gewicht": (4.4999999999999997e-3, "n"),
    }
    defaults.update(cells)
    return RawRow(FILE, SHEET, row, {
        h: RawCell(v, t, src(h, row)) for h, (v, t) in defaults.items() if v is not None
    })


@pytest.fixture
def store():
    ticker = Ticker()
    s = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    return s


@pytest.fixture
def confirmed(store):
    confirm(store)
    store.open_batch("tester")
    return store


def events(store, stage):
    return [e.payload for e in store.stage_events() if e.stage == stage]


# --- rule 2: only a confirmed mapping reaches normalisation


def test_an_unconfirmed_mapping_never_reaches_normalisation(store):
    store.save_mapping(SupplierMapping(supplier=SUPPLIER, fields=entries(), headers=HEADERS))
    store.open_batch("tester")
    with pytest.raises(UnconfirmedMapping):
        process_rows(store, SUPPLIER, [raw()])
    assert store.get(SUPPLIER, "100-1") is None


# --- an accepted row: every field with its source, kind and confidence (rule 8)


def test_an_accepted_row_is_normalised_and_upserted(confirmed):
    result = process_rows(confirmed, SUPPLIER, [raw()])
    assert result.rejections == []
    (record,) = result.accepted
    row_src = Source(FILE, SHEET, None, 2)
    assert record.supplier_article_number == FieldValue("100-1", src("Nr", 2), FieldKind.VERBATIM, 1.0)
    assert record.manufacturer_part_number == FieldValue("100-1", src("Nr", 2), FieldKind.RULE, 1.0)
    assert record.gtin == FieldValue("2000000000015", src("EAN", 2), FieldKind.VERBATIM, 1.0)
    assert record.manufacturer == FieldValue("Maker GmbH", row_src, FieldKind.LOOKUP, 1.0)
    assert record.name == FieldValue("Synthetic terminal", src("Text", 2), FieldKind.VERBATIM, 1.0)
    assert record.net_purchase_price == FieldValue(Decimal("0.1234"), src("Preis", 2), FieldKind.RULE, 1.0,
                                                   raw=PriceCells(12.34, "100", "E"))
    assert record.currency == FieldValue("EUR", row_src, FieldKind.LOOKUP, 1.0)
    assert record.unit == FieldValue(None, row_src, FieldKind.VERBATIM, 0.0)
    assert record.weight == FieldValue(Decimal("0.005"), src("Gewicht", 2), FieldKind.RULE, 1.0)
    assert record.weight_unit == FieldValue("kg", row_src, FieldKind.RULE, 1.0)
    assert confirmed.get(SUPPLIER, "100-1") == record


@pytest.mark.parametrize("number", REAL_PART_NUMBERS + [" 12-3", "A 1.2/3-4"])
def test_part_numbers_are_copied_verbatim(confirmed, number):
    # D11: no normalisation of separators, spaces or leading zeros.
    (record,) = process_rows(confirmed, SUPPLIER, [raw(Nr=(number, "s"))]).accepted
    assert record.supplier_article_number.value == number
    assert record.manufacturer_part_number.value == number


def test_a_price_with_no_per_column_is_taken_as_it_stands(store):
    confirm(store, net_purchase_price=Column("Preis"))
    store.open_batch("tester")
    (record,) = process_rows(store, SUPPLIER, [raw()]).accepted
    assert record.net_purchase_price.value == Decimal("12.34")


# --- rule 3: missing stays missing, empty and flagged


@pytest.mark.parametrize("header, field", [
    ("EAN", "gtin"),
    ("Preis", "net_purchase_price"),
    ("Gewicht", "weight"),
])
def test_a_missing_field_stays_empty_and_flagged(confirmed, header, field):
    (record,) = process_rows(confirmed, SUPPLIER, [raw(**{header: (None, None)})]).accepted
    value = getattr(record, field)
    assert value.missing
    assert value.confidence == 0.0
    assert value.source == Source(FILE, SHEET, None, 2)


@pytest.mark.parametrize("cell", [("#N/A", "e"), ("abc", "s")])
def test_a_cell_with_no_value_is_missing_but_keeps_its_source(confirmed, cell):
    # An error cell is missing, not text; so is a text weight with no number (D20).
    (record,) = process_rows(confirmed, SUPPLIER, [raw(Gewicht=cell)]).accepted
    assert record.weight.missing
    assert record.weight.source == src("Gewicht", 2)


def test_a_number_in_a_text_field_is_derived_by_a_rule(confirmed):
    (record,) = process_rows(confirmed, SUPPLIER, [raw(Text=(12345, "n"))]).accepted
    assert record.name == FieldValue("12345", src("Text", 2), FieldKind.RULE, 1.0)


@pytest.mark.parametrize("header, field", [
    ("EAN", "gtin"),
    ("Preis", "net_purchase_price"),
    ("Gewicht", "weight"),
])
def test_a_whitespace_only_cell_is_missing_in_every_field(confirmed, header, field):
    # D22: whitespace only is missing, as in name and text fields; a missing GTIN keeps its row.
    (record,) = process_rows(confirmed, SUPPLIER, [raw(**{header: ("   ", "s")})]).accepted
    assert getattr(record, field).missing
    assert getattr(record, field).source == src(header, 2)


def test_no_weight_means_no_weight_unit(confirmed):
    # A's ground truth: weight_unit is empty when weight is.
    (record,) = process_rows(confirmed, SUPPLIER, [raw(Gewicht=(None, None))]).accepted
    assert record.weight_unit.missing


@pytest.mark.parametrize("header, field", [
    mess("gtin.missing", "EAN", "gtin"),
    mess("manufacturer_part_number.missing", "HAN", "manufacturer_part_number"),
    mess("manufacturer.missing", "Hersteller", "manufacturer"),
])
def test_a_gap_in_a_field_that_is_not_import_critical_stays_missing(store, header, field):
    # D22, rule 3: the row is accepted, and only the field whose cell is absent is empty.
    fields = entries(manufacturer_part_number=Column("HAN"), manufacturer=Column("Hersteller"))
    version = store.save_mapping(SupplierMapping(supplier=SUPPLIER, fields=fields,
                                                 headers=HEADERS + ("HAN", "Hersteller")))
    store.confirm_mapping(SUPPLIER, version, by="Tester")
    store.open_batch("tester")
    cells = dict(raw().cells)
    cells["HAN"] = RawCell("H-1", "s", Source(FILE, SHEET, "G", 2))
    cells["Hersteller"] = RawCell("Maker GmbH", "s", Source(FILE, SHEET, "H", 2))
    del cells[header]
    (record,) = process_rows(store, SUPPLIER, [RawRow(FILE, SHEET, 2, cells)]).accepted
    for f in ("gtin", "manufacturer_part_number", "manufacturer"):
        assert getattr(record, f).missing == (f == field)


def test_a_mapped_missing_manufacturer_part_number_is_flagged(store):
    confirm(store, manufacturer_part_number=Missing())
    store.open_batch("tester")
    (record,) = process_rows(store, SUPPLIER, [raw()]).accepted
    assert record.manufacturer_part_number.missing


# --- rule 4: an invalid import-critical field blocks the row, not the run


@pytest.mark.parametrize("cells, field, rule", [
    ({"Nr": (None, None)}, "supplier_article_number", "identifier.missing"),
    ({"Nr": (10100, "n")}, "supplier_article_number", "identifier.number_cell"),
    # Only a GTIN is repaired (D11, D31): padded, this would pass a GTIN check digit.
    ({"Nr": (212345678909, "n")}, "supplier_article_number", "identifier.number_cell"),
    ({"Nr": ("   ", "s")}, "supplier_article_number", "identifier.missing"),  # D22: blank is missing
    ({"Nr": ("#N/A", "e")}, "supplier_article_number", "identifier.missing"),
    ({"EAN": ("2000000000016", "s")}, "gtin", "gtin.check_digit"),
    ({"EAN": (4006381333931, "n")}, "gtin", "identifier.number_cell"),  # 13 digits: no repair (D31)
    ({"EAN": (2.01234e12, "n")}, "gtin", "identifier.number_cell"),  # scientific: digits lost (D11)
    ({"EAN": (212345678908, "n")}, "gtin", "identifier.number_cell"),  # fails the check digit once padded
    mess("name.missing", {"Text": (None, None)}, "name", "name.missing"),
    ({"Text": ("#N/A", "e")}, "name", "name.missing"),
    ({"Preis": ("12,50", "s")}, "net_purchase_price", "price.unreadable"),
    ({"PE": ("3", "s")}, "net_purchase_price", "price.inexact"),
    ({"PE": (None, None)}, "net_purchase_price", "price.per_missing"),
])
def test_an_invalid_row_is_rejected_and_logged(confirmed, cells, field, rule):
    bad = raw(row=3, **cells)
    good = raw(row=4, Nr=("100-2", "s"))
    result = process_rows(confirmed, SUPPLIER, [bad, good])

    assert [r.supplier_article_number.value for r in result.accepted] == ["100-2"]
    assert confirmed.get(SUPPLIER, "100-2") is not None
    (rejection,) = result.rejections
    assert (rejection.row, rejection.field, rejection.rule) == (3, field, rule)
    (event,) = events(confirmed, "reject")
    assert event["file"] == FILE and event["sheet"] == SHEET
    assert (event["row"], event["field"], event["rule"]) == (3, field, rule)


def test_a_rejected_row_is_never_upserted(confirmed):
    process_rows(confirmed, SUPPLIER, [raw(EAN=("2000000000016", "s"))])
    assert confirmed.get(SUPPLIER, "100-1") is None
    assert confirmed.provenance() == []


def test_every_failing_field_is_logged(confirmed):
    result = process_rows(confirmed, SUPPLIER, [raw(EAN=("123", "s"), Text=(None, None))])
    assert [(r.field, r.rule) for r in result.rejections] == [("gtin", "gtin.length"), ("name", "name.missing")]
    assert len(events(confirmed, "reject")) == 2


def test_a_rejection_logs_the_raw_value_and_its_cell(confirmed):
    (rejection,) = process_rows(confirmed, SUPPLIER, [raw(EAN=("2000000000016", "s"))]).rejections
    assert rejection == Rejection(FILE, SHEET, 2, "gtin", "gtin.check_digit", "C", "2000000000016")
    (event,) = events(confirmed, "reject")
    assert event == {"file": FILE, "sheet": SHEET, "row": 2, "field": "gtin",
                     "rule": "gtin.check_digit", "column": "C", "value": "2000000000016"}


@pytest.mark.parametrize("pe, column, value", [
    (("abc", "s"), "E", "abc"),
    (("0", "s"), "E", "0"),
    ((None, None), None, None),  # absent: no cell to point at
])
def test_a_bad_preiseinheit_is_logged_against_its_own_cell(confirmed, pe, column, value):
    (rejection,) = process_rows(confirmed, SUPPLIER, [raw(PE=pe)]).rejections
    assert (rejection.field, rejection.column, rejection.value) == ("net_purchase_price", column, value)


def test_a_duplicate_article_number_rejects_every_occurrence(confirmed):
    rows = [raw(row=2), raw(row=3, Nr=("100-2", "s")), raw(row=4)]
    result = process_rows(confirmed, SUPPLIER, rows)
    assert [r.supplier_article_number.value for r in result.accepted] == ["100-2"]
    assert [(r.row, r.rule) for r in result.rejections] == [(2, "identifier.duplicate"), (4, "identifier.duplicate")]
    assert confirmed.get(SUPPLIER, "100-1") is None


def test_the_run_logs_its_counts(confirmed):
    # Row 3 fails two fields: it is one rejected row, logged twice.
    rows = [raw(row=2), raw(row=3, Nr=("100-2", "s"), Text=(None, None), EAN=("1", "s")),
            raw(row=4, Nr=("100-3", "s"))]
    process_rows(confirmed, SUPPLIER, rows)
    assert len(events(confirmed, "reject")) == 2
    assert events(confirmed, "normalise") == [{"supplier": SUPPLIER, "rows": 3, "accepted": 2, "rejected": 1,
                                               "held": 0}]


# --- Value Review: a GTIN that lost its leading zeros (D10, D11, D31)

LOST_ZERO = (212345678909, "n")  # 0212345678909 as a number cell holds it


def decide(store, decision, value, nr="100-1", raw=212345678909):
    store.save_value_review(ValueReview(SUPPLIER, nr, "EAN", raw, "0212345678909", decision, value,
                                        decided_by="Tester", pending_batch="run-0"))


def test_a_repaired_gtin_holds_its_row_for_value_review(confirmed):
    rows = [raw(row=2), raw(row=3, Nr=("100-2", "s"), EAN=LOST_ZERO),
            raw(row=4, Nr=("100-3", "s"))]
    result = process_rows(confirmed, SUPPLIER, rows)

    assert [r.supplier_article_number.value for r in result.accepted] == ["100-1", "100-3"]
    assert result.rejections == []
    assert result.held == [Held(FILE, SHEET, 3, "100-2", "EAN", "C", 212345678909, "0212345678909")]
    assert confirmed.get(SUPPLIER, "100-2") is None  # a held row doesn't reach the store or the export
    assert events(confirmed, "value_review_pending") == [{
        "file": FILE, "sheet": SHEET, "row": 3, "supplier": SUPPLIER, "supplier_article_number": "100-2",
        "header": "EAN", "column": "C", "raw": 212345678909, "proposed": "0212345678909",
    }]
    assert events(confirmed, "reject") == []
    assert events(confirmed, "normalise") == [{"supplier": SUPPLIER, "rows": 3, "accepted": 2, "rejected": 0,
                                               "held": 1}]


@pytest.mark.parametrize("decision, value", [
    (Decision.ACCEPTED, "0212345678909"),
    (Decision.EDITED, "00212345678909"),
])
def test_a_stored_decision_gives_the_record_its_gtin(confirmed, decision, value):
    decide(confirmed, decision, value)
    result = process_rows(confirmed, SUPPLIER, [raw(EAN=LOST_ZERO)])

    assert result.held == [] and result.rejections == []
    (record,) = result.accepted
    assert record.gtin == FieldValue(value, src("EAN", 2), FieldKind.RULE, 1.0, raw=212345678909)
    assert confirmed.get(SUPPLIER, "100-1") == record
    assert events(confirmed, "value_review_pending") == []


def test_a_rejected_repair_rejects_the_row(confirmed):
    decide(confirmed, Decision.REJECTED, None)
    result = process_rows(confirmed, SUPPLIER, [raw(EAN=LOST_ZERO)])

    assert result.accepted == [] and result.held == []
    assert result.rejections == [Rejection(FILE, SHEET, 2, "gtin", "gtin.review_rejected", "C", 212345678909)]
    assert confirmed.get(SUPPLIER, "100-1") is None
    assert events(confirmed, "normalise") == [{"supplier": SUPPLIER, "rows": 1, "accepted": 0,
                                               "rejected": 1, "held": 0}]


@pytest.mark.parametrize("nr, raw_value", [
    ("100-2", 212345678909),  # another article
    ("100-1", 36000291452),  # the cell changed: asked again (D31)
])
def test_a_decision_applies_only_to_its_own_cell(confirmed, nr, raw_value):
    decide(confirmed, Decision.ACCEPTED, "0212345678909")
    result = process_rows(confirmed, SUPPLIER, [raw(Nr=(nr, "s"), EAN=(raw_value, "n"))])

    assert result.accepted == []
    assert [h.raw for h in result.held] == [raw_value]


def test_a_row_rejected_for_another_field_makes_no_review_item(confirmed):
    result = process_rows(confirmed, SUPPLIER, [raw(EAN=LOST_ZERO, Text=(None, None))])

    assert [(r.field, r.rule) for r in result.rejections] == [("name", "name.missing")]
    assert result.held == []
    assert events(confirmed, "value_review_pending") == []


# --- Supplier A end to end on the fixture: reader, A's confirmed mapping, normalisation


def test_wago_fixture_through_a_confirmed_mapping(store):
    store_confirmed_file(store, WAGO_TOML)
    store.open_batch("tester")
    rows = read_xlsx(FIXTURE, store)
    result = process_rows(store, "WAGO", rows)
    with GROUND_TRUTH.open(encoding="utf-8", newline="") as f:
        truth = list(csv.DictReader(f))

    # Fixture row 10 (ground-truth row 9) has no German name, so it is rejected.
    assert [(r.row, r.field, r.rule) for r in result.rejections] == [(10, "name", "name.missing")]
    assert len(result.accepted) == len(truth) - 1
    for record, t in zip(result.accepted, truth[:8] + truth[9:]):
        assert record.supplier_article_number.value == t["supplier_article_number"]
        assert record.manufacturer_part_number.value == t["manufacturer_part_number"]
        assert record.gtin.value == t["gtin"]
        assert record.manufacturer.value == t["manufacturer"]
        assert record.unit.value == t["unit"]

    by_row = {r.supplier_article_number.source.row: r for r in result.accepted}
    # Synthetic values, worked out by hand from build_wago_fixture.py:
    assert str(by_row[4].weight.value) == "0.005"  # 4.4999999999999997E-3 (D20)
    assert by_row[6].weight.missing and by_row[6].weight_unit.missing
    assert str(by_row[8].weight.value) == "1.000"  # text "1"
    assert by_row[4].net_purchase_price.value == Decimal("0.3193")  # 31.93 per 100
    assert by_row[6].net_purchase_price.value == Decimal("46.55")  # 46.55 per 1


# --- #66: the raw cells behind a price, and the keys a batch accepted


@pytest.mark.parametrize("preis, pe, cells", [
    ((12.34, "n"), ("100", "s"), PriceCells(12.34, "100", "E")),
    (("12.34", "s"), (100, "n"), PriceCells("12.34", 100, "E")),
    ((1234, "n"), (100.0, "n"), PriceCells(1234, 100.0, "E")),
])
def test_a_price_keeps_its_price_and_preiseinheit_cells(confirmed, preis, pe, cells):
    (record,) = process_rows(confirmed, SUPPLIER, [raw(Preis=preis, PE=pe)]).accepted
    assert record.net_purchase_price.raw == cells
    assert confirmed.get(SUPPLIER, "100-1").net_purchase_price.raw == cells


def test_a_price_with_no_per_column_keeps_no_preiseinheit(store):
    confirm(store, net_purchase_price=Column("Preis"))
    store.open_batch("tester")
    (record,) = process_rows(store, SUPPLIER, [raw()]).accepted
    assert record.net_purchase_price.raw == PriceCells(12.34, None, None)


def test_a_missing_price_keeps_no_cells(confirmed):
    (record,) = process_rows(confirmed, SUPPLIER, [raw(Preis=(None, None))]).accepted
    assert record.net_purchase_price.value is None and record.net_purchase_price.raw is None


def test_the_batch_stores_only_the_rows_it_accepted(confirmed):
    batch = confirmed.batch_id
    process_rows(confirmed, SUPPLIER, [
        raw(2, Nr=("100-1", "s")),
        raw(3, Nr=("100-2", "s"), Text=(None, None)),  # name.missing: rejected
        raw(4, Nr=("100-3", "s"), EAN=LOST_ZERO),  # held for Value Review
        raw(5, Nr=("100-4", "s")),
    ])
    assert confirmed.accepted_keys(batch, SUPPLIER) == ["100-1", "100-4"]


def test_a_field_copied_from_the_price_keeps_no_price_cells(store):
    # A mapping may set a later field same_as the price; its cells belong to the price alone.
    confirm(store, weight=SameAs("net_purchase_price"), weight_unit=Constant("kg", FieldKind.RULE))
    store.open_batch("tester")
    (record,) = process_rows(store, SUPPLIER, [raw()]).accepted
    assert record.weight.value == Decimal("0.1234") and record.weight.raw is None
    assert record.net_purchase_price.raw == PriceCells(12.34, "100", "E")
