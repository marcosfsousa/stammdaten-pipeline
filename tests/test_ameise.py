import csv
import hashlib
import sqlite3
import tempfile
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from stammdaten.ameise import check_ameise_file, export_ameise
from stammdaten.record import ArticleRecord, FieldKind, FieldValue, Source
from stammdaten.store import Store

from test_store import Ticker

GOLDEN = Path(__file__).parent / "fixtures" / "ameise_golden.csv"
SUPPLIER = "supplier-a"
FILE, SHEET = "list.xlsx", "Sheet1"
COLUMNS = {
    "supplier_article_number": "A", "manufacturer_part_number": "A", "gtin": "C", "manufacturer": None,
    "name": "B", "net_purchase_price": "D", "currency": None, "unit": "E", "weight": "F", "weight_unit": None,
}


def record(row, **values):
    """A synthetic Article Record read from `row`; a value of None is missing."""
    defaults = {
        "manufacturer": "Maker GmbH",
        "currency": "EUR",
        "unit": "Stck",
        "weight_unit": "kg",
    }
    defaults.update(values)
    return ArticleRecord(**{
        field: FieldValue(
            defaults.get(field),
            Source(FILE, SHEET, COLUMNS[field], row),
            FieldKind.VERBATIM,
            0.0 if defaults.get(field) is None else 1.0,
        )
        for field in COLUMNS
    })


# Names around Wawi's limit of 255 characters (D23 amendment of 11.11.2026),
# typed as literals: 256 characters, then 255, which differ in `105`/`85`.
NAME_256 = ("Mehrleiter-Durchgangsklemme für Tragschiene TS 35, Querschnitt 0,5 bis 4 mm², Nennstrom 32 A, "
            "Nennspannung 800 V, mit Hebelbetätigung, Prüfabgriff und Beschriftungsfeld, Gehäuse aus Polyamid, "
            "Umgebungstemperatur -60 bis +105 °C, Verpackungseinheit 50 Stück")
NAME_255 = ("Mehrleiter-Durchgangsklemme für Tragschiene TS 35, Querschnitt 0,5 bis 4 mm², Nennstrom 32 A, "
            "Nennspannung 800 V, mit Hebelbetätigung, Prüfabgriff und Beschriftungsfeld, Gehäuse aus Polyamid, "
            "Umgebungstemperatur -60 bis +85 °C, Verpackungseinheit 50 Stück")
# 255 code points, 256 UTF-16 code units: the Exporter counts code points (D23).
NAME_255_EMOJI = NAME_255[:-1] + "\U0001F4E6"

# The records behind tests/fixtures/ameise_golden.csv. The golden file was
# written by hand from D23 and docs/ameise-format.md, never from Exporter output.
WRITTEN = [
    record(2, supplier_article_number="100-1", manufacturer_part_number="100-1", gtin="2000000000015",
           name="Klemme für Hutschiene, Größe 2", net_purchase_price=Decimal("0.1234"),
           weight=Decimal("0.004")),
    record(3, supplier_article_number="100-2", manufacturer_part_number=None, gtin=None,
           name='Abzweigdose; grau "IP55"', net_purchase_price=Decimal("12.5"), weight=Decimal("1.250")),
    record(4, supplier_article_number="100-3", manufacturer_part_number="100-3", gtin="012345678905",
           name="Kabel 3x1,5 mm²", net_purchase_price=Decimal("5E-7"), unit="m",
           weight=None, weight_unit=None),
    record(5, supplier_article_number="100-4", manufacturer_part_number="100-4", gtin="20000004",
           manufacturer=None, name="Verbindungsklemme", net_purchase_price=Decimal("1E+16"), unit="Stk",
           weight=Decimal("150.000")),
    # No price, so its currency doesn't matter (D23).
    record(6, supplier_article_number="100-5", manufacturer_part_number="100-5", gtin="02000000000008",
           name="Prüfadapter", net_purchase_price=None, currency="CHF", unit=None, weight=Decimal("0.250")),
    record(7, supplier_article_number="100-6", manufacturer_part_number="100-6", gtin=None,
           name="Endplatte", net_purchase_price=Decimal("-0.00"), weight=Decimal("2.000")),
    # Written in full; Wawi cuts it to 255 characters (D23 amendment of 11.11.2026).
    record(12, supplier_article_number="100-6A", manufacturer_part_number="100-6A", gtin=None,
           name=NAME_256, net_purchase_price=Decimal("1"), weight=Decimal("1.000")),
    # D34: weights converted to kg through a table, case-insensitive and exact;
    # the sales unit ST is written as Stk. The record keeps the source's values.
    record(11, supplier_article_number="100-9A", name="Gramm", net_purchase_price=Decimal("3"),
           weight=Decimal("4.000"), weight_unit="g"),
    record(13, supplier_article_number="100-9B", name="Kilogramm groß", net_purchase_price=Decimal("3"),
           unit="ST", weight=Decimal("1.250"), weight_unit="KG"),
    record(14, supplier_article_number="100-9C", name="Gramm groß", net_purchase_price=Decimal("3"),
           weight=Decimal("12.500"), weight_unit="G"),
]
REJECTED = [
    record(8, supplier_article_number="100-7", name="Negativ", net_purchase_price=Decimal("-1.5"),
           weight=Decimal("1.000")),
    record(9, supplier_article_number="100-8", name="Franken", net_purchase_price=Decimal("3"),
           currency="CHF", weight=Decimal("1.000")),
    record(10, supplier_article_number="100-9", name="Ohne Währung", net_purchase_price=Decimal("3"),
           currency=None, weight=Decimal("1.000")),
    # A weight unit not in the table stays a Rejection (D34).
    record(15, supplier_article_number="100-9D", name="Pfund", net_purchase_price=Decimal("3"),
           weight=Decimal("1.000"), weight_unit="lb"),
]


@pytest.fixture
def store():
    ticker = Ticker()
    s = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    s.open_batch(started_by="marcos")
    for r in WRITTEN + REJECTED:
        s.upsert(SUPPLIER, r)
    s.upsert("supplier-b", record(2, supplier_article_number="200-1", name="Andere", weight=None))
    return s


def events(store, stage):
    return [e.payload for e in store.stage_events() if e.stage == stage]


# --- criterion 2: output for known records matches the golden file


def test_export_matches_the_golden_file_byte_for_byte(store, tmp_path):
    out = tmp_path / "ameise.csv"
    export_ameise(store, SUPPLIER, out)

    assert out.read_bytes() == GOLDEN.read_bytes()


def test_golden_file_passes_export_validation():
    assert check_ameise_file(GOLDEN) == []


def test_export_never_changes_a_record(store, tmp_path):
    before = store.records(SUPPLIER)
    export_ameise(store, SUPPLIER, tmp_path / "ameise.csv")

    assert store.records(SUPPLIER) == before
    assert store.get(SUPPLIER, "100-1").unit.value == "Stck"  # D20: the record keeps Stck
    # D34: the record keeps the source's units; only the file holds kg and Stk.
    assert store.get(SUPPLIER, "100-9B").unit.value == "ST"
    assert store.get(SUPPLIER, "100-9B").weight_unit.value == "KG"
    assert store.get(SUPPLIER, "100-9C").weight.value == Decimal("12.500")


# --- criterion 4: the file's hash is logged under the batch ID


def test_export_event_records_the_file_hash_and_counts(store, tmp_path):
    out = tmp_path / "ameise.csv"
    export_ameise(store, SUPPLIER, out)

    # The hash is taken from the golden file, not from anything the Exporter produced.
    assert events(store, "export") == [{
        "supplier": SUPPLIER,
        "file": str(out),
        "sha256": hashlib.sha256(GOLDEN.read_bytes()).hexdigest(),
        "currency": "EUR",
        "rows_written": 10,
        "rows_rejected": 4,
        "weight_empty": 1,
        "price_empty": 1,
        "name_cut": 1,
        "units_as_they_stand": {"m": 1},
    }]
    assert [e.batch_id for e in store.stage_events() if e.stage == "export"] == ["batch-1"]


# --- D24: a run exports only the records it accepted


def test_keys_limit_the_export_to_those_records(store, tmp_path):
    out = tmp_path / "ameise.csv"
    export_ameise(store, SUPPLIER, out, keys={"100-2", "100-4", "100-7"})

    golden = GOLDEN.read_bytes().split(b"\r\n")
    assert out.read_bytes() == b"\r\n".join([golden[0], golden[2], golden[4], b""])
    [export] = events(store, "export")
    assert (export["rows_written"], export["rows_rejected"]) == (2, 1)
    assert [e["supplier_article_number"] for e in events(store, "export_reject")] == ["100-7"]


def test_a_key_not_in_the_store_is_refused_and_writes_no_file(store, tmp_path):
    out = tmp_path / "ameise.csv"
    with pytest.raises(KeyError):
        export_ameise(store, SUPPLIER, out, keys={"100-1", "100-99"})
    assert not out.exists()
    assert events(store, "export") == []


def test_export_outside_an_open_batch_writes_no_file(store, tmp_path):
    store.close_batch()
    out = tmp_path / "ameise.csv"
    with pytest.raises(RuntimeError):
        export_ameise(store, SUPPLIER, out)
    assert not out.exists()


# --- D23: Rejections at export and the empty-cell warnings


def test_each_rejection_at_export_is_logged_with_its_field_source(store, tmp_path):
    export_ameise(store, SUPPLIER, tmp_path / "ameise.csv")

    assert events(store, "export_reject") == [
        {"supplier_article_number": "100-7", "file": FILE, "sheet": SHEET, "row": 8,
         "field": "net_purchase_price", "rule": "price.negative", "column": "D", "value": "-1.5"},
        {"supplier_article_number": "100-8", "file": FILE, "sheet": SHEET, "row": 9,
         "field": "currency", "rule": "currency.mismatch", "column": None, "value": "CHF"},
        {"supplier_article_number": "100-9", "file": FILE, "sheet": SHEET, "row": 10,
         "field": "currency", "rule": "currency.mismatch", "column": None, "value": None},
        {"supplier_article_number": "100-9D", "file": FILE, "sheet": SHEET, "row": 15,
         "field": "weight_unit", "rule": "weight.unit", "column": None, "value": "lb"},
    ]


def test_a_record_failing_two_rules_logs_both(tmp_path):
    ticker = Ticker()
    store = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, record(2, supplier_article_number="1", name="x", net_purchase_price=Decimal("-1"),
                                  weight=Decimal("1.000"), weight_unit="lb"))
    export_ameise(store, SUPPLIER, tmp_path / "ameise.csv")

    assert [e["rule"] for e in events(store, "export_reject")] == ["price.negative", "weight.unit"]
    assert events(store, "export")[0]["rows_rejected"] == 1


def test_a_weight_without_its_unit_is_rejected(tmp_path):
    ticker = Ticker()
    store = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, record(2, supplier_article_number="1", name="x", net_purchase_price=None,
                                  weight=Decimal("1.000"), weight_unit=None))
    export_ameise(store, SUPPLIER, tmp_path / "ameise.csv")

    assert [e["rule"] for e in events(store, "export_reject")] == ["weight.unit"]


def export_one(path, **values):
    """Export one record; returns the store, so its events can be read."""
    ticker = Ticker()
    store = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, record(2, **{"supplier_article_number": "1", "name": "x",
                                        "net_purchase_price": None, "weight": None, **values}))
    export_ameise(store, SUPPLIER, path)
    return store


@pytest.mark.parametrize("values, field, rule", [
    ({"weight": Decimal("-1.000")}, "weight", "weight.negative"),  # #32 review
    ({"name": None}, "name", "name.missing"),
    ({"name": "   "}, "name", "name.missing"),
    ({"gtin": "2000000000016"}, "gtin", "gtin.check_digit"),
    ({"gtin": "123"}, "gtin", "gtin.length"),
    ({"gtin": "20000004 "}, "gtin", "gtin.not_digits"),
])
def test_a_record_the_validation_would_refuse_is_rejected_at_export(tmp_path, values, field, rule):
    """Shape of the #32 finding: the Exporter must never write a row its own
    export validation rejects. The store holds records process_rows never saw."""
    out = tmp_path / "ameise.csv"
    store = export_one(out, **values)

    assert [(e["field"], e["rule"]) for e in events(store, "export_reject")] == [(field, rule)]
    assert out.read_bytes() == GOLDEN.read_bytes().split(b"\r\n")[0] + b"\r\n"


def test_a_negative_zero_weight_is_written_as_zero(tmp_path):
    out = tmp_path / "ameise.csv"
    store = export_one(out, weight=Decimal("-0.000"))

    assert events(store, "export_reject") == []
    assert out.read_text(encoding="utf-8").splitlines()[1].endswith(";0,000")


# --- D34: the weight and sales unit tables


@pytest.mark.parametrize("unit, weight, cell", [
    ("kg", "1.250", "1,250"),
    ("KG", "1.250", "1,250"),
    ("Kg", "1.250", "1,250"),
    ("kG", "1.250", "1,250"),
    ("g", "4.000", "0,004000"),
    ("G", "12.500", "0,012500"),
    ("g", "1500.000", "1,500000"),
    ("g", "0.001", "0,000001"),
    ("g", "-0.000", "0,000000"),
    ("g", "150", "0,150"),
    # More digits than Decimal's default precision of 28: converted exactly, never rounded.
    ("g", "1234567890123456789012345678901.234", "1234567890123456789012345678,901234"),
    ("kg", "1234567890123456789012345678901.234", "1234567890123456789012345678901,234"),
])
def test_a_weight_is_written_in_kg_through_the_table(tmp_path, unit, weight, cell):
    out = tmp_path / "ameise.csv"
    store = export_one(out, weight=Decimal(weight), weight_unit=unit)

    assert events(store, "export_reject") == []
    assert out.read_text(encoding="utf-8").splitlines()[1].endswith(";" + cell)
    assert store.get(SUPPLIER, "1").weight_unit.value == unit  # the record keeps the source's unit
    assert check_ameise_file(out) == []


@pytest.mark.parametrize("unit", [
    "gr", "Gramm", "mg", "lb", "t", "", " kg", "g ",
    "\u212ag",  # KELVIN SIGN + g: lowercases to "kg", but is not a spelling in the table
])
def test_a_weight_unit_not_in_the_table_stays_a_rejection(tmp_path, unit):
    out = tmp_path / "ameise.csv"
    store = export_one(out, weight=Decimal("1.000"), weight_unit=unit)

    assert [(e["field"], e["rule"], e["value"]) for e in events(store, "export_reject")] == [
        ("weight_unit", "weight.unit", unit)]
    assert out.read_bytes() == GOLDEN.read_bytes().split(b"\r\n")[0] + b"\r\n"


@pytest.mark.parametrize("unit, cell, as_they_stand", [
    ("ST", "Stk", {}),
    ("Stck", "Stk", {}),
    ("Stk", "Stk", {}),
    ("st", "st", {"st": 1}),  # the sales unit table is exact; only weights ignore case (D34)
    ("St.", "St.", {"St.": 1}),
])
def test_a_sales_unit_is_written_through_the_table(tmp_path, unit, cell, as_they_stand):
    out = tmp_path / "ameise.csv"
    store = export_one(out, unit=unit)

    with out.open(encoding="utf-8", newline="") as f:
        [row] = list(csv.DictReader(f, delimiter=";"))
    assert row["Verkaufseinheit"] == cell
    assert events(store, "export")[0]["units_as_they_stand"] == as_they_stand
    assert store.get(SUPPLIER, "1").unit.value == unit


def test_rejections_at_export_are_told_apart_from_those_in_normalisation(store, tmp_path):
    export_ameise(store, SUPPLIER, tmp_path / "ameise.csv")

    assert events(store, "reject") == []  # reject is process_rows' stage (#32 review)
    assert len(events(store, "export_reject")) == 4


texts = st.text(st.characters(codec="utf-8", exclude_categories=["Cs"]), max_size=12)
decimals = st.decimals(allow_nan=False, allow_infinity=False, places=None) | st.none()
# Mostly records the Exporter writes, so a value it shouldn't write reaches the
# file instead of hiding behind another field's Rejection.
fields = st.fixed_dictionaries({
    "manufacturer_part_number": texts | st.none(),
    "gtin": st.none() | st.sampled_from(["2000000000015", "20000004", "012345678905"]) | texts,
    "manufacturer": texts | st.none(),
    "name": texts.filter(str.strip) | texts,
    "net_purchase_price": decimals,
    "currency": st.just("EUR") | st.sampled_from(["CHF", None]),
    "unit": texts | st.none(),
    "weight": decimals,
    "weight_unit": st.just("kg") | st.sampled_from(["g", "G", "KG", "Kg", "lb", None]),
})


@settings(max_examples=300, deadline=None)
@given(st.lists(fields, max_size=5), st.lists(texts.filter(str.strip), min_size=5, max_size=5, unique=True))
def test_whatever_the_exporter_writes_passes_export_validation(rows, keys):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "ameise.csv"
        ticker = Ticker()
        store = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
        store.open_batch(started_by="marcos")
        for i, (values, key) in enumerate(zip(rows, keys), start=2):
            store.upsert(SUPPLIER, record(i, supplier_article_number=key, **values))
        export_ameise(store, SUPPLIER, out)

        assert check_ameise_file(out) == []


def test_rows_written_with_an_empty_weight_or_price_are_logged_one_by_one(store, tmp_path):
    export_ameise(store, SUPPLIER, tmp_path / "ameise.csv")

    assert events(store, "export_warning") == [
        {"supplier_article_number": "100-3", "field": "weight", "rule": "weight.empty_becomes_zero"},
        {"supplier_article_number": "100-5", "field": "net_purchase_price", "rule": "price.empty_may_become_zero"},
        {"supplier_article_number": "100-6A", "field": "name", "rule": "name.cut_at_255", "length": 256},
    ]


@pytest.mark.parametrize("name, cut", [
    (NAME_256, True),
    (NAME_256 + ", grau", True),  # the logged length is the name's, not the limit's
    (NAME_255, False),
    (NAME_255_EMOJI, False),  # counted in code points (D23 amendment of 11.11.2026)
], ids=["256", "262", "255", "255-code-points-256-utf16"])
def test_a_name_over_255_characters_is_written_in_full_with_a_warning(tmp_path, name, cut):
    assert (len(NAME_256), len(NAME_255), len(NAME_255_EMOJI)) == (256, 255, 255)  # the literals
    out = tmp_path / "ameise.csv"
    store = export_one(out, name=name)

    assert events(store, "export_reject") == []
    with out.open(encoding="utf-8", newline="") as f:  # read back with Python's csv module
        [row] = list(csv.DictReader(f, delimiter=";"))
    assert row["Artikelname"] == name
    assert [w for w in events(store, "export_warning") if w["field"] == "name"] == (
        [{"supplier_article_number": "1", "field": "name", "rule": "name.cut_at_255", "length": len(name)}]
        if cut else [])
    assert events(store, "export")[0]["name_cut"] == int(cut)
    assert check_ameise_file(out) == []


def test_export_currency_is_a_parameter(store, tmp_path):
    out = tmp_path / "ameise.csv"
    export_ameise(store, SUPPLIER, out, currency="CHF")

    keys = [line.split(";")[0] for line in out.read_text(encoding="utf-8").splitlines()[1:]]
    assert keys == ["100-5", "100-8"]  # 100-5 has no price; every other price is in EUR or none


# --- criterion 3: export validation rejects a file that breaks the documented rules


GOLDEN_TEXT = GOLDEN.read_bytes().decode("utf-8")


def broken(tmp_path, data: bytes | str):
    path = tmp_path / "broken.csv"
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def rules(path):
    return {p.rule for p in check_ameise_file(path)}


def swap(old, new):
    assert GOLDEN_TEXT.count(old) == 1, old
    return GOLDEN_TEXT.replace(old, new)


@pytest.mark.parametrize("text, rule", [
    (swap("0,1234", "0.1234"), "number.format"),
    (swap("0,0000005", "5E-7"), "number.format"),
    (swap("12,5", "-12,5"), "number.format"),
    (swap("10000000000000000", "10.000.000.000.000.000"), "number.format"),
    (swap(";0,004\r\n", ";0.004\r\n"), "number.format"),
    (swap("0,250", " 0,250"), "number.format"),
    (swap("2000000000015", "2000000000016"), "gtin.check_digit"),
    (swap("20000004", "2000000X"), "gtin.not_digits"),
    (swap("012345678905", "12345678905"), "gtin.length"),
    (swap("100-2;;;", ";;;"), "supplier_article_number.empty"),
    (swap("Verbindungsklemme", ""), "name.empty"),
    (swap("Endplatte", "   "), "name.empty"),
    (swap("100-4;100-4", "100-1;100-4"), "supplier_article_number.duplicate"),
    (swap("Endplatte;0,00", "Endplatte;0,00;extra"), "row.field_count"),
    (swap("Endplatte;0,00;Stk;2,000", "Endplatte;0,00;Stk"), "row.field_count"),
    (swap("Artikelgewicht", "Gewicht"), "header"),
    (swap(";HAN;GTIN", ";GTIN;HAN"), "header"),
    (swap("Artikelnummer (Lieferant)", "Artikelnummer"), "header"),
])
def test_validation_rejects_a_broken_value(tmp_path, text, rule):
    assert rule in rules(broken(tmp_path, text))


def test_validation_rejects_a_bom(tmp_path):
    assert rules(broken(tmp_path, b"\xef\xbb\xbf" + GOLDEN.read_bytes())) == {"encoding.bom"}


def test_validation_rejects_windows_1252(tmp_path):
    assert rules(broken(tmp_path, GOLDEN_TEXT.encode("cp1252"))) == {"encoding.not_utf8"}


@pytest.mark.parametrize("data", [
    GOLDEN_TEXT.replace("\r\n", "\n"),
    GOLDEN_TEXT.replace("\r\n", "\r"),
    GOLDEN_TEXT[:-2],  # no line ending after the last row
    swap("Endplatte;", "End\nplatte;"),
])
def test_validation_rejects_anything_but_crlf_line_endings(tmp_path, data):
    assert "line_ending" in rules(broken(tmp_path, data))


@pytest.mark.parametrize("data", [
    swap("Endplatte", 'End"platte'),  # a quote inside an unquoted value
    swap('""IP55"""', '""IP55"""x'),  # text after the closing quote
    GOLDEN_TEXT + '100-7;"never closed\r\n',
])
def test_validation_rejects_broken_quoting(tmp_path, data):
    assert rules(broken(tmp_path, data)) == {"quoting"}


def test_a_quoted_line_break_is_one_value_and_lines_still_count(tmp_path):
    text = swap("Klemme für Hutschiene", '"Klemme\r\nfür Hutschiene').replace("Größe 2;", 'Größe 2";')
    text = text.replace("Endplatte;0,00", "Endplatte;0.00")
    problems = check_ameise_file(broken(tmp_path, text))
    # 100-6 starts on line 8 now: the line break inside 100-1's name is one more line.
    assert [(p.line, p.column, p.rule) for p in problems] == [(8, "Netto-EK", "number.format")]


@pytest.mark.parametrize("data", [b"", b"\r\n"])
def test_validation_rejects_a_file_with_no_header(tmp_path, data):
    assert "header" in rules(broken(tmp_path, data))


def test_validation_names_the_line_and_column_of_a_problem(tmp_path):
    (problem,) = check_ameise_file(broken(tmp_path, swap("0,1234", "0.1234")))
    assert (problem.line, problem.column, problem.rule) == (2, "Netto-EK", "number.format")


def test_header_only_file_is_valid(tmp_path):
    header = GOLDEN_TEXT.split("\r\n")[0] + "\r\n"
    assert check_ameise_file(broken(tmp_path, header)) == []


def test_export_of_a_supplier_with_no_records_writes_the_header_only(tmp_path):
    ticker = Ticker()
    store = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    store.open_batch(started_by="marcos")
    out = tmp_path / "ameise.csv"
    export_ameise(store, SUPPLIER, out)

    assert out.read_bytes() == GOLDEN.read_bytes().split(b"\r\n")[0] + b"\r\n"
