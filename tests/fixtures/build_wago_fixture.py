"""Build the WAGO fixture, tests/fixtures/wago_v0926_fixture.xlsx (#6, D16).

Usage:
    python tests/fixtures/build_wago_fixture.py

The fixture has V0926's sheets, headers, column order and cell types. Its
identifiers (Artikelnummer, GTIN) are read from A's ground truth, the one
source of truth for them. Every other value is synthetic but reproduces
WAGO's quirks; see tests/fixtures/README.md.

The workbook is written as raw SpreadsheetML rather than with openpyxl, which
writes a float as repr() and so cannot reproduce how Excel stores weights:
17 significant digits, mostly in E-notation (`4.0000000000000001E-3`).
Fixed zip timestamps and a fixed creator OS keep rebuilds free of spurious
diffs; the test compares the parts' contents, since compressed bytes can
still differ between zlib versions.
"""

import csv
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
GROUND_TRUTH = ROOT / "src/stammdaten/eval/ground_truth/wago_v0926.csv"
OUT = Path(__file__).resolve().parent / "wago_v0926_fixture.xlsx"

HEADERS = [
    "Artikelnummer",
    "Bezeichung deutsch",
    "Bezeichnung englisch",
    "Bezeichnung französisch",
    "GTIN /EAN Nummer",
    "Listenpreis pro Preiseinheit",
    "Preiseinheit",
    "Währung",
    "Verpackungseinheit (VPE)",
    "Unterverpackungseinheit (UVPE)",
    "Mengeneinheit",
    "Ursprungsland",
    "Zolltarifnummer / Warennummer",
    "Produktgruppe",
    "Serie / Rabattgruppe",
    "Artikelgewicht in kg",
    "Kupfergewicht pro Artikel in kg",
    "Zuschlagsart",
    "Zuschlagsschalter",
    "Materialbasis",
    "Hinweis zum Artikel",
]
COLS = [chr(ord("A") + i) for i in range(len(HEADERS))]

# Style indices as in V0926's cellXfs: 1 header fill, 3 price (#,##0.00),
# 5 weight (0.000), 6 Artikelnummer font.
HEADER, PRICE, WEIGHT, ARTNO = 1, 3, 5, 6

# Weight cell for each row, cycled over the ground-truth rows. A tuple is
# (cell type, stored text): "n" a number exactly as Excel writes it, "s" a
# number stored as text. None means no cell, as in V0926's empty weights.
WEIGHTS = [
    ("n", "8.9999999999999993E-3"),
    ("n", "0.012"),
    ("n", "4.4999999999999997E-3"),  # reads as 0.0045, must round to 0.005 (D20)
    ("n", "0.10000000000000001"),
    None,
    ("n", "0.023"),
    ("s", "1"),
    ("n", "1.25"),
    ("n", "8.9999999999999998E-4"),
    ("n", "0.33300000000000002"),
    ("s", "150"),
    ("n", "6.0000000000000001E-3"),
    None,
    ("n", "1.4999999999999999E-2"),
    ("n", "0.25"),
    ("n", "3.5000000000000003E-2"),
    ("s", "375"),
    ("n", "5.0000000000000001E-3"),
]


class Strings:
    """Shared-string table; V0926 stores every text cell as a shared string."""

    def __init__(self):
        self.items: list[str] = []
        self.index: dict[str, int] = {}

    def __call__(self, text: str) -> int:
        if text not in self.index:
            self.index[text] = len(self.items)
            self.items.append(text)
        return self.index[text]


def _rows() -> list[dict[str, tuple | None]]:
    with GROUND_TRUTH.open(encoding="utf-8", newline="") as f:
        truth = list(csv.DictReader(f))
    rows = []
    for i, t in enumerate(truth):
        n = i + 1
        rows.append({
            "A": ("s", t["supplier_article_number"], ARTNO),
            # 7 of V0926's rows have no German name; one here.
            "B": None if n == 9 else ("s", f"Synthetische Klemme Typ {n}", None),
            # V0926 has #N/A error cells in the English and French names.
            "C": ("e", "#N/A", None) if n in (4, 21) else ("s", f"Synthetic terminal type {n}", None),
            "D": ("e", "#N/A", None) if n in (4, 21) else ("s", f"Borne synthétique type {n}", None),
            "E": ("s", t["gtin"], None),
            "F": ("n", f"{10 + n * 7.31:.2f}", PRICE),
            "G": ("s", "1" if n % 5 == 0 else "100", None),
            "H": ("s", "EUR", None),
            "I": ("s", ("3", "7", "11", "13")[n % 4], None),
            "J": ("s", "10", None) if n % 3 == 0 else None,
            "K": ("s", "Stck", None),
            "L": None if n == 13 else ("s", "PT" if n % 2 else "IS", None),
            "M": None if n == 13 else ("s", f"8536{n:04d}", None),
            "N": ("s", f"PG{n % 6:02d}", None),
            "O": ("s", f"R{n % 4:02d}", None),
            "P": (*w, WEIGHT) if (w := WEIGHTS[i % len(WEIGHTS)]) else None,
            "Q": ("n", "1.0999999999999999E-3", WEIGHT) if n % 6 == 0 else None,
            "R": ("s", "Synthetischer Zuschlag", None) if n % 6 == 0 else None,
            "S": ("s", "J", None) if n % 6 == 0 else None,
            "T": ("s", "Synthetische Basis", None) if n % 6 == 0 else None,
            "U": ("s", "Synthetischer Hinweis", None) if n % 7 == 0 else None,
        })
    return rows


def _cell(ref: str, cell: tuple, strings: Strings) -> str:
    kind, value, style = cell
    s = f' s="{style}"' if style is not None else ""
    if kind == "s":
        return f'<c r="{ref}"{s} t="s"><v>{strings(value)}</v></c>'
    if kind == "e":
        return f'<c r="{ref}"{s} t="e"><v>{escape(value)}</v></c>'
    return f'<c r="{ref}"{s}><v>{value}</v></c>'


def _sheet(rows: list[dict], strings: Strings) -> str:
    out = ['<row r="1">']
    out += [_cell(f"{c}1", ("s", h, HEADER), strings) for c, h in zip(COLS, HEADERS)]
    out.append("</row>")
    for r, row in enumerate(rows, start=2):
        out.append(f'<row r="{r}">')
        out += [_cell(f"{c}{r}", row[c], strings) for c in COLS if row[c] is not None]
        out.append("</row>")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:U{len(rows) + 1}"/>'
        '<sheetViews><sheetView tabSelected="1" workbookViewId="0">'
        '<pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/>'
        "</sheetView></sheetViews>"
        f'<sheetData>{"".join(out)}</sheetData></worksheet>'
    )


def _notes_sheet(strings: Strings) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData><row r="1">'
        + _cell("A1", ("s", "Synthetischer Hinweis zur Preisliste.", None), strings)
        + "</row></sheetData></worksheet>"
    )


def _shared_strings(strings: Strings) -> str:
    items = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings.items)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(strings.items)}" uniqueCount="{len(strings.items)}">{items}</sst>'
    )


STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.000"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><sz val="11"/><name val="Arial"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/></patternFill></fill></fills>'
    '<borders count="1"><border/></borders>'
    '<cellStyleXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="7">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1"/>'
    '<xf numFmtId="4" fontId="0" fillId="2" borderId="0" xfId="0" applyNumberFormat="1" applyFill="1"/>'
    '<xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="2" borderId="0" xfId="0" applyNumberFormat="1" applyFill="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="1"/>'
    "</cellXfs><cellStyles count=\"1\"><cellStyle name=\"Normal\" xfId=\"0\" builtinId=\"0\"/></cellStyles></styleSheet>"
)

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
    '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
    "</Types>"
)

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>"
)

WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="0926" sheetId="1" r:id="rId1"/>'
    '<sheet name="Hinweise zur Preisliste" sheetId="2" r:id="rId2"/></sheets></workbook>'
)

WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
    "</Relationships>"
)


def build(out: Path = OUT) -> Path:
    strings = Strings()
    sheet1 = _sheet(_rows(), strings)
    sheet2 = _notes_sheet(strings)
    parts = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": ROOT_RELS,
        "xl/workbook.xml": WORKBOOK,
        "xl/_rels/workbook.xml.rels": WORKBOOK_RELS,
        "xl/styles.xml": STYLES,
        "xl/sharedStrings.xml": _shared_strings(strings),
        "xl/worksheets/sheet1.xml": sheet1,
        "xl/worksheets/sheet2.xml": sheet2,
    }
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 0  # otherwise the host OS: 0 Windows, 3 Unix
            z.writestr(info, xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    return out


if __name__ == "__main__":
    print(build())
