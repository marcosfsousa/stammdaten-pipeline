"""Format checks on the ground-truth CSVs (#61; D16, D18, D20, D35).

The author runs this while typing a ground truth, every few rows:

    pytest tests/test_ground_truth_files.py -q

Each problem names the CSV line and the rule. The checks read the CSV only, so
they can't catch a correct-looking value from the wrong row; the author's Excel
comparison covers that. The GTIN check digit is computed here, not taken from
`validate.py`, so the check doesn't share code with what the ground truth anchors.

The test marked `needs_kaiser` reads Kaiser's file and runs only where it is in
input/ (never in CI). It checks the choice of rows, never a value: each article
number is on exactly one row of the file, and that row's price is a number, so
none of the 26 rows D35 rejects is picked.
"""

import csv
import hashlib
import io
import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]
TRUTH = ROOT / "src/stammdaten/eval/ground_truth"
KAISER_PIN = TRUTH / "kaiser_2026-07-01.source.toml"
KAISER_FILE = ROOT / "input" / tomllib.loads(KAISER_PIN.read_text(encoding="utf-8"))["file"]

# The Article Record's fields minus the name and price, which are never committed (D16).
COLUMNS = ("supplier_article_number", "manufacturer_part_number", "gtin", "manufacturer",
           "unit", "weight", "weight_unit")
WEIGHT = re.compile(r"[0-9]+\.[0-9]{3}")  # ASCII digits, exactly 3 decimals (D20, D35)
DIGITS = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class Rules:
    rows: int
    unit: str
    weight_units: frozenset[str]
    manufacturer: str
    part_number_same_as_article: bool  # else always empty
    gtin_lengths: tuple[int, ...]


RULES = {
    # D20: WAGO is Supplier and Manufacturer; 31 rows typed for #5.
    "wago_v0926.csv": Rules(31, "Stck", frozenset({"kg"}), "WAGO GmbH", True, (13,)),
    # D35: manufacturer and its part number missing; unit and weight unit verbatim.
    "kaiser_2026-07-01.csv": Rules(30, "ST", frozenset({"G", "KG"}), "", False, (8, 12, 13, 14)),
}


def check_digit_ok(gtin: str) -> bool:
    """GS1: from the right, the check digit, then weights 3, 1, 3, …; the sum is 0 mod 10."""
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(reversed(gtin)))
    return total % 10 == 0


def problems(data: bytes, rules: Rules) -> list[str]:
    found = []
    if data.startswith(b"\xef\xbb\xbf"):
        found.append("file: starts with a BOM (save as UTF-8 without BOM)")
    if b"\r" in data:
        found.append("file: CR in the line ends (use LF)")
    if data and not data.endswith(b"\n"):
        found.append("file: no line end after the last row")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        return found + [f"file: not UTF-8 ({e})"]
    lines = list(csv.reader(io.StringIO(text, newline="")))
    if not lines:
        return found + ["file: empty, the header row is missing"]
    header, rows = lines[0], lines[1:]
    if sorted(header) != sorted(COLUMNS):
        return found + [f"line 1: header must hold exactly {', '.join(COLUMNS)} (any order)"]

    seen = {"supplier_article_number": {}, "gtin": {}}
    count = 0
    for number, cells in enumerate(rows, start=2):
        where = f"line {number}"
        if not any(cells):
            found.append(f"{where}: blank line")
            continue
        count += 1
        if len(cells) != len(header):
            found.append(f"{where}: {len(cells)} fields, the header has {len(header)}")
            continue
        row = dict(zip(header, cells))
        article = row["supplier_article_number"]
        if not article.strip():
            found.append(f"{where}: supplier_article_number is empty")
        elif article != article.strip():
            found.append(f"{where}: supplier_article_number has a space at the start or end")

        part = row["manufacturer_part_number"]
        if rules.part_number_same_as_article and part != article:
            found.append(f"{where}: manufacturer_part_number must equal supplier_article_number")
        if not rules.part_number_same_as_article and part:
            found.append(f"{where}: manufacturer_part_number must be empty")
        if row["manufacturer"] != rules.manufacturer:
            found.append(f"{where}: manufacturer must be {rules.manufacturer!r}" if rules.manufacturer
                         else f"{where}: manufacturer must be empty")
        if row["unit"] != rules.unit:
            found.append(f"{where}: unit {row['unit']!r}, expected {rules.unit!r}")

        gtin = row["gtin"]
        if not DIGITS.fullmatch(gtin):
            found.append(f"{where}: gtin {gtin!r} is not all digits")
        elif len(gtin) not in rules.gtin_lengths:
            found.append(f"{where}: gtin has {len(gtin)} digits, expected "
                         + " or ".join(map(str, rules.gtin_lengths)))
        elif not check_digit_ok(gtin):
            found.append(f"{where}: gtin {gtin} fails the check digit")

        weight, unit = row["weight"], row["weight_unit"]
        if weight and not WEIGHT.fullmatch(weight):
            found.append(f"{where}: weight {weight!r} needs a decimal point and exactly 3 decimals")
        if weight and unit not in rules.weight_units:
            found.append(f"{where}: weight_unit {unit!r}, expected "
                         + " or ".join(sorted(rules.weight_units)))
        if not weight and unit:
            found.append(f"{where}: weight_unit must be empty when weight is")

        for column, values in seen.items():
            value = row[column]
            if value and value in values:
                found.append(f"{where}: {column} repeats line {values[value]}")
            values.setdefault(value, number)

    if count != rules.rows:
        found.append(f"file: {count} rows, {rules.rows} expected")
    return found


# --- the committed files -------------------------------------------------------

@pytest.mark.parametrize("name", sorted(RULES))
def test_ground_truth_file_is_well_formed(name):
    assert problems((TRUTH / name).read_bytes(), RULES[name]) == []


def test_every_ground_truth_csv_has_rules():
    assert sorted(p.name for p in TRUTH.glob("*.csv")) == sorted(RULES)


# --- the checker itself, on made-up lines -----------------------------------------

KAISER = replace(RULES["kaiser_2026-07-01.csv"], rows=1)
WAGO = replace(RULES["wago_v0926.csv"], rows=1)
HEADER = "supplier_article_number,unit,gtin,weight,weight_unit,manufacturer_part_number,manufacturer\n"
GOOD = "X-1,ST,4006381333931,3.460,G,,\n"  # 4006381333931: a valid, made-up GTIN


def check(*rows, rules=KAISER, header=HEADER):
    return problems((header + "".join(rows)).encode("utf-8"), rules)


def test_a_good_row_passes():
    assert check(GOOD) == []
    assert check("X 1/2.A,ST,4006381333931,,,,\n") == []  # inner space, no weight
    assert check("X-1,ST,4006381333931,1234.000,KG,,\n") == []


def test_wago_rules():
    header = ",".join(COLUMNS) + "\n"
    assert check("2000-1,2000-1,4006381333931,WAGO GmbH,Stck,0.007,kg\n",
                 rules=WAGO, header=header) == []
    assert check("2000-1,2000-2,4006381333931,,Stck,0.007,KG\n", rules=WAGO, header=header) == [
        "line 2: manufacturer_part_number must equal supplier_article_number",
        "line 2: manufacturer must be 'WAGO GmbH'",
        "line 2: weight_unit 'KG', expected kg",
    ]


@pytest.mark.parametrize("row, message", [
    (",ST,4006381333931,3.460,G,,\n", "line 2: supplier_article_number is empty"),
    (" X-1,ST,4006381333931,3.460,G,,\n", "line 2: supplier_article_number has a space"),
    ("X-1 ,ST,4006381333931,3.460,G,,\n", "line 2: supplier_article_number has a space"),
    ("X-1,ST,4006381333931,3.460,G,X-1,\n", "line 2: manufacturer_part_number must be empty"),
    ("X-1,ST,4006381333931,3.460,G,,Kaiser\n", "line 2: manufacturer must be empty"),
    ("X-1,Stk,4006381333931,3.460,G,,\n", "line 2: unit 'Stk', expected 'ST'"),
    ("X-1,KAR,4006381333931,3.460,G,,\n", "line 2: unit 'KAR', expected 'ST'"),
    ("X-1,st,4006381333931,3.460,G,,\n", "line 2: unit 'st', expected 'ST'"),
    ("X-1,ST,4006381333932,3.460,G,,\n", "line 2: gtin 4006381333932 fails the check digit"),
    ("X-1,ST,400638133393,3.460,G,,\n", "line 2: gtin 400638133393 fails the check digit"),
    ("X-1,ST,40063813339,3.460,G,,\n", "line 2: gtin has 11 digits"),
    ("X-1,ST,4.00638E+12,3.460,G,,\n", "line 2: gtin '4.00638E+12' is not all digits"),
    ("X-1,ST, 4006381333931,3.460,G,,\n", "line 2: gtin ' 4006381333931' is not all digits"),
    ("X-1,ST,,3.460,G,,\n", "line 2: gtin '' is not all digits"),
    ("X-1,ST,4006381333931,3.46,G,,\n", "line 2: weight '3.46' needs"),
    ("X-1,ST,4006381333931,3.4600,G,,\n", "line 2: weight '3.4600' needs"),
    ("X-1,ST,4006381333931,3,G,,\n", "line 2: weight '3' needs"),
    ("X-1,ST,4006381333931,\"3,460\",G,,\n", "line 2: weight '3,460' needs"),
    ("X-1,ST,4006381333931,.460,G,,\n", "line 2: weight '.460' needs"),
    ("X-1,ST,4006381333931,3.460,,,\n", "line 2: weight_unit '', expected G or KG"),
    ("X-1,ST,4006381333931,3.460,g,,\n", "line 2: weight_unit 'g', expected G or KG"),
    ("X-1,ST,4006381333931,,G,,\n", "line 2: weight_unit must be empty when weight is"),
    ("X-1,ST,4006381333931,3.460,G,\n", "line 2: 6 fields, the header has 7"),
    ("X-1\tST\t4006381333931\t3.460\tG\t\t\n", "line 2: 1 fields, the header has 7"),
])
def test_each_rule_names_the_line(row, message):
    found = check(row)
    assert any(p.startswith(message) for p in found), found


def test_repeats_name_the_first_line():
    rules = replace(KAISER, rows=3)
    found = check(GOOD, "X-2,ST,4006381333931,1.000,G,,\n", "X-1,ST,96385074,,,,\n", rules=rules)
    assert found == ["line 3: gtin repeats line 2", "line 4: supplier_article_number repeats line 2"]
    third = check(GOOD, "X-2,ST,96385074,,,,\n", "X-1,ST,12345670,,,,\n", "X-1,ST,40123455,,,,\n",
                  rules=replace(KAISER, rows=4))
    assert third == ["line 4: supplier_article_number repeats line 2",
                     "line 5: supplier_article_number repeats line 2"]


def test_row_count_must_be_exact():
    assert check(GOOD, rules=replace(KAISER, rows=30)) == ["file: 1 rows, 30 expected"]
    assert check(GOOD, "X-2,ST,96385074,,,,\n", rules=KAISER) == ["file: 2 rows, 1 expected"]
    assert check(GOOD, "\n", rules=KAISER) == ["line 3: blank line"]


@pytest.mark.parametrize("data, message", [
    ("﻿" + HEADER + GOOD, "file: starts with a BOM"),
    (HEADER.replace("\n", "\r\n") + GOOD.replace("\n", "\r\n"), "file: CR in the line ends"),
    (HEADER + GOOD.rstrip("\n"), "file: no line end after the last row"),
    ("", "file: empty"),
    (HEADER.replace("gtin", "ean") + GOOD, "line 1: header must hold exactly"),
    (HEADER.replace(",manufacturer\n", ",manufacturer,name\n") + GOOD, "line 1: header must hold"),
])
def test_file_level_rules(data, message):
    found = problems(data.encode("utf-8"), KAISER)
    assert any(p.startswith(message) for p in found), found


def test_not_utf8():
    found = problems((HEADER + "X-\xe41,ST,4006381333931,,,,\n").encode("cp1252"), KAISER)
    assert found[-1].startswith("file: not UTF-8")


# --- Kaiser: the choice of rows, against the file (local only) ------------------------

needs_kaiser = pytest.mark.skipif(not KAISER_FILE.exists(), reason="Kaiser's file not in input/")


@needs_kaiser
def test_kaiser_rows_avoid_the_rows_d35_rejects():
    """Each article number on exactly one row of the file (not one of the 24 duplicate
    rows) and that row's `Preis` a number (not one of the 2 `auf Anfrage` rows). Only
    the CSV line is reported, never a value from the file."""
    pin = tomllib.loads(KAISER_PIN.read_text(encoding="utf-8"))
    assert hashlib.sha256(KAISER_FILE.read_bytes()).hexdigest() == pin["sha256"], \
        "Kaiser's file in input/ doesn't match the pin; run scripts/fetch_kaiser.py"

    sheet = openpyxl.load_workbook(KAISER_FILE, read_only=True).worksheets[0]
    header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
    article_at, price_at = header.index("Artikelnummer"), header.index("Preis")
    in_file: dict[str, list] = {}
    for cells in sheet.iter_rows(min_row=2, values_only=True):
        in_file.setdefault(str(cells[article_at]), []).append(cells[price_at])

    with (TRUTH / "kaiser_2026-07-01.csv").open(encoding="utf-8", newline="") as f:
        truth = list(csv.DictReader(f))
    found = []
    for number, row in enumerate(truth, start=2):
        prices = in_file.get(row["supplier_article_number"], [])
        if not prices:
            found.append(f"line {number}: article number not in the file (typo?)")
        elif len(prices) > 1:
            found.append(f"line {number}: article number on {len(prices)} rows (D35 rejects them)")
        elif isinstance(prices[0], bool) or not isinstance(prices[0], (int, float)):
            found.append(f"line {number}: that row's Preis is not a number (D35 rejects it)")
    assert found == []
