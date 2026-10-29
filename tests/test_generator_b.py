"""Generator B (#13, D27). The generator is written directly (D16); these check
the acceptance criteria: reproducible from the seed, every kind planted, every
kind linked to a validator test case, nothing of its output committed."""

import ast
import hashlib
import io
import re
import subprocess
import tomllib
import types
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from stammdaten.eval import generator_b
from stammdaten.eval.generator_b import MAX_ROWS, MESS, MIN_ROWS, generate
from stammdaten.validate import check_gtin

import mess_tags
import test_normalise  # noqa: F401  imported for their mess tags
import test_reader  # noqa: F401
import test_rows  # noqa: F401
import test_validate  # noqa: F401

ROOT = Path(__file__).parents[1]
PIN = tomllib.loads((ROOT / "src/stammdaten/eval/ground_truth/supplier_b.source.toml").read_text(encoding="utf-8"))


def test_the_same_seed_gives_the_same_bytes_and_lists():
    assert generate(7) == generate(7)
    assert generate(7)["workbook"] != generate(8)["workbook"]


def test_the_pinned_seed_gives_the_pinned_file():
    # D24, D27: stored uncompressed, so the hash is the same on any machine.
    assert PIN["file"] == generator_b.file_name(PIN["seed"])
    assert hashlib.sha256(generate(PIN["seed"])["workbook"]).hexdigest() == PIN["sha256"]


def test_every_kind_of_mess_is_planted():
    kinds = generate(PIN["seed"])["mess"]["kinds"]
    assert set(kinds) == set(MESS)
    assert not [k for k, v in kinds.items() if not v["rows"]]


def test_every_row_is_either_in_the_ground_truth_or_an_expected_rejection():
    out = generate(PIN["seed"])
    rows = out["mess"]["rows"]
    rejected = {r["supplier_article_number"] for r in out["rejections"]}
    accepted = {r["supplier_article_number"] for r in out["ground_truth"]}
    assert len(out["rejections"]) + len(out["ground_truth"]) == rows
    assert not rejected & accepted


def test_every_kind_of_mess_has_a_validator_test_case():
    # D16: B's own list against tags written by hand at the test cases.
    assert sorted(set(MESS) - set(mess_tags.TAGGED)) == []


def _imports_mess_tags(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import) and any(a.name == "mess_tags" for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "mess_tags":
            return True
    return False


def _module_name(path: Path, root: Path) -> str:
    """The dotted name a module under tests/ is imported by: `sub.helper` for
    tests/sub/helper.py, `sub` for tests/sub/__init__.py (PR #51 review)."""
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def test_every_test_module_with_mess_tags_is_imported_here():
    # The link test sees only the tags of modules imported before it runs. A full
    # run collects every module first; run alone, this file must import them
    # itself, or the link test's result depends on which files ran with it.
    # Tagging modules are found from their source (any module that imports
    # mess_tags, under any name), not from the tags collected; they are checked
    # against this file's own imports, not sys.modules, which a full run fills
    # with every test module (PR #51 review).
    here = Path(__file__)
    tagging = {_module_name(p, here.parent) for p in here.parent.rglob("*.py")
               if p != here and _imports_mess_tags(p)}
    names = [v.__name__ for v in globals().values() if isinstance(v, types.ModuleType)]
    # Importing `sub.helper` runs `sub/__init__.py` too, so its packages count as imported.
    imported = {".".join(n.split(".")[:i]) for n in names for i in range(1, n.count(".") + 2)}
    assert tagging and sorted(tagging - imported) == []


def test_the_output_is_never_committed(tmp_path):
    # D16, #13: the workbook and both ground-truth files land in a gitignored directory.
    names = [generator_b.file_name(PIN["seed"]), "ground_truth.csv", "expected_rejections.csv", "mess.json"]
    paths = [(generator_b.OUT_DIR / n).relative_to(ROOT).as_posix() for n in names]
    ignored = subprocess.run(["git", "check-ignore", *paths], cwd=ROOT, capture_output=True, text=True)
    assert sorted(ignored.stdout.splitlines()) == sorted(paths)


def _cells(workbook: bytes) -> dict[int, dict[str, tuple[str, str]]]:
    """Each row's cells as (type, text), read from the sheet XML with ElementTree,
    not from the generator's own cell lists."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(workbook)) as z:
        strings = [si.findtext("m:t", namespaces=ns)
                   for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml"))
    rows = {}
    for row in sheet.iter(f"{{{ns['m']}}}row"):
        cells = {}
        for c in row:
            text = c.findtext("m:v", namespaces=ns)
            kind = c.get("t", "n")
            cells[re.match(r"[A-Z]+", c.get("r")).group()] = (kind, strings[int(text)] if kind == "s" else text)
        rows[int(row.get("r"))] = cells
    return rows


def _noisy(text: str) -> bool:
    return text != repr(float(text)).removesuffix(".0")


# What each kind looks like in the cells (columns as in the generator's layout:
# A Art.-Nr., B Hersteller, C Herst.-Nr., D EAN, F Kurztext, G Preis,
# H Preismenge, J ME, K Gewicht kg). Written from MESS's descriptions.
SHOWS = {
    "part_number.dash": lambda c: c["A"][0] == "s" and re.fullmatch(r"[1-9]\d{3}-\d{2}", c["A"][1]),
    "part_number.dots": lambda c: c["A"][0] == "s" and re.fullmatch(r"[1-9]\d{3}\.\d{2}\.\d{3}", c["A"][1]),
    "part_number.slash": lambda c: c["A"][0] == "s" and re.fullmatch(r"\d{1,2}/[1-9][GKM]", c["A"][1]),
    "part_number.space": lambda c: c["A"][0] == "s" and re.fullmatch(r"[BCD] \d{3}\.\d{2}\.\d{2}", c["A"][1]),
    "part_number.leading_zero": lambda c: c["A"][0] == "s" and re.fullmatch(r"0\d{2,3}[A-D]", c["A"][1]),
    "part_number.number_cell": lambda c: c["A"][0] == "n",
    "gtin.number_cell": lambda c: "D" in c and c["D"][0] == "n" and re.fullmatch(r"\d{13}", c["D"][1]),
    "gtin.number_cell_lost_zero": lambda c: "D" in c and c["D"][0] == "n" and re.fullmatch(r"\d{12}", c["D"][1]),
    "gtin.scientific_number": lambda c: "D" in c and c["D"][0] == "n" and "E+12" in c["D"][1],
    "gtin.scientific_text": lambda c: "D" in c and c["D"][0] == "s" and "E+12" in c["D"][1],
    "gtin.check_digit": lambda c: "D" in c and check_gtin(c["D"][1], c["D"][0]) == "gtin.check_digit",
    "gtin.missing": lambda c: "D" not in c,
    "manufacturer_part_number.missing": lambda c: "C" not in c,
    "manufacturer.missing": lambda c: "B" not in c,
    "name.missing": lambda c: "F" not in c,
    "price.decimal_comma": lambda c: "G" in c and c["G"][0] == "s" and "," in c["G"][1],
    "price.pack_unit": lambda c: "G" in c and c["H"][1] in ("10", "100"),
    "price.missing": lambda c: "G" not in c,
    "weight.float_noise": lambda c: "K" in c and c["K"][0] == "n" and _noisy(c["K"][1]),
    "weight.text": lambda c: "K" in c and c["K"][0] == "s",
    "weight.missing": lambda c: "K" not in c,
    "unit.variant": lambda c: c["J"][1] != "Stk",
}


@pytest.mark.parametrize("seed", [PIN["seed"], 0, 1, 2])
def test_mess_json_lists_exactly_the_rows_whose_cells_show_each_kind(seed):
    # #38 review: a row listed under a kind its cells don't show (a pack price
    # with no price, a whole-kilo weight as noise) would be scored as that kind.
    out = generate(seed)
    cells = _cells(out["workbook"])
    assert set(SHOWS) == set(MESS)
    for kind, v in out["mess"]["kinds"].items():
        shown = sorted(r for r, c in cells.items() if r > 1 and SHOWS[kind](c))
        assert v["rows"] == shown, kind


@pytest.mark.parametrize("rows", [MIN_ROWS - 1, MAX_ROWS + 1])
def test_a_row_count_the_generator_cant_fill_is_refused(rows):
    with pytest.raises(ValueError, match="rows must be between"):
        generate(rows=rows)
