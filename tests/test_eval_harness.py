"""The eval's exit code (#12, D16 item 5, D25): non-zero when identifier exact
match is below 100 % for any Supplier, when a run is refused, or when an input
is missing. Run on the WAGO fixture; the eval on V0926 stays manual."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from stammdaten.__main__ import main
from stammdaten.eval import harness
from stammdaten.eval.harness import Supplier

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/wago_v0926_fixture.xlsx"
WAGO_TOML = ROOT / "src/stammdaten/suppliers/wago_v0926.toml"
GROUND_TRUTH = ROOT / "src/stammdaten/eval/ground_truth/wago_v0926.csv"
# The fixture's empty-name trap: the one ground-truth article the fixture run rejects.
REJECTED_IN_FIXTURE = "2001-1311/1000-410"


def pin_file(tmp_path, name="pin.toml", sha256=None):
    path = tmp_path / name
    sha256 = sha256 or hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    path.write_text(f'file = "{FIXTURE.name}"\nsha256 = "{sha256}"\n', encoding="utf-8")
    return path


def truth_file(tmp_path, change=None, name="truth.csv"):
    """A's ground truth without the row the fixture rejects; `change` = (key, field, value)."""
    with GROUND_TRUTH.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header, rows = reader.fieldnames, [r for r in reader if r["supplier_article_number"] != REJECTED_IN_FIXTURE]
    if change:
        key, field, value = change
        next(r for r in rows if r["supplier_article_number"] == key)[field] = value
    path = tmp_path / name
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, header)
        writer.writeheader()
        writer.writerows(rows)
    return path


def supplier(tmp_path, name="WAGO", **overrides):
    # Defaults are built only when not overridden, so they never overwrite a test's own file.
    values = {"input": FIXTURE, "mapping": WAGO_TOML, **overrides}
    if "pin" not in values:
        values["pin"] = pin_file(tmp_path, name=f"{name}_pin.toml")
    if "ground_truth" not in values:
        values["ground_truth"] = truth_file(tmp_path, name=f"{name}_truth.csv")
    return Supplier(name, **values)


def run_eval(tmp_path, monkeypatch, suppliers):
    monkeypatch.setattr(harness, "SUPPLIERS", suppliers)
    workdir = tmp_path / "eval"
    code = main(["eval", "--workdir", str(workdir), "--by", "tester"])
    return code, json.loads((workdir / "results.json").read_text(encoding="utf-8"))


def test_every_identifier_right_exits_zero(tmp_path, monkeypatch, capsys):
    code, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path)])
    assert code == 0 and report["passed"]
    [wago] = report["suppliers"]
    ids = wago["identifier_exact_match"]
    assert (ids["matched"], ids["total"], ids["rate"]) == (30, 30, 1.0)
    assert wago["mapping_accuracy"]["rate"] == 1.0  # A's proposal is its confirmed mapping (D25)
    assert "Eval passed" in capsys.readouterr().out


def test_one_wrong_identifier_exits_non_zero(tmp_path, monkeypatch, capsys):
    first = next(csv.DictReader(GROUND_TRUTH.open(encoding="utf-8", newline="")))
    wrong = truth_file(tmp_path, change=(first["supplier_article_number"], "gtin", "4045454966981"))
    code, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path, ground_truth=wrong)])
    assert code == 1 and not report["passed"]
    assert report["suppliers"][0]["identifier_exact_match"]["misses"] == [[first["supplier_article_number"], "gtin"]]
    assert "Eval FAILED" in capsys.readouterr().out


def mapping_for(tmp_path, name):
    """A's confirmed mapping stored under another Supplier's name, so that Supplier runs."""
    text = WAGO_TOML.read_text(encoding="utf-8")
    assert text.count('supplier = "WAGO"') == 1
    path = tmp_path / f"{name}_mapping.toml"
    path.write_text(text.replace('supplier = "WAGO"', f'supplier = "{name}"'), encoding="utf-8")
    return path


def test_one_failing_supplier_fails_the_eval(tmp_path, monkeypatch):
    first = next(csv.DictReader(GROUND_TRUTH.open(encoding="utf-8", newline="")))
    key = first["supplier_article_number"]
    wrong = truth_file(tmp_path, change=(key, "gtin", ""), name="wrong.csv")
    b = supplier(tmp_path, "B", ground_truth=wrong, mapping=mapping_for(tmp_path, "B"))
    code, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path), b])
    assert code == 1
    # B ran and failed on its identifiers, not on a refusal (#35 review).
    assert [(s["status"], s["passed"]) for s in report["suppliers"]] == [("ran", True), ("ran", False)]
    assert report["suppliers"][1]["identifier_exact_match"]["misses"] == [[key, "gtin"]]


def test_a_workdir_that_already_holds_a_store_is_refused(tmp_path, monkeypatch, capsys):
    # D25: every eval run uses a fresh store; an old one would put earlier runs' records into the score.
    code, _ = run_eval(tmp_path, monkeypatch, [supplier(tmp_path)])
    results = (tmp_path / "eval" / "results.json").read_bytes()
    assert code == 0

    assert main(["eval", "--workdir", str(tmp_path / "eval"), "--by", "tester"]) == 1
    assert "already holds" in capsys.readouterr().err
    assert (tmp_path / "eval" / "results.json").read_bytes() == results  # the first run's results stay


def test_a_supplier_named_twice_is_refused_before_anything_runs(tmp_path, monkeypatch, capsys):
    # Two Suppliers of one name would share records in the store.
    monkeypatch.setattr(harness, "SUPPLIERS", [supplier(tmp_path), supplier(tmp_path)])
    assert main(["eval", "--workdir", str(tmp_path / "eval"), "--by", "tester"]) == 1
    assert "WAGO" in capsys.readouterr().err
    assert not (tmp_path / "eval" / "stammdaten.sqlite").exists()


def test_a_missing_input_fails_the_eval(tmp_path, monkeypatch):
    code, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path, input=tmp_path / "absent.xlsx")])
    assert code == 1 and report["suppliers"][0]["status"] == "missing input"


def test_a_refused_run_fails_the_eval(tmp_path, monkeypatch):
    code, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path, pin=pin_file(tmp_path, sha256="0" * 64))])
    assert code == 1 and report["suppliers"][0]["status"].startswith("refused (PinMismatch)")


@pytest.mark.parametrize("line", ["review_share", "corrected_by_band"])
def test_metrics_with_no_source_are_reported_as_not_measured(tmp_path, monkeypatch, line):
    _, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path)])
    assert report["suppliers"][0][line].startswith("not measured")
