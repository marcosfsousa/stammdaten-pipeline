"""The XLSX reader on the WAGO fixture (#7, D21). Fixture only: no network,
no manufacturer file.

Expected values are typed from the fixture's spec (tests/fixtures/README.md
and the row rules in build_wago_fixture.py), and identifiers from A's ground
truth, never from reader output. Fixture row r holds ground-truth row r - 1.
"""

import csv
import hashlib
import sqlite3
from pathlib import Path

import pytest

from stammdaten import reader
from stammdaten.normalise import normalise_weight
from stammdaten.reader import RawCell, read_xlsx
from stammdaten.record import Source
from stammdaten.store import Store

from mess_tags import mess
from test_store import Ticker

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/wago_v0926_fixture.xlsx"
GROUND_TRUTH = ROOT / "src/stammdaten/eval/ground_truth/wago_v0926.csv"
FILE = "wago_v0926_fixture.xlsx"
SHEET = "0926"
HEADERS = [
    "Artikelnummer", "Bezeichung deutsch", "Bezeichnung englisch",
    "Bezeichnung französisch", "GTIN /EAN Nummer",
    "Listenpreis pro Preiseinheit", "Preiseinheit", "Währung",
    "Verpackungseinheit (VPE)", "Unterverpackungseinheit (UVPE)",
    "Mengeneinheit", "Ursprungsland", "Zolltarifnummer / Warennummer",
    "Produktgruppe", "Serie / Rabattgruppe", "Artikelgewicht in kg",
    "Kupfergewicht pro Artikel in kg", "Zuschlagsart", "Zuschlagsschalter",
    "Materialbasis", "Hinweis zum Artikel",
]
WEIGHT = "Artikelgewicht in kg"


@pytest.fixture
def store():
    ticker = Ticker()
    store = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    store.open_batch(started_by="marcos")
    return store


@pytest.fixture
def raw(store):
    return read_xlsx(FIXTURE, store)


def by_row(raw, row):
    (match,) = [r for r in raw if r.row == row]
    return match


def ground_truth():
    with GROUND_TRUTH.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# --- criterion 1: one raw row per article, every cell value verbatim


def test_one_raw_row_per_article_in_sheet_order(raw):
    assert [r.row for r in raw] == list(range(2, 33))
    assert [r.cells["Artikelnummer"].value for r in raw] == [
        t["supplier_article_number"] for t in ground_truth()
    ]


def test_cells_are_keyed_by_header(raw):
    first = by_row(raw, 2)
    assert list(first.cells) == [h for h in HEADERS if h in first.cells]
    assert set().union(*(r.cells for r in raw)) == set(HEADERS)


def test_text_cells_are_read_as_their_text(raw):
    row = by_row(raw, 2)
    assert row.cells["Bezeichung deutsch"] == RawCell(
        "Synthetische Klemme Typ 1", "s", Source(FILE, SHEET, "B", 2))
    assert row.cells["Preiseinheit"].value == "100"
    assert row.cells["Mengeneinheit"].value == "Stck"
    assert by_row(raw, 6).cells["Preiseinheit"].value == "1"


def test_number_cells_are_read_as_the_stored_float(raw):
    # 4.4999999999999997E-3 in the file; D20 rounds this float, not a string of it.
    assert by_row(raw, 4).cells[WEIGHT] == RawCell(0.0045, "n", Source(FILE, SHEET, "P", 4))
    assert by_row(raw, 2).cells[WEIGHT].value == 0.009
    assert by_row(raw, 9).cells[WEIGHT].value == 1.25
    assert type(by_row(raw, 4).cells[WEIGHT].value) is float


def test_weights_stored_as_text_stay_text(raw):
    assert by_row(raw, 8).cells[WEIGHT] == RawCell("1", "s", Source(FILE, SHEET, "P", 8))
    assert by_row(raw, 12).cells[WEIGHT].value == "150"
    assert by_row(raw, 18).cells[WEIGHT].value == "375"


def test_empty_cells_are_absent(raw):
    assert WEIGHT not in by_row(raw, 6).cells
    assert "Bezeichung deutsch" not in by_row(raw, 10).cells


def test_error_cells_keep_their_code_and_type(raw):
    assert by_row(raw, 5).cells["Bezeichnung englisch"] == RawCell(
        "#N/A", "e", Source(FILE, SHEET, "C", 5))
    assert by_row(raw, 22).cells["Bezeichnung französisch"].cell_type == "e"


def test_only_the_first_sheet_is_read(raw):
    assert {r.sheet for r in raw} == {SHEET}
    assert all("Synthetischer Hinweis zur Preisliste." != c.value
               for r in raw for c in r.cells.values())


# --- criterion 2: every value carries its source location


def test_every_cell_carries_its_own_location(raw):
    for r in raw:
        for header, cell in r.cells.items():
            column = chr(ord("A") + HEADERS.index(header))
            assert cell.source == Source(FILE, SHEET, column, r.row)


# --- criterion 3: part numbers keep their dashes, GTINs stay text


def test_part_numbers_keep_their_dashes(raw):
    assert by_row(raw, 5).cells["Artikelnummer"].value == "2000-2258/099-000"
    assert all("-" in r.cells["Artikelnummer"].value for r in raw)


def test_gtins_are_read_as_text_without_loss(raw):
    assert [r.cells["GTIN /EAN Nummer"].value for r in raw] == [t["gtin"] for t in ground_truth()]
    assert by_row(raw, 2).cells["GTIN /EAN Nummer"] == RawCell(
        "4045454966980", "s", Source(FILE, SHEET, "E", 2))


# --- criterion 4: the reader stage writes provenance tagged with the batch ID


def test_a_read_logs_one_stage_event_with_hash_and_row_count(store):
    read_xlsx(FIXTURE, store)

    (event,) = store.stage_events()
    assert event.batch_id == "batch-1"
    assert event.stage == "read"
    assert event.payload == {
        "file": FILE,
        "sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "sheet": SHEET,
        "headers": HEADERS,
        "renamed": [],
        "rows": 31,
    }


def test_reading_outside_an_open_batch_is_refused():
    store = Store(sqlite3.connect(":memory:"))
    with pytest.raises(RuntimeError):
        read_xlsx(FIXTURE, store)


# --- edges outside the fixture: synthetic workbooks built here


def workbook(tmp_path, rows, name="edge.xlsx"):
    import openpyxl

    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(row)
    path = tmp_path / name
    wb.save(path)
    return path


@pytest.mark.parametrize("swap", ["after the first read", "before openpyxl opens it"])
def test_the_logged_hash_is_of_the_bytes_that_were_parsed(tmp_path, store, monkeypatch, swap):
    # The file is swapped for another workbook partway through the read. The
    # rows and the logged hash must both come from the bytes read first (#33 review).
    path = workbook(tmp_path, [["Artikelnummer"], ["A-1"]])
    other = workbook(tmp_path, [["Artikelnummer"], ["B-1"]], name="other.xlsx")
    original, replacement = path.read_bytes(), other.read_bytes()

    if swap == "after the first read":
        read_bytes = Path.read_bytes

        def read_then_swap(self):
            data = read_bytes(self)
            if self == path:
                path.write_bytes(replacement)
            return data

        monkeypatch.setattr(Path, "read_bytes", read_then_swap)
    else:
        load = reader.openpyxl.load_workbook

        def swap_then_load(*args, **kwargs):
            path.write_bytes(replacement)
            return load(*args, **kwargs)

        monkeypatch.setattr(reader.openpyxl, "load_workbook", swap_then_load)
    rows = read_xlsx(path, store)

    assert [r.cells["Artikelnummer"].value for r in rows] == ["A-1"]
    [event] = [e.payload for e in store.stage_events() if e.stage == "read"]
    assert event["sha256"] == hashlib.sha256(original).hexdigest()


def test_row_numbers_survive_an_empty_row(tmp_path, store):
    path = workbook(tmp_path, [["Artikelnummer"], ["A-1"], [None], ["A-3"]])
    assert [(r.row, r.cells["Artikelnummer"].source.row) for r in read_xlsx(path, store)] == [
        (2, 2), (4, 4)]


# --- repeated headers (D34): every occurrence gets its column letter


def test_every_occurrence_of_a_repeated_header_gets_its_column_letter(tmp_path, store):
    path = workbook(tmp_path, [["Artikelnummer", "Menge", "Menge"], ["A-1", "10", "20"]])
    (row,) = read_xlsx(path, store)

    assert list(row.cells) == ["Artikelnummer", "Menge [B]", "Menge [C]"]
    assert (row.cells["Menge [B]"].value, row.cells["Menge [B]"].source.column) == ("10", "B")
    assert (row.cells["Menge [C]"].value, row.cells["Menge [C]"].source.column) == ("20", "C")
    assert row.cells["Artikelnummer"].source.column == "A"


def test_a_header_three_times_is_renamed_three_times(tmp_path, store):
    path = workbook(tmp_path, [["Menge", "Artikelnummer", "Menge", "Menge"], ["1", "A-1", "2", "3"]])
    (row,) = read_xlsx(path, store)

    assert {h: c.value for h, c in row.cells.items()} == {
        "Menge [A]": "1", "Artikelnummer": "A-1", "Menge [C]": "2", "Menge [D]": "3"}


def test_a_repeat_past_column_z_gets_a_two_letter_column(tmp_path, store):
    # Kaiser's repeat is at Z and BE; here at Z and AB, with fillers between.
    headers = [f"H{i}" for i in range(1, 26)] + ["Palette Menge", "Artikelnummer", "Palette Menge"]
    values = [None] * 25 + ["5", "A-1", "6"]
    (row,) = read_xlsx(workbook(tmp_path, [headers, values]), store)

    assert {h: c.value for h, c in row.cells.items()} == {
        "Palette Menge [Z]": "5", "Artikelnummer": "A-1", "Palette Menge [AB]": "6"}


def test_a_renamed_header_equal_to_another_header_refuses_the_read(tmp_path, store):
    path = workbook(tmp_path, [["Menge", "Menge", "Menge [B]"], ["1", "2", "3"]])
    with pytest.raises(ValueError, match=r"Menge \[B\]"):
        read_xlsx(path, store)
    assert store.stage_events() == []


def test_the_read_event_holds_the_renamed_headers_and_lists_each_rename(tmp_path, store):
    path = workbook(tmp_path, [["Menge", "Artikelnummer", "Menge"], ["1", "A-1", "2"]])
    read_xlsx(path, store)

    [event] = [e.payload for e in store.stage_events() if e.stage == "read"]
    assert event["headers"] == ["Menge [A]", "Artikelnummer", "Menge [C]"]
    assert event["renamed"] == [
        {"header": "Menge [A]", "original": "Menge", "column": "A"},
        {"header": "Menge [C]", "original": "Menge", "column": "C"},
    ]


def test_a_repeated_blank_header_refuses_the_read(tmp_path, store):
    # Renamed, "  [B]" would pass the mapping's "named" check (it strips to
    # "[B]"), so a column with no visible name could be mapped (PR #76 review).
    path = workbook(tmp_path, [["Artikelnummer", " ", " "], ["A-1", "x", "y"]])
    with pytest.raises(ValueError, match=r"edge\.xlsx Sheet: repeated blank header ' ' at columns B, C"):
        read_xlsx(path, store)
    assert store.stage_events() == []


def test_a_single_blank_header_is_kept_verbatim_for_the_mapping_to_refuse(tmp_path, store):
    (row,) = read_xlsx(workbook(tmp_path, [["Artikelnummer", " "], ["A-1", "x"]]), store)
    assert list(row.cells) == ["Artikelnummer", " "]
    [event] = [e.payload for e in store.stage_events() if e.stage == "read"]
    assert event["renamed"] == []


def test_a_header_that_differs_only_in_spacing_is_not_a_repeat(tmp_path, store):
    # Headers compare byte for byte, as D29 matches them.
    path = workbook(tmp_path, [["Menge", "Menge "], ["1", "2"]])
    (row,) = read_xlsx(path, store)
    assert list(row.cells) == ["Menge", "Menge "]


# --- no header row


@pytest.mark.parametrize("rows", [[], [[None, None], ["A-1", "x"]]], ids=["empty sheet", "blank row 1"])
def test_a_sheet_with_no_header_row_is_refused(tmp_path, store, rows):
    path = workbook(tmp_path, rows)
    with pytest.raises(ValueError, match=r"edge\.xlsx Sheet: no header row"):
        read_xlsx(path, store)
    assert store.stage_events() == []


def test_a_value_under_no_header_is_refused(tmp_path, store):
    path = workbook(tmp_path, [["Artikelnummer"], ["A-1", "stray"]])
    with pytest.raises(ValueError, match="B2"):
        read_xlsx(path, store)


def test_a_converted_cell_type_is_refused_not_passed_on(tmp_path, store):
    import datetime

    path = workbook(tmp_path, [["Artikelnummer", "Datum"], ["A-1", datetime.date(2026, 10, 21)]])
    with pytest.raises(TypeError, match="B2"):
        read_xlsx(path, store)


def test_a_refused_read_logs_nothing(tmp_path, store):
    path = workbook(tmp_path, [["Artikelnummer"], ["A-1", "stray"]])
    with pytest.raises(ValueError):
        read_xlsx(path, store)
    assert store.stage_events() == []


def patched(path, old, new):
    """Rewrite the first sheet's XML, for files openpyxl itself wouldn't write."""
    import re
    import zipfile

    out = path.with_name("patched-" + path.name)
    with zipfile.ZipFile(path) as zi, zipfile.ZipFile(out, "w") as zo:
        for item in zi.infolist():
            data = zi.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data, n = re.subn(old.encode(), new.encode(), data)
                assert n == 1, f"patch {old!r} matched {n} times"
            zo.writestr(item, data)
    return out


@pytest.mark.parametrize("dimension", ["A1", "A1:A2"])
def test_rows_past_a_wrong_sheet_dimension_are_read(tmp_path, store, dimension):
    # Some exporters write a dimension smaller than the data; it is not trusted.
    path = patched(workbook(tmp_path, [["Artikelnummer"], ["A-1"], ["A-2"], ["A-3"]]),
                   r'<dimension ref="[^"]*"', f'<dimension ref="{dimension}"')
    assert [r.cells["Artikelnummer"].value for r in read_xlsx(path, store)] == ["A-1", "A-2", "A-3"]
    assert store.stage_events()[0].payload["rows"] == 3


def test_a_value_past_a_wrong_sheet_dimension_is_still_refused(tmp_path, store):
    path = patched(workbook(tmp_path, [["Artikelnummer"], ["A-1", "stray"]]),
                   r'<dimension ref="[^"]*"', '<dimension ref="A1:A2"')
    with pytest.raises(ValueError, match="B2"):
        read_xlsx(path, store)


@pytest.mark.parametrize("stored, expected", [
    mess("weight.float_noise", "4.0000000000000001E-3", "0.004"),
    ("0.33300000000000002", "0.333"),
    ("4.4999999999999997E-3", "0.005"),  # the noise decides: the exact float would round to 0.004
    ("3", "3.000"),
])
def test_float_noise_in_the_stored_text_comes_out_as_the_weight_it_stands_for(tmp_path, store, stored, expected):
    # The noise is in the file's text, not in any Python literal: the reader
    # parses it to the nearest float, and D20 rounds that float's shortest decimal.
    path = patched(workbook(tmp_path, [["Gewicht"], [0.5]]), r"<v>0.5</v>", f"<v>{stored}</v>")
    (row,) = read_xlsx(path, store)
    cell = row.cells["Gewicht"]
    assert str(normalise_weight(cell.value, cell.cell_type)) == expected


def test_empty_text_is_absent_like_an_empty_cell(tmp_path, store):
    path = patched(workbook(tmp_path, [["Artikelnummer", "Hinweis"], ["A-1", "EMPTY"]]),
                   r"<t>EMPTY</t>", "<t></t>")
    (row,) = read_xlsx(path, store)
    assert "Hinweis" not in row.cells


def test_whitespace_text_stays_verbatim(tmp_path, store):
    (row,) = read_xlsx(workbook(tmp_path, [["Artikelnummer", "Hinweis"], ["A-1", " "]]), store)
    assert row.cells["Hinweis"].value == " "


def test_empty_text_header_is_no_header(tmp_path, store):
    path = patched(workbook(tmp_path, [["Artikelnummer", "EMPTY"], ["A-1", "x"]]),
                   r"<t>EMPTY</t>", "<t></t>")
    with pytest.raises(ValueError, match="B2"):
        read_xlsx(path, store)
