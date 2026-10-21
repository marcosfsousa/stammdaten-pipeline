"""The WAGO fixture matches V0926's layout and the rules for its values (#6, D16).

The fixture is read here with openpyxl, a different mechanism from the raw
SpreadsheetML its generator writes. The tests marked `needs_v0926` compare it
with the real file and run only where V0926 is in input/ (never in CI).
"""

import csv
import re
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
FIXTURE = FIXTURES / "wago_v0926_fixture.xlsx"
GROUND_TRUTH = ROOT / "src/stammdaten/eval/ground_truth/wago_v0926.csv"
V0926 = ROOT / "input/EURO-Preisliste-202620-V0926.xlsx"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(FIXTURES))

from build_wago_fixture import build  # noqa: E402
from check_data_files import is_blocked  # noqa: E402

needs_v0926 = pytest.mark.skipif(not V0926.exists(), reason="V0926 not in input/")

# Typed from V0926 as inspected for #6; the needs_v0926 tests check them
# against the file itself.
SHEETS = ["0926", "Hinweise zur Preisliste"]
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
# openpyxl data types per column: s text, n number, e error cell.
CELL_TYPES = {h: {"s"} for h in HEADERS} | {
    "Bezeichnung englisch": {"s", "e"},
    "Bezeichnung französisch": {"s", "e"},
    "Listenpreis pro Preiseinheit": {"n"},
    "Artikelgewicht in kg": {"n", "s"},
    "Kupfergewicht pro Artikel in kg": {"n"},
}


def _layout(path: Path) -> tuple[list[str], list[str], dict[str, set[str]]]:
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        ws = wb.worksheets[0]
        rows = ws.iter_rows()
        headers = [c.value for c in next(rows)]
        types = {h: set() for h in headers}
        for row in rows:
            for h, c in zip(headers, row):
                if c.value is not None:
                    types[h].add(c.data_type)
        return wb.sheetnames, headers, types
    finally:
        wb.close()


def _records(path: Path) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        rows = wb.worksheets[0].iter_rows(values_only=True)
        headers = next(rows)
        return [dict(zip(headers, r)) for r in rows]
    finally:
        wb.close()


def _ground_truth() -> list[dict]:
    with GROUND_TRUTH.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _raw_weights() -> list[str]:
    """Stored text of every numeric weight cell (column P) in the fixture."""
    xml = zipfile.ZipFile(FIXTURE).read("xl/worksheets/sheet1.xml").decode("utf-8")
    return re.findall(r'<c r="P\d+" s="\d+"><v>([^<]*)</v></c>', xml)


def _parts(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def test_fixture_is_what_the_generator_builds(tmp_path):
    # Part names and contents, not zip bytes: those vary by host OS and zlib.
    assert _parts(build(tmp_path / "x.xlsx")) == _parts(FIXTURE)


def test_sheets_headers_and_order():
    sheets, headers, _ = _layout(FIXTURE)
    assert sheets == SHEETS
    assert headers == HEADERS


def test_cell_types_per_column():
    _, _, types = _layout(FIXTURE)
    assert types == CELL_TYPES


def test_identifiers_come_from_the_ground_truth():
    truth = [(t["supplier_article_number"], t["gtin"]) for t in _ground_truth()]
    fixture = [(r["Artikelnummer"], r["GTIN /EAN Nummer"]) for r in _records(FIXTURE)]
    assert fixture == truth


def test_every_part_number_has_a_dash():
    assert all("-" in r["Artikelnummer"] for r in _records(FIXTURE))


def test_a_preiseinheit_of_100():
    assert "100" in {r["Preiseinheit"] for r in _records(FIXTURE)}


def test_weights_carry_excel_float_noise():
    noisy = [v for v in _raw_weights()
             if len(re.sub(r"[^0-9]", "", v.split("E")[0]).lstrip("0")) == 17]
    assert noisy
    # As in V0926, the noise is only in the stored text: each value reads back
    # as a float whose shortest repr is clean (a few significant digits).
    assert all(len(repr(float(v)).replace(".", "").strip("0")) <= 6 for v in noisy)


def test_weights_include_the_d20_rounding_trap():
    # Reads as 0.0045, while Decimal(0.0045) is 0.00449999...; D20 rounds to 0.005.
    assert "4.4999999999999997E-3" in _raw_weights()


def test_weight_edges():
    weights = [r["Artikelgewicht in kg"] for r in _records(FIXTURE)]
    assert None in weights
    assert {"150", "375"} <= {w for w in weights if isinstance(w, str)}
    assert any(isinstance(w, float) and w >= 1 for w in weights)


def test_data_file_guard_accepts_the_fixture():
    assert not is_blocked(FIXTURE.relative_to(ROOT).as_posix())


@needs_v0926
def test_layout_matches_v0926():
    assert _layout(V0926) == _layout(FIXTURE)


@needs_v0926
def test_no_value_but_identifiers_copied_from_v0926():
    real = {r["Artikelnummer"]: r for r in _records(V0926)}
    # Identifiers are real by design; these three hold the only values V0926
    # has (Währung, Mengeneinheit) or one of its two (Preiseinheit).
    shared = {"Artikelnummer", "GTIN /EAN Nummer", "Währung", "Mengeneinheit",
              "Preiseinheit"}
    synthetic = [h for h in HEADERS if h not in shared]
    copied = [(r["Artikelnummer"], col) for r in _records(FIXTURE) for col in synthetic
              if r[col] is not None and r[col] == real[r["Artikelnummer"]][col]]
    assert copied == []
