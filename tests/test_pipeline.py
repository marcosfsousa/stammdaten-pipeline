"""The end-to-end run (#11, D24): hash check → read → mapping → normalisation →
validation → upsert → export → export validation, under one batch ID.

The CI tests run on the WAGO fixture. The test marked `needs_v0926` runs the
real price list and holds A's identifier exact match at 100 % (D16 item 5); it
runs only where V0926 is in input/ (never in CI)."""

import csv
import hashlib
import socket
import sqlite3
import sys
import tomllib
from pathlib import Path

import pytest

from stammdaten import ameise, pipeline
from stammdaten.eval.metrics import identifier_exact_match
from stammdaten.pipeline import ExportInvalid, Pin, PinMismatch, load_pin, run
from stammdaten.store import Store

from test_store import Ticker

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/wago_v0926_fixture.xlsx"
WAGO_TOML = ROOT / "src/stammdaten/suppliers/wago_v0926.toml"
GROUND_TRUTH = ROOT / "src/stammdaten/eval/ground_truth/wago_v0926.csv"
SOURCE_TOML = ROOT / "src/stammdaten/eval/ground_truth/wago_v0926.source.toml"
V0926 = ROOT / "input/EURO-Preisliste-202620-V0926.xlsx"
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_v0926  # noqa: E402

needs_v0926 = pytest.mark.skipif(not V0926.exists(), reason="V0926 not in input/")

FIXTURE_PIN = Pin(FIXTURE.name, hashlib.sha256(FIXTURE.read_bytes()).hexdigest())


@pytest.fixture
def store():
    ticker = Ticker()
    return Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)


def run_fixture(store, out, pin=FIXTURE_PIN, input_path=FIXTURE):
    return run(store, supplier="WAGO", input_path=input_path, pin=pin, mapping_file=WAGO_TOML,
               out_path=out, started_by="tester")


def stages(store):
    return [e.stage for e in store.stage_events()]


def batch_status(store, batch_id):
    return store.conn.execute("SELECT status FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()[0]


# --- the pin (D24)


def test_the_run_and_the_fetch_script_share_one_pin():
    assert load_pin(SOURCE_TOML) == Pin(fetch_v0926.FILE_NAME, fetch_v0926.SHA256)


def test_the_pin_file_is_read_as_written():
    data = tomllib.loads(SOURCE_TOML.read_text(encoding="utf-8"))
    assert load_pin(SOURCE_TOML) == Pin(data["file"], data["sha256"])


# --- criterion 1: one command runs every stage


def test_a_run_goes_through_every_stage_in_order(store, tmp_path):
    run_fixture(store, tmp_path / "ameise.csv")

    order = [s for s in stages(store) if s not in ("reject", "export_reject", "export_warning")]
    assert order == ["hash_check", "read", "mapping", "normalise", "export", "export_check", "run"]


def test_a_run_writes_a_file_that_passes_export_validation(store, tmp_path):
    out = tmp_path / "ameise.csv"
    result = run_fixture(store, out)

    assert out.exists() and ameise.check_ameise_file(out) == []
    assert result.out_path == out
    assert not list(tmp_path.glob("*.tmp"))


def test_a_run_is_one_finished_batch(store, tmp_path):
    result = run_fixture(store, tmp_path / "ameise.csv")

    assert {e.batch_id for e in store.stage_events()} == {result.batch_id}
    assert {p.batch_id for p in store.provenance()} == {result.batch_id}
    assert batch_status(store, result.batch_id) == "finished"
    assert store.batch_id is None


def test_a_second_run_reuses_the_confirmed_mapping(store, tmp_path):
    first = run_fixture(store, tmp_path / "one.csv")
    second = run_fixture(store, tmp_path / "two.csv")

    mapping_events = [e.payload["version"] for e in store.stage_events() if e.stage == "mapping"]
    assert len(set(mapping_events)) == 1
    assert first.batch_id != second.batch_id
    assert (tmp_path / "one.csv").read_bytes() == (tmp_path / "two.csv").read_bytes()


# --- criterion 4: rows read, accepted, rejected and written, under one batch ID


def test_the_run_event_holds_the_counts(store, tmp_path):
    out = tmp_path / "ameise.csv"
    result = run_fixture(store, out)

    # Worked out by hand: the fixture has the 31 ground-truth rows, and row 10
    # has no German name (test_rows). Written is anchored to the file itself.
    with out.open(encoding="utf-8", newline="") as f:
        written = len(list(csv.reader(f, delimiter=";"))) - 1
    expected = {"supplier": "WAGO", "file": str(out), "read": 31, "accepted": 30, "rejected": 1, "held": 0,
                "written": written, "rejected_at_export": 0}
    assert written == 30
    [event] = [e for e in store.stage_events() if e.stage == "run"]
    assert event.payload == expected
    assert event.batch_id == result.batch_id
    assert (result.read, result.accepted, result.rejected, result.held, result.written,
            result.rejected_at_export) == (31, 30, 1, 0, 30, 0)


def test_accepted_is_written_plus_rejected_at_export(store, tmp_path):
    # A's prices are in EUR, so a run told to export CHF rejects every priced row at export (D23).
    out = tmp_path / "ameise.csv"
    result = run(store, supplier="WAGO", input_path=FIXTURE, pin=FIXTURE_PIN, mapping_file=WAGO_TOML,
                 out_path=out, started_by="tester", currency="CHF")

    with out.open(encoding="utf-8", newline="") as f:
        written = len(list(csv.reader(f, delimiter=";"))) - 1
    rejected = {e.payload["supplier_article_number"] for e in store.stage_events() if e.stage == "export_reject"}
    assert result.rejected_at_export == len(rejected) > 0
    assert result.written == written < 30
    assert result.written + result.rejected_at_export == result.accepted == 30


def test_the_counts_are_this_batch_s_own(store, tmp_path):
    run_fixture(store, tmp_path / "one.csv")
    result = run_fixture(store, tmp_path / "two.csv")

    assert (result.read, result.accepted, result.written) == (31, 30, 30)


def test_only_records_this_run_accepted_are_exported(store, tmp_path):
    from test_ameise import record

    store.open_batch("earlier run")
    store.upsert("WAGO", record(2, supplier_article_number="ALT-1", name="Aus einem früheren Lauf",
                                weight=None))
    store.close_batch()

    out = tmp_path / "ameise.csv"
    result = run_fixture(store, out)
    assert "ALT-1" not in out.read_text(encoding="utf-8")
    assert result.written == 30


def csv_keys(out):
    with out.open(encoding="utf-8", newline="") as f:
        return sorted(r["Artikelnummer (Lieferant)"] for r in csv.DictReader(f, delimiter=";"))


def test_the_run_stores_the_keys_it_accepted(store, tmp_path):
    # D24 amendment of 16.11.2026 (#66): the list outlives the CSV.
    out = tmp_path / "ameise.csv"
    result = run_fixture(store, out)
    keys = store.accepted_keys(result.batch_id, "WAGO")
    assert len(keys) == result.accepted == 30
    assert keys == csv_keys(out)


def test_a_second_run_stores_its_keys_though_nothing_changed(store, tmp_path):
    first = run_fixture(store, tmp_path / "1.csv")
    second = run_fixture(store, tmp_path / "2.csv")
    assert not [r for r in store.provenance() if r.batch_id == second.batch_id]
    assert store.accepted_keys(second.batch_id, "WAGO") == store.accepted_keys(first.batch_id, "WAGO")


def test_the_export_takes_the_stored_keys(store, tmp_path, monkeypatch):
    stored = Store.accepted_keys

    def one_dropped(self, batch_id, supplier):
        return stored(self, batch_id, supplier)[1:]

    monkeypatch.setattr(Store, "accepted_keys", one_dropped)
    out = tmp_path / "ameise.csv"
    result = run_fixture(store, out)
    assert result.written == 29
    assert csv_keys(out) == one_dropped(store, result.batch_id, "WAGO")


# --- the hash check: a file other than the pinned one is never read


def test_a_wrong_hash_stops_the_run_before_reading(store, tmp_path):
    out = tmp_path / "ameise.csv"
    with pytest.raises(PinMismatch):
        run_fixture(store, out, pin=Pin(FIXTURE.name, "0" * 64))

    assert stages(store) == ["hash_check"]
    [event] = store.stage_events()
    assert event.payload == {"file": FIXTURE.name, "expected_file": FIXTURE.name, "sha256": FIXTURE_PIN.sha256,
                             "expected_sha256": "0" * 64, "match": False}
    assert batch_status(store, event.batch_id) == "failed"
    assert store.batch_id is None
    assert not out.exists()


def test_a_wrong_file_name_stops_the_run(store, tmp_path):
    with pytest.raises(PinMismatch):
        run_fixture(store, tmp_path / "ameise.csv", pin=Pin("other.xlsx", FIXTURE_PIN.sha256))
    assert stages(store) == ["hash_check"]


def test_a_file_changed_between_the_hash_check_and_the_read_stops_the_run(store, tmp_path, monkeypatch):
    # #33 review: the pin was checked on one open of the file and the rows read from another.
    copy = tmp_path / FIXTURE.name
    copy.write_bytes(FIXTURE.read_bytes())
    read = pipeline.read_xlsx

    def change_then_read(path, store):
        path.write_bytes(path.read_bytes() + b"\0")
        return read(path, store)

    monkeypatch.setattr(pipeline, "read_xlsx", change_then_read)
    out = tmp_path / "ameise.csv"
    with pytest.raises(PinMismatch):
        run_fixture(store, out, input_path=copy)

    assert stages(store) == ["hash_check", "read", "hash_check"]
    first, _, second = store.stage_events()
    assert first.payload["match"] is True
    assert second.payload == {"file": FIXTURE.name, "expected_file": FIXTURE.name,
                              "sha256": hashlib.sha256(copy.read_bytes()).hexdigest(),
                              "expected_sha256": FIXTURE_PIN.sha256, "match": False}
    assert batch_status(store, second.batch_id) == "failed"
    assert not out.exists()


def test_a_matching_file_logs_its_hash(store, tmp_path):
    run_fixture(store, tmp_path / "ameise.csv")
    [event] = [e.payload for e in store.stage_events() if e.stage == "hash_check"]
    assert event["match"] is True and event["sha256"] == FIXTURE_PIN.sha256


# --- export validation: a refused file never gets its final name


def test_a_file_export_validation_refuses_keeps_no_final_name(store, tmp_path, monkeypatch):
    out = tmp_path / "ameise.csv"
    out.write_bytes(b"from an earlier run")
    problem = ameise.Problem(2, "GTIN", "gtin.check_digit")
    monkeypatch.setattr(pipeline, "check_ameise_file", lambda path: [problem])

    with pytest.raises(ExportInvalid):
        run_fixture(store, out)

    assert out.read_bytes() == b"from an earlier run"
    assert not list(tmp_path.glob("*.tmp"))
    [event] = [e for e in store.stage_events() if e.stage == "export_check"]
    assert event.payload == {"file": str(out), "problems": [{"line": 2, "column": "GTIN", "rule": "gtin.check_digit"}]}
    assert batch_status(store, event.batch_id) == "failed"
    assert "run" not in stages(store)


def test_a_failure_mid_run_closes_the_batch_as_failed(store, tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(pipeline, "export_ameise", boom)
    with pytest.raises(RuntimeError, match="boom"):
        run_fixture(store, tmp_path / "ameise.csv")

    [batch_id] = {e.batch_id for e in store.stage_events()}
    assert batch_status(store, batch_id) == "failed"
    assert store.batch_id is None


def test_an_unconfirmed_mapping_stops_the_run(store, tmp_path):
    text = WAGO_TOML.read_text(encoding="utf-8").replace('confirmed_by = "Marcos"', 'confirmed_by = ""')
    unconfirmed = tmp_path / "wago.toml"
    unconfirmed.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="not confirmed"):
        run(store, supplier="WAGO", input_path=FIXTURE, pin=FIXTURE_PIN, mapping_file=unconfirmed,
            out_path=tmp_path / "ameise.csv", started_by="tester")
    assert "read" not in stages(store)


# --- a mapping confirmed in the store, with no mapping file (#16, D30)


def run_stored(store, out):
    return run(store, supplier="WAGO", input_path=FIXTURE, pin=FIXTURE_PIN, mapping_file=None,
               out_path=out, started_by="tester")


def test_a_run_can_take_the_mapping_confirmed_in_the_store(store, tmp_path):
    run_fixture(store, tmp_path / "from_file.csv")
    versions = store.mappings("WAGO")
    result = run_stored(store, tmp_path / "from_store.csv")

    assert store.mappings("WAGO") == versions  # no mapping stored by the run
    assert (tmp_path / "from_store.csv").read_bytes() == (tmp_path / "from_file.csv").read_bytes()
    events = [e for e in store.stage_events() if e.batch_id == result.batch_id]
    order = [e.stage for e in events if e.stage not in ("reject", "export_reject", "export_warning")]
    assert order == ["hash_check", "read", "mapping", "normalise", "export", "export_check", "run"]
    assert batch_status(store, result.batch_id) == "finished"


@pytest.mark.parametrize("stored", ["nothing", "unconfirmed"])
def test_no_confirmed_mapping_in_the_store_stops_the_run_before_reading(store, tmp_path, stored):
    from stammdaten.mapping import UnconfirmedMapping, load_mapping_file
    if stored == "unconfirmed":
        store.save_mapping(load_mapping_file(WAGO_TOML)[0])
    with pytest.raises(UnconfirmedMapping):
        run_stored(store, tmp_path / "ameise.csv")
    assert "read" not in stages(store)
    assert not (tmp_path / "ameise.csv").exists()
    assert store.conn.execute("SELECT status FROM batches").fetchall() == [("failed",)]


# --- criterion 2: zero LLM calls (rule 2), tested as no network (D24)


# the source-level guards are in test_rule2_imports.py


def test_a_whole_run_passes_with_the_network_disabled(store, tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("the run tried to open a connection")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    result = run_fixture(store, tmp_path / "ameise.csv")
    assert result.written == 30


# --- the command line


def test_the_command_runs_and_reports(tmp_path, capsys):
    from stammdaten.__main__ import main

    db, out, pin = tmp_path / "run.sqlite", tmp_path / "ameise.csv", tmp_path / "pin.toml"
    pin.write_text(f'file = "{FIXTURE_PIN.file}"\nsha256 = "{FIXTURE_PIN.sha256}"\n', encoding="utf-8")
    code = main(["run", "--input", str(FIXTURE), "--pin", str(pin), "--db", str(db), "--out", str(out),
                 "--by", "tester"])

    assert code == 0 and out.exists()
    printed = capsys.readouterr().out
    assert "read 31, accepted 30, rejected 1, held 0, written 30, rejected at export 0" in printed
    events = Store.open(db).stage_events()
    assert [e.stage for e in events][-1] == "run"


def test_the_command_exits_non_zero_on_a_wrong_hash(tmp_path, capsys):
    from stammdaten.__main__ import main

    pin = tmp_path / "pin.toml"
    pin.write_text(f'file = "{FIXTURE.name}"\nsha256 = "{"0" * 64}"\n', encoding="utf-8")
    code = main(["run", "--input", str(FIXTURE), "--pin", str(pin), "--db", str(tmp_path / "run.sqlite"),
                 "--out", str(tmp_path / "ameise.csv"), "--by", "tester"])

    assert code == 1
    assert "SHA-256" in capsys.readouterr().err


def run_command(tmp_path, *extra, input_path=FIXTURE):
    """Run the command on `input_path`, pinned to that file as it stands."""
    from stammdaten.__main__ import main

    pin = tmp_path / "pin.toml"
    sha256 = hashlib.sha256(input_path.read_bytes()).hexdigest() if input_path.exists() else "0" * 64
    pin.write_text(f'file = "{input_path.name}"\nsha256 = "{sha256}"\n', encoding="utf-8")
    db = tmp_path / "run.sqlite"
    args = ["run", "--input", str(input_path), "--pin", str(pin), "--db", str(db),
            "--out", str(tmp_path / "ameise.csv"), "--by", "tester", *extra]
    return main(args), db


def failed_batches(db):
    conn = sqlite3.connect(db)
    try:
        return conn.execute("SELECT status FROM batches").fetchall()
    finally:
        conn.close()


# #33 review: the likely first-run mistakes end in one line and exit 1, not a traceback.


def test_the_command_reports_a_missing_input_file(tmp_path, capsys):
    code, db = run_command(tmp_path, input_path=tmp_path / "missing.xlsx")

    assert code == 1
    assert capsys.readouterr().err.startswith("Run failed (FileNotFoundError): ")
    assert failed_batches(db) == [("failed",)]


def test_the_command_reports_an_unconfirmed_mapping(tmp_path, capsys):
    unconfirmed = tmp_path / "wago.toml"
    unconfirmed.write_text(WAGO_TOML.read_text(encoding="utf-8").replace('confirmed_by = "Marcos"', 'confirmed_by = ""'),
                           encoding="utf-8")
    code, db = run_command(tmp_path, "--mapping", str(unconfirmed))

    assert code == 1
    assert "not confirmed" in capsys.readouterr().err
    assert failed_batches(db) == [("failed",)]


def test_the_command_runs_on_the_stored_mapping(tmp_path, capsys):
    run_command(tmp_path)  # confirms A's mapping file into the store
    code, db = run_command(tmp_path, "--stored-mapping")
    assert code == 0
    assert "read 31, accepted 30, rejected 1, held 0, written 30" in capsys.readouterr().out
    assert len(Store.open(db).mappings("WAGO")) == 1


def test_the_command_reports_no_stored_mapping(tmp_path, capsys):
    code, db = run_command(tmp_path, "--stored-mapping")
    assert code == 1
    assert capsys.readouterr().err.startswith("Run failed (UnconfirmedMapping): WAGO has no Supplier Mapping")
    assert failed_batches(db) == [("failed",)]


def test_the_command_takes_a_mapping_file_or_the_stored_mapping_not_both(tmp_path):
    with pytest.raises(SystemExit):
        run_command(tmp_path, "--mapping", str(WAGO_TOML), "--stored-mapping")


def test_the_command_reports_a_file_the_reader_refuses(tmp_path, capsys):
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active.append(["Artikelnummer"])
    wb.active.append(["A-1", "stray"])
    bad = tmp_path / "bad.xlsx"
    wb.save(bad)
    code, db = run_command(tmp_path, input_path=bad)

    assert code == 1
    assert capsys.readouterr().err.startswith("Run failed (ValueError): bad.xlsx Sheet!B2: value under no header")
    assert failed_batches(db) == [("failed",)]


def test_a_bug_still_ends_in_a_traceback(tmp_path, monkeypatch):
    # Only the run's refusals are reported in one line; a programming error keeps its traceback.
    monkeypatch.setattr(pipeline, "process_rows", lambda *a: None.accepted)
    with pytest.raises(AttributeError):
        run_command(tmp_path)


# --- criterion 3: A's identifier exact match at 100 % on the real file (D16 item 5)


EXPORTED_FIELDS = {"Artikelnummer (Lieferant)": "supplier_article_number", "HAN": "manufacturer_part_number",
                   "GTIN": "gtin"}


@needs_v0926
def test_identifier_exact_match_on_v0926_is_100_percent(store, tmp_path):
    out = tmp_path / "ameise.csv"
    run(store, supplier="WAGO", input_path=V0926, pin=load_pin(SOURCE_TOML), mapping_file=WAGO_TOML,
        out_path=out, started_by="tester")

    with GROUND_TRUTH.open(encoding="utf-8", newline="") as f:
        truth = list(csv.DictReader(f))
    # Read back with Python's csv module, not the Exporter's code (global rule 1).
    with out.open(encoding="utf-8", newline="") as f:
        exported = [{EXPORTED_FIELDS[k]: v for k, v in row.items() if k in EXPORTED_FIELDS}
                    for row in csv.DictReader(f, delimiter=";")]

    result = identifier_exact_match(truth, exported)
    assert result.total == 31
    assert result.misses == []
    assert result.rate == 1.0


@needs_v0926
def test_export_warnings_on_v0926_match_what_the_real_import_reported(store, tmp_path):
    """Anchored on Ameise's own warnings log from the import of 10.11.2026
    (docs/ameise-format.md, [Import]): 21 names cut to 255 characters and 676
    empty weights converted to 0, counted by Ameise, not by the Exporter."""
    out = tmp_path / "ameise.csv"
    run(store, supplier="WAGO", input_path=V0926, pin=load_pin(SOURCE_TOML), mapping_file=WAGO_TOML,
        out_path=out, started_by="tester")

    warnings = [e.payload for e in store.stage_events() if e.stage == "export_warning"]
    [export] = [e.payload for e in store.stage_events() if e.stage == "export"]
    assert sum(w["rule"] == "name.cut_at_255" for w in warnings) == 21
    assert sum(w["rule"] == "weight.empty_becomes_zero" for w in warnings) == 676
    assert (export["name_cut"], export["weight_empty"]) == (21, 676)
