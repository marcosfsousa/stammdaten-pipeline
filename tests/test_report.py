"""The log report (#67, D37): for a run, and for one article's Netto-EK in it,
where the value came from. Built by code from the stage events and provenance
only (rule 6), and read-only: it opens no batch and writes no row.

The runs are real runs through the pipeline: the WAGO fixture under A's mapping
file, variants of it for later runs, and B through propose (a fake LLM),
confirm (a scripted human) and run, for the mapping link back to the proposal."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from stammdaten import pipeline, propose, report
from stammdaten.__main__ import main
from stammdaten.ameise import Problem
from stammdaten.eval import generator_b
from stammdaten.pipeline import Pin, run
from stammdaten.record import FieldKind, PriceCells, Source
from stammdaten.report import ReportRefused
from stammdaten.store import Store

from test_b_end_to_end import CountingLLM, confirm_b, run_b

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/wago_v0926_fixture.xlsx"
WAGO_TOML = ROOT / "src/stammdaten/suppliers/wago_v0926.toml"
ARTICLE = "2000-1407"  # the fixture's row 2: Listenpreis 17.31 (F2) per "100" (G2)
PRICE_HEADER = "Listenpreis pro Preiseinheit"
PER_HEADER = "Preiseinheit"


def pin_of(path):
    return Pin(path.name, hashlib.sha256(path.read_bytes()).hexdigest())


def variant(tmp_path, name, cells):
    """A copy of the fixture under its own name, with some cells of sheet 0926 changed."""
    workbook = openpyxl.load_workbook(FIXTURE)
    sheet = workbook["0926"]
    for ref, value in cells.items():
        sheet[ref] = value
    path = tmp_path / name / FIXTURE.name
    path.parent.mkdir()
    workbook.save(path)
    return path


def run_wago(store, tmp_path, input_path=FIXTURE, currency="EUR"):
    return run(store, supplier="WAGO", input_path=input_path, pin=pin_of(input_path), mapping_file=WAGO_TOML,
               out_path=tmp_path / "out" / "ameise.csv", started_by="tester", currency=currency)


def rows_in(store):
    tables = [t for (t,) in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {t: store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


def strip_cells(store, batch_id):
    """Make a run look as if it ran before #66: no price cells, no accepted keys."""
    store.conn.execute("UPDATE article_fields SET raw = NULL WHERE field = 'net_purchase_price'")
    for pid, new in store.conn.execute("SELECT id, new FROM provenance WHERE field = 'net_purchase_price'").fetchall():
        state = json.loads(new)
        state.pop("raw", None)
        store.conn.execute("UPDATE provenance SET new = ? WHERE id = ?",
                           (json.dumps(state, sort_keys=True, separators=(",", ":")), pid))
    store.conn.execute("DELETE FROM accepted_records WHERE batch_id = ?", (batch_id,))
    store.conn.commit()


# --- which run


def test_the_latest_finished_run_is_the_default(store, tmp_path, monkeypatch):
    first = run_wago(store, tmp_path).batch_id

    def refuse(*args, **kwargs):
        raise ValueError("export refused")

    monkeypatch.setattr(pipeline, "_export", refuse)
    with pytest.raises(ValueError):
        run_wago(store, tmp_path)  # logged `normalise`, then failed

    assert report.latest_run(store, "WAGO") == first


def test_no_finished_run_is_refused(store):
    with pytest.raises(ReportRefused, match="no finished run for WAGO"):
        report.latest_run(store, "WAGO")


def test_a_batch_that_is_no_run_of_the_supplier_is_refused(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id
    with pytest.raises(ReportRefused, match="is no run of B"):
        report.run_summary(store, "B", batch)
    with pytest.raises(ReportRefused, match="is no run of WAGO"):
        report.run_summary(store, "WAGO", "batch-99")
    with pytest.raises(ReportRefused, match="is no run of B"):
        report.price_chain(store, "B", batch, ARTICLE)


# --- the run


def test_the_run_summary_is_counted_from_the_runs_events(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id

    s = report.run_summary(store, "WAGO", batch)

    assert (s.batch_id, s.supplier, s.started_by, s.status) == (batch, "WAGO", "tester", "finished")
    assert s.started_at and s.finished_at
    assert (s.file, s.sha256, s.pin_match) == (FIXTURE.name, pin_of(FIXTURE).sha256, True)
    assert (s.sheet, s.rows_read) == ("0926", 31)
    assert (s.mapping_version, s.confirmed_by, s.confirmed_at) == (1, "Marcos", "2026-10-22")
    assert s.counts == {"read": 31, "accepted": 30, "rejected": 1, "held": 0, "written": 30,
                        "rejected_at_export": 0}
    assert s.rejections == {("name", "name.missing"): 1}
    assert s.export_rejections == {}
    assert s.export_warnings == {("weight", "weight.empty_becomes_zero"): 4}
    assert s.export_file == str(tmp_path / "out" / "ameise.csv")
    assert s.export_sha256 == hashlib.sha256((tmp_path / "out" / "ameise.csv").read_bytes()).hexdigest()
    assert s.export_problems == 0


def test_a_failed_run_is_summarised_as_far_as_it_logged(store, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise ValueError("export refused")

    monkeypatch.setattr(pipeline, "_export", refuse)
    with pytest.raises(ValueError):
        run_wago(store, tmp_path)
    batch = store.conn.execute("SELECT batch_id FROM batches").fetchone()[0]

    s = report.run_summary(store, "WAGO", batch)

    assert s.status == "failed"
    assert s.rows_read == 31 and s.rejections == {("name", "name.missing"): 1}
    assert (s.counts, s.export_file, s.export_sha256, s.export_problems) == (None, None, None, None)


# --- one article's Netto-EK


def test_an_exported_article_has_the_full_chain(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id

    c = report.price_chain(store, "WAGO", batch, ARTICLE)

    assert (c.supplier, c.article, c.batch_id, c.status, c.reasons) == ("WAGO", ARTICLE, batch, "exported", ())
    w = c.written
    assert (w.batch_id, w.change, w.previous) == (batch, "new", None)
    assert w.value == Decimal("0.1731")
    assert w.source == Source(FIXTURE.name, "0926", "F", 2)
    assert w.cells == PriceCells(17.31, "100", "G")
    assert w.kind is FieldKind.RULE
    assert w.file_sha256 == pin_of(FIXTURE).sha256
    m = w.mapping
    assert (m.version, m.confirmed_by, m.confirmed_at) == (1, "Marcos", "2026-10-22")
    assert (m.price_header, m.per_header) == (PRICE_HEADER, PER_HEADER)
    assert m.confirmation is None  # confirmed from a mapping file: no proposal behind it


def test_a_value_left_unchanged_names_the_run_that_wrote_it(store, tmp_path):
    first = run_wago(store, tmp_path).batch_id
    second = run_wago(store, tmp_path).batch_id

    c = report.price_chain(store, "WAGO", second, ARTICLE)

    assert (c.batch_id, c.status) == (second, "exported")
    assert (c.written.batch_id, c.written.change) == (first, "new")


def test_a_later_change_does_not_rewrite_an_earlier_runs_chain(store, tmp_path):
    first = run_wago(store, tmp_path).batch_id
    second = run_wago(store, tmp_path, variant(tmp_path, "v2", {"F2": 18.31})).batch_id

    earlier = report.price_chain(store, "WAGO", first, ARTICLE)
    later = report.price_chain(store, "WAGO", second, ARTICLE)

    assert (earlier.written.batch_id, earlier.written.value, earlier.written.cells.price) == (
        first, Decimal("0.1731"), 17.31)
    assert (later.written.batch_id, later.written.change, later.written.previous) == (second, "changed", "0.1731")
    assert (later.written.value, later.written.cells.price) == (Decimal("0.1831"), 18.31)
    assert later.written.file_sha256 != earlier.written.file_sha256


def test_a_price_stored_before_66_has_no_cells_and_the_next_run_records_them(store, tmp_path):
    first = run_wago(store, tmp_path).batch_id
    strip_cells(store, first)
    second = run_wago(store, tmp_path).batch_id

    before = report.price_chain(store, "WAGO", first, ARTICLE)
    after = report.price_chain(store, "WAGO", second, ARTICLE)

    assert before.status == "not_recorded"  # no accepted keys stored for the run
    assert (before.written.batch_id, before.written.cells) == (first, None)
    assert after.status == "exported"
    assert (after.written.batch_id, after.written.change, after.written.previous) == (second, "cells_recorded", None)
    assert (after.written.value, after.written.cells) == (Decimal("0.1731"), PriceCells(17.31, "100", "G"))


def test_an_article_the_run_did_not_accept_has_no_chain(store, tmp_path):
    run_wago(store, tmp_path)
    second = run_wago(store, tmp_path, variant(tmp_path, "v2", {"B2": None})).batch_id  # name.missing

    c = report.price_chain(store, "WAGO", second, ARTICLE)

    assert (c.status, c.written) == ("not_accepted", None)


def test_an_article_rejected_at_export_keeps_its_chain_and_names_the_rule(store, tmp_path):
    batch = run_wago(store, tmp_path, currency="CHF").batch_id

    c = report.price_chain(store, "WAGO", batch, ARTICLE)

    rules = tuple(e.payload["rule"] for e in store.stage_events()
                  if e.stage == "export_reject" and e.payload["supplier_article_number"] == ARTICLE)
    assert rules  # the anchor: what the Exporter logged
    assert (c.status, c.reasons) == ("rejected_at_export", rules)
    assert c.written.batch_id == batch


def test_an_article_the_run_did_not_finish_is_not_called_exported(store, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise ValueError("export refused")

    monkeypatch.setattr(pipeline, "_export", refuse)
    with pytest.raises(ValueError):
        run_wago(store, tmp_path)
    batch = store.conn.execute("SELECT batch_id FROM batches").fetchone()[0]

    assert report.price_chain(store, "WAGO", batch, ARTICLE).status == "not_exported"


def refuse_the_export_check(monkeypatch):
    """The check logs `export_check` with a problem, then the run raises and
    deletes the .tmp: the CSV is never written (pipeline._export)."""
    monkeypatch.setattr(pipeline, "check_ameise_file", lambda path: [Problem(2, "Netto-EK", "planted")])


def test_an_export_the_check_refused_is_not_called_written(store, tmp_path, monkeypatch):
    """PR #96 review: an earlier run's CSV may still sit at the path."""
    run_wago(store, tmp_path)
    refuse_the_export_check(monkeypatch)
    with pytest.raises(pipeline.ExportInvalid):
        run_wago(store, tmp_path)
    [refused] = [b for (b,) in store.conn.execute("SELECT batch_id FROM batches WHERE status = 'failed'")]

    s = report.run_summary(store, "WAGO", refused)
    c = report.price_chain(store, "WAGO", refused, ARTICLE)
    text = report.render(s, c)

    assert (s.export_file, s.export_sha256, s.export_problems) == (None, None, 1)
    assert c.status == "export_refused"
    assert "- Ameise-Datei: nicht geschrieben, die Exportprüfung hat 1 Problem gefunden" in text
    assert str(tmp_path / "out" / "ameise.csv") not in text
    assert "in die Ameise-Datei geschrieben." not in text
    assert (f"- Lauf {refused} hat den Artikel übernommen, die Exportprüfung hat die Ameise-Datei aber verworfen; "
            "sie wurde nicht geschrieben.") in text


def test_the_order_of_runs_does_not_rest_on_rowids(store, tmp_path):
    """PR #96 review: `VACUUM` may renumber the rowids of `batches`; the chain
    takes runs in the order they were started."""
    first = run_wago(store, tmp_path).batch_id
    second = run_wago(store, tmp_path, variant(tmp_path, "v2", {"F2": 18.31})).batch_id
    store.conn.execute("UPDATE batches SET rowid = 1000 WHERE batch_id = ?", (first,))  # renumbered
    store.conn.commit()

    assert report.price_chain(store, "WAGO", first, ARTICLE).written.value == Decimal("0.1731")
    assert report.price_chain(store, "WAGO", second, ARTICLE).written.value == Decimal("0.1831")


def test_an_article_never_stored_is_refused(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id
    with pytest.raises(ReportRefused, match="no-such-article"):
        report.price_chain(store, "WAGO", batch, "no-such-article")


def test_the_report_writes_nothing(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id
    before = rows_in(store)

    report.render(report.run_summary(store, "WAGO", batch), report.price_chain(store, "WAGO", batch, ARTICLE))

    assert rows_in(store) == before and store.batch_id is None


# --- B: the mapping link back to the proposal


class LoggingLLM(CountingLLM):
    """Logs an `llm_call` as GroqLLM does, so the report can name the model."""

    def __init__(self, store, key):
        super().__init__(store, key)
        self.store = store

    def complete_json(self, *, prompt_version, messages, schema):
        self.store.log_stage("llm_call", {"model": "test/model", "prompt_version": prompt_version,
                                          "outcome": "valid", "request_id": "req_1"})
        return super().complete_json(prompt_version=prompt_version, messages=messages, schema=schema)


@pytest.fixture
def supplier_b(tmp_path, monkeypatch, request):
    workbook = generator_b.write(generator_b.SEED, tmp_path / "supplier_b")
    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")
    monkeypatch.setattr(CountingLLM, "made", [])
    monkeypatch.chdir(request.config.rootpath)
    db, out = tmp_path / "stammdaten.sqlite", tmp_path / "out"
    assert propose.main(["--supplier", "B", "--input", str(workbook), "--db", str(db), "--by", "tester"],
                        llm_factory=LoggingLLM) == 0
    assert confirm_b(db) == 0
    assert run_b(workbook, db, out / "one.csv") == 0
    return db


def test_a_mapping_from_a_confirmation_goes_back_to_the_proposal(supplier_b):
    store = Store.open(supplier_b)
    batch = report.latest_run(store, "B")
    article = store.accepted_keys(batch, "B")[0]
    events = store.stage_events()
    [confirmation] = [e for e in events if e.stage == "mapping_confirmation"]
    [call] = [e for e in events if e.stage == "llm_call"]
    proposed = {e.payload["column"]: e.payload for e in events if e.stage == "mapping_proposal"}

    m = report.price_chain(store, "B", batch, article).written.mapping

    assert (m.version, m.confirmed_by, m.price_header, m.per_header) == (1, "marcos", "Preis", "Preismenge")
    k = m.confirmation
    assert (k.batch_id, k.proposal_batch) == (confirmation.batch_id, confirmation.payload["proposal_batch"])
    assert call.batch_id == k.proposal_batch
    assert (k.model, k.prompt_version) == ("test/model", proposed["Preis"]["prompt_version"])
    assert [(r.column, r.proposed, r.chosen, r.corrected, r.confidence) for r in k.reviews] == [
        ("Preis", "net_purchase_price", "net_purchase_price", False, proposed["Preis"]["confidence"]),
        ("Preismenge", "net_purchase_price.per", "net_purchase_price.per", False,
         proposed["Preismenge"]["confidence"]),
    ]
    store.conn.close()


def test_a_held_article_has_no_chain(supplier_b):
    store = Store.open(supplier_b)
    batch = report.latest_run(store, "B")
    [held, *_] = [e.payload["supplier_article_number"] for e in store.stage_events()
                  if e.batch_id == batch and e.stage == "value_review_pending"]

    c = report.price_chain(store, "B", batch, held)

    assert (c.status, c.written) == ("held", None)
    store.conn.close()


def test_only_the_confirmation_that_stored_the_version_counts(supplier_b):
    """A failed confirmation leaves its `mapping_review` events in a failed
    batch (D30); neither they nor a confirmation event in a failed batch are
    the reviews behind the mapping."""
    store = Store.open(supplier_b)
    batch = report.latest_run(store, "B")
    article = store.accepted_keys(batch, "B")[0]
    before = report.price_chain(store, "B", batch, article).written.mapping.confirmation
    store.open_batch("someone")
    store.log_stage("mapping_review", {"supplier": "B", "proposal_batch": "p", "prompt_version": "x",
                                       "column": "Preis", "proposed": "weight", "confidence": 0.1,
                                       "chosen": "weight", "corrected": True})
    store.log_stage("mapping_confirmation", {"supplier": "B", "version": 1, "confirmed_by": "someone",
                                             "confirmed_at": "now", "proposal_batch": "p"})
    store.close_batch("failed")

    after = report.price_chain(store, "B", batch, article).written.mapping.confirmation

    assert after == before and after.proposal_batch != "p"
    store.conn.close()


# --- the text an owner reads (German, D15 amendment)


def test_the_report_is_german_and_names_every_link(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id

    text = report.render(report.run_summary(store, "WAGO", batch), report.price_chain(store, "WAGO", batch, ARTICLE))
    lines = text.splitlines()

    assert lines[0] == f"# Herkunftsbericht: Lauf {batch}, Lieferant WAGO"
    for line in [
        f"- Gelesene Datei: {FIXTURE.name}, Blatt 0926, 31 Zeilen",
        f"- SHA-256: {pin_of(FIXTURE).sha256} (stimmt mit dem hinterlegten Prüfwert überein)",
        "- Lieferanten-Zuordnung: Version 1, bestätigt von Marcos am 22.10.2026",
        "- Ergebnis: 31 gelesen, 30 übernommen, 1 abgelehnt, 0 zur Werteprüfung zurückgehalten, "
        "30 in die Ameise-Datei geschrieben, 0 beim Export abgelehnt",
        "  - name.missing (Feld name): 1",
        "  - weight.empty_becomes_zero (Feld weight): 4",
        f"## Netto-EK von Artikel {ARTICLE}",
        "- Wert: 0,1731",
        f"- Herkunft: Datei {FIXTURE.name}, Blatt 0926, Zelle F2",
        "- Gelesene Zellen: Preis F2 = 17,31 (Zahlenzelle), Preiseinheit G2 = „100“ (Textzelle)",
        "- Art des Werts: durch eine Regel abgeleitet",
        f"- Geschrieben von Lauf {batch}: erstmals gespeichert",
        f"- Preis aus Spalte „{PRICE_HEADER}“ (F), Preiseinheit aus Spalte „{PER_HEADER}“ (G)",
        "- Zuordnung: Version 1, bestätigt von Marcos am 22.10.2026",
        "- Die Zuordnung stammt aus einer Zuordnungsdatei; ein Zuordnungsvorschlag ist nicht protokolliert.",
    ]:
        assert line in lines, line
    assert "Welche Regel den Wert berechnet hat und in welchem Programmstand, ist nicht protokolliert" in text


def test_a_run_from_before_value_review_has_no_held_count(store, tmp_path):
    """A run before #17 logged no `held` (found on the author's store)."""
    batch = run_wago(store, tmp_path).batch_id
    [(pid, payload)] = store.conn.execute(
        "SELECT id, payload FROM stage_events WHERE stage = 'run' AND batch_id = ?", (batch,)).fetchall()
    payload = json.loads(payload)
    del payload["held"]
    store.conn.execute("UPDATE stage_events SET payload = ? WHERE id = ?", (json.dumps(payload), pid))

    text = report.render(report.run_summary(store, "WAGO", batch))

    assert ("- Ergebnis: 31 gelesen, 30 übernommen, 1 abgelehnt, 30 in die Ameise-Datei geschrieben, "
            "0 beim Export abgelehnt") in text
    assert "- Zur Werteprüfung zurückgehaltene Zeilen: nicht protokolliert (Lauf vor der Werteprüfung)" in text


def test_an_unchanged_value_says_so_in_the_text(store, tmp_path):
    first = run_wago(store, tmp_path).batch_id
    second = run_wago(store, tmp_path).batch_id

    text = report.render(report.run_summary(store, "WAGO", second), report.price_chain(store, "WAGO", second, ARTICLE))

    assert f"- Geschrieben von Lauf {first}: erstmals gespeichert" in text
    assert (f"Lauf {second} hat den Artikel übernommen und den Wert nicht geändert. "
            f"Die Herkunft unten ist die des Laufs {first}.") in text


def test_recorded_cells_are_not_shown_as_a_price_change(store, tmp_path):
    first = run_wago(store, tmp_path).batch_id
    strip_cells(store, first)
    second = run_wago(store, tmp_path).batch_id

    before = report.render(report.run_summary(store, "WAGO", first), report.price_chain(store, "WAGO", first, ARTICLE))
    after = report.render(report.run_summary(store, "WAGO", second), report.price_chain(store, "WAGO", second, ARTICLE))

    assert "- Gelesene Zellen: nicht erfasst (gespeichert vor der Zellenerfassung)" in before
    assert "Ob dieser Lauf den Artikel übernommen hat, ist nicht protokolliert" in before
    assert f"- Geschrieben von Lauf {second}: Zellen nachgetragen, Wert unverändert" in after
    assert "geändert (vorher" not in after


def test_a_changed_price_shows_the_previous_value(store, tmp_path):
    run_wago(store, tmp_path)
    second = run_wago(store, tmp_path, variant(tmp_path, "v2", {"F2": 18.31})).batch_id

    text = report.render(report.run_summary(store, "WAGO", second), report.price_chain(store, "WAGO", second, ARTICLE))

    assert f"- Geschrieben von Lauf {second}: geändert (vorher 0,1731)" in text


def test_the_proposal_link_explains_confidence(supplier_b):
    store = Store.open(supplier_b)
    batch = report.latest_run(store, "B")
    article = store.accepted_keys(batch, "B")[0]

    text = report.render(report.run_summary(store, "B", batch), report.price_chain(store, "B", batch, article))

    assert "- Vorgeschlagen vom Sprachmodell test/model (Prompt column-mapping/1)" in text
    assert "„Preis“ → net_purchase_price, Konfidenz" in text
    assert "Konfidenz ist der Anteil der Zellen einer Spalte, die die Prüfung des Zielfelds bestehen" in text
    assert "von marcos übernommen" in text
    store.conn.close()


@pytest.mark.parametrize("stored, shown", [
    ("2026-10-28T20:05:06+00:00", "28.10.2026, 20:05 UTC"),
    ("2026-11-16T15:04:44+01:00", "16.11.2026, 14:04 UTC"),  # another offset, shown in UTC
    ("2026-10-22", "22.10.2026"),  # a mapping file's confirmed_on
    (None, "nicht protokolliert"),
    ("gestern", "gestern"),  # not a date: shown as stored
])
def test_dates_are_shown_the_german_way(stored, shown):
    assert report.when(stored) == shown


def test_the_run_line_shows_german_dates(store, tmp_path):
    batch = run_wago(store, tmp_path).batch_id
    s = report.run_summary(store, "WAGO", batch)

    text = report.render(s)

    assert s.started_at.startswith("2026-10-20T17:00:")  # the test clock
    assert "- Gestartet von tester am 20.10.2026, 17:00 UTC; beendet am 20.10.2026, 17:00 UTC; Status: abgeschlossen" in text


@pytest.mark.parametrize("confidence, shown", [
    (1.0, "100,0 %"),
    (0.999613526570048, "99,9 %"),  # Kaiser's Preis: 2 of 5,175 cells fail, so never shown as 100 %
    (0.965, "96,5 %"),
    (0.0, "0,0 %"),
    (None, "keine"),
])
def test_confidence_is_rounded_down(confidence, shown):
    assert report.percent(confidence) == shown


@pytest.mark.parametrize("status, sentence", [
    ("held", "zur Werteprüfung zurückgehalten"),
    ("not_accepted", "nicht übernommen"),
])
def test_an_article_without_a_chain_says_why(status, sentence):
    chain = report.PriceChain("WAGO", ARTICLE, "batch-1", status, (), None)
    assert sentence in report.render_chain(chain)


# --- the command


def test_the_command_prints_the_report(tmp_path, capsys):
    db = tmp_path / "stammdaten.sqlite"
    disk = Store.open(db)
    batch = run_wago(disk, tmp_path).batch_id
    disk.conn.close()

    assert main(["report", "--supplier", "WAGO", "--article", ARTICLE, "--db", str(db)]) == 0

    out = capsys.readouterr().out
    assert out.startswith(f"# Herkunftsbericht: Lauf {batch}, Lieferant WAGO")
    assert f"## Netto-EK von Artikel {ARTICLE}" in out


def test_the_command_writes_a_utf8_file_with_lf(tmp_path, capsys):
    db = tmp_path / "stammdaten.sqlite"
    disk = Store.open(db)
    batch = run_wago(disk, tmp_path).batch_id
    disk.conn.close()
    out = tmp_path / "bericht.md"

    assert main(["report", "--supplier", "WAGO", "--batch", batch, "--db", str(db), "--out", str(out)]) == 0

    data = out.read_bytes()
    assert b"\r\n" not in data and "Prüfwert".encode("utf-8") in data
    assert "## Netto-EK" not in data.decode("utf-8")  # no --article, no chain


def test_the_command_refuses_a_missing_store_without_creating_one(tmp_path, capsys):
    db = tmp_path / "none.sqlite"

    assert main(["report", "--supplier", "WAGO", "--db", str(db)]) == 1

    assert not db.exists()
    assert "Report refused" in capsys.readouterr().err


@pytest.mark.parametrize("damage, named", [
    ("DELETE FROM supplier_mappings", "ValueError"),  # the logged version is not stored
    ("UPDATE stage_events SET payload = json_remove(payload, '$.sheet') WHERE stage = 'read'", "KeyError"),
])
def test_the_command_refuses_a_log_it_cannot_read_without_a_traceback(tmp_path, capsys, damage, named):
    """PR #96 review: an unreadable log refuses the report, it doesn't crash it."""
    db = tmp_path / "stammdaten.sqlite"
    disk = Store.open(db)
    run_wago(disk, tmp_path)
    disk.conn.execute(damage)
    disk.conn.commit()
    disk.conn.close()

    assert main(["report", "--supplier", "WAGO", "--article", ARTICLE, "--db", str(db)]) == 1

    err = capsys.readouterr().err
    assert err.startswith(f"Report refused ({named}): ") and "Traceback" not in err


def test_the_command_refuses_an_unknown_article(tmp_path, capsys):
    db = tmp_path / "stammdaten.sqlite"
    disk = Store.open(db)
    run_wago(disk, tmp_path)
    disk.conn.close()

    assert main(["report", "--supplier", "WAGO", "--article", "nope", "--db", str(db)]) == 1
    assert "nope" in capsys.readouterr().err
