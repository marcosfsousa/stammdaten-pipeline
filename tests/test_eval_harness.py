"""The eval's exit code (#12, D16 item 5, D25): non-zero when identifier exact
match is below 100 % for any Supplier, when a run is refused, or when an input
is missing. Run on the WAGO fixture and on B from the generator; the eval on
V0926 stays manual. With the LLM step (#18, D32), B's proposal is the real
Groq response recorded in #14, replayed with self-reports added; nothing is sent."""

import csv
import hashlib
import json
import tomllib
from collections import Counter
from pathlib import Path

import openpyxl
import pytest

from stammdaten.__main__ import main
from stammdaten.eval import generator_b, harness
from stammdaten.eval.__main__ import main as eval_main
from stammdaten.eval.harness import Supplier
from stammdaten.eval.metrics import assignments
from stammdaten.llm import GroqLLM, HttpResponse
from stammdaten.mapping import NONE, Column, Missing, load_mapping_file
from stammdaten.propose import ProposalRefused, propose_mapping
from stammdaten.reader import read_xlsx
from stammdaten.store import Store

from test_llm import Replay, response_of
from test_propose import FakeLLM, answer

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


@pytest.mark.parametrize("line", ["corrected_by_band", "rejections", "llm"])
def test_metrics_with_no_source_are_reported_as_not_measured(tmp_path, monkeypatch, line):
    # no LLM step in `python -m stammdaten eval`, and A has no file of expected Rejections (D32)
    _, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path)])
    assert report["suppliers"][0][line].startswith("not measured")


def test_the_review_share_is_measured_for_a_supplier_with_nothing_held(tmp_path, monkeypatch):
    _, report = run_eval(tmp_path, monkeypatch, [supplier(tmp_path)])
    [wago] = report["suppliers"]
    share = wago["review_share"]
    assert (share["matched"], share["total"], share["rate"]) == (0, wago["counts"]["read"], 0.0)
    assert len(wago["runs"]) == 1  # nothing held, so no second run


# --- A and B with the LLM step (#18, D32) --------------------------------------

B_PIN = ROOT / "src/stammdaten/eval/ground_truth/supplier_b.source.toml"
B_TOML = ROOT / "src/stammdaten/suppliers/supplier_b.toml"
HELD = {7, 85, 132, 238, 302}  # B's rows with a GTIN that lost its leading zero (D27, D31)


@pytest.fixture
def b_dir(tmp_path):
    generator_b.write(generator_b.SEED, tmp_path / "supplier_b")
    return tmp_path / "supplier_b"


def b_supplier(b_dir, **overrides):
    values = {"input": b_dir / generator_b.file_name(generator_b.SEED), "pin": B_PIN, "mapping": B_TOML,
              "ground_truth": b_dir / "ground_truth.csv",
              "expected_rejections": b_dir / "expected_rejections.csv", **overrides}
    return Supplier("B", **values)


def truth_answer(mapping_file):
    """An LLM answer that proposes exactly the mapping file's columns."""
    targets = {}
    for header, fields in assignments(load_mapping_file(mapping_file)[0]).items():
        [targets[header]] = fields or {NONE}
    return answer(targets)


def proposer(llms):
    """Proposes through propose_mapping (LLM side), with an LLM per Supplier name."""
    def propose(store, name, headers, rows):
        return propose_mapping(store, llms[name](store), name, headers, rows)
    return propose


def recorded_with_self_reports():
    """B's real response (`valid.json`, recorded in #14, again in #62: `Preismenge` proposed as none),
    MODIFIED: each answer gets the self-report #15's schema requires, which the #14
    prompt didn't ask for. Status, headers, request ID and usage stay as recorded."""
    recorded = response_of("valid")
    body = json.loads(recorded.body)
    content = json.loads(body["choices"][0]["message"]["content"])
    for m in content["mappings"]:
        m["self_report"] = "high"
    body["choices"][0]["message"]["content"] = json.dumps(content, ensure_ascii=False)
    return HttpResponse(status=recorded.status, headers=recorded.headers, body=json.dumps(body).encode("utf-8"))


RECORDED = proposer({"B": lambda store: GroqLLM(store, "not-a-key", transport=Replay(recorded_with_self_reports())),
                     "WAGO": lambda store: FakeLLM(truth_answer(WAGO_TOML))})


def evaluate(tmp_path, suppliers, propose=None):
    """The results as written to results.json."""
    harness.evaluate(suppliers, tmp_path / "eval", "tester", propose=propose)
    return json.loads((tmp_path / "eval" / "results.json").read_text(encoding="utf-8"))


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def rewrite_csv(path, keep=lambda row: True, change=lambda row: row):
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header, rows = reader.fieldnames, [change(dict(r)) for r in reader if keep(r)]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, header)
        writer.writeheader()
        writer.writerows(rows)


def a_repaired_row(b_dir):
    """A ground-truth row whose GTIN is a padding the rule gives (D31): 13 digits, a zero in front."""
    return next(r for r in read_rows(b_dir / "ground_truth.csv") if r["gtin"].startswith("02"))


def test_b_without_the_llm_reviews_its_held_rows_and_scores_every_metric(tmp_path, b_dir):
    report = evaluate(tmp_path, [b_supplier(b_dir)])
    assert report["passed"]
    [b] = report["suppliers"]
    assert [(r["read"], r["accepted"], r["rejected"], r["held"], r["written"]) for r in b["runs"]] == [
        (400, 361, 34, 5, 361), (400, 366, 34, 0, 366)]
    assert (b["identifier_exact_match"]["matched"], b["identifier_exact_match"]["total"]) == (366, 366)
    assert (b["review_share"]["matched"], b["review_share"]["total"]) == (5, 400)
    review = b["value_review"]
    assert (review["corrected"]["matched"], review["corrected"]["total"]) == (0, 5)
    assert sorted(d for d, _ in review["decisions"].values()) == ["accepted"] * 5
    assert review["decided_by"] == "eval:tester"
    rejections = b["rejections"]
    assert (rejections["matched"], rejections["total"], rejections["missing"], rejections["unexpected"]) == (
        34, 34, [], [])
    assert b["field_accuracy"]["no_output"] == []
    assert b["corrected_by_band"].startswith("not measured")


def test_the_proposal_is_scored_and_confirmed_from_the_truth_file(tmp_path, b_dir):
    # B's recorded Groq response (#14) proposes `Preismenge` as none: one wrong column.
    report = evaluate(tmp_path, [b_supplier(b_dir)], propose=RECORDED)
    assert report["passed"]
    [b] = report["suppliers"]
    mapping = b["mapping_accuracy"]
    assert (mapping["matched"], mapping["total"], mapping["misses"]) == (11, 12, [["Preismenge", "column"]])
    bands = b["corrected_by_band"]
    assert sum(band["total"] for band in bands["bands"]) == 9
    assert sum(band["corrected"] for band in bands["bands"]) == 0
    assert (bands["none"]["matched"], bands["none"]["total"]) == (1, 3)
    assert b["confirmation"]["confirmed_by"] == "eval:tester"
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    [confirmed] = store.mappings("B")
    assert (confirmed.state.value, confirmed.confirmed_by) == ("confirmed", "eval:tester")
    truth = load_mapping_file(B_TOML)[0]
    assert (confirmed.fields, confirmed.headers) == (truth.fields, truth.headers)
    assert (b["identifier_exact_match"]["matched"], b["rejections"]["matched"]) == (366, 34)


def test_the_llm_call_is_recorded_with_the_numbers(tmp_path, b_dir):
    [b] = evaluate(tmp_path, [b_supplier(b_dir)], propose=RECORDED)["suppliers"]
    llm = b["llm"]
    assert llm["prompt_version"] == "column-mapping/1"
    [call] = llm["calls"]
    # the recording's own request ID and usage, carried through (re-recorded in #62)
    recorded = response_of("valid")
    assert (call["model"], call["outcome"], call["request_id"]) == (
        "openai/gpt-oss-20b", "valid", recorded.headers["x-request-id"])
    assert call["usage"]["total_tokens"] == json.loads(recorded.body)["usage"]["total_tokens"]


def test_the_proposal_batch_checks_the_pin_before_reading_as_a_run_does(tmp_path, b_dir):
    [b] = evaluate(tmp_path, [b_supplier(b_dir)], propose=RECORDED)["suppliers"]
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    events = [e for e in store.stage_events() if e.batch_id == b["llm"]["proposal_batch"]]
    assert [e.stage for e in events][:2] == ["hash_check", "read"]
    assert events[0].payload["match"] is True


def test_a_and_b_with_the_llm_step(tmp_path, b_dir):
    report = evaluate(tmp_path, [supplier(tmp_path), b_supplier(b_dir)], propose=RECORDED)
    assert report["passed"]
    wago, b = report["suppliers"]
    assert wago["mapping_accuracy"]["rate"] == 1.0
    assert wago["corrected_by_band"]["none"]["total"] == 13  # A's 21 headers, 8 of them read by a field
    assert wago["rejections"].startswith("not measured")


def test_a_held_row_the_truth_pads_otherwise_is_edited(tmp_path, b_dir):
    row = a_repaired_row(b_dir)
    key, gtin14 = row["supplier_article_number"], "0" + row["gtin"]
    rewrite_csv(b_dir / "ground_truth.csv",
                change=lambda r: {**r, "gtin": gtin14} if r["supplier_article_number"] == key else r)
    [b] = evaluate(tmp_path, [b_supplier(b_dir)])["suppliers"]
    assert b["value_review"]["decisions"][key] == ["edited", gtin14]
    assert b["value_review"]["corrected"]["matched"] == 1
    assert b["passed"] and b["identifier_exact_match"]["matched"] == 366


def test_a_held_row_the_truth_leaves_out_is_rejected(tmp_path, b_dir):
    key = a_repaired_row(b_dir)["supplier_article_number"]
    rewrite_csv(b_dir / "ground_truth.csv", keep=lambda r: r["supplier_article_number"] != key)
    [b] = evaluate(tmp_path, [b_supplier(b_dir)])["suppliers"]
    assert b["value_review"]["decisions"][key] == ["rejected", None]
    assert b["passed"]  # the row is not in the ground truth, so the gate doesn't miss it
    [unexpected] = b["rejections"]["unexpected"]
    assert unexpected[1:] == ["gtin", "gtin.review_rejected"] and unexpected[0] in HELD


def test_rejections_against_the_expected_ones_do_not_gate(tmp_path, b_dir):
    dropped = read_rows(b_dir / "expected_rejections.csv")[0]
    rewrite_csv(b_dir / "expected_rejections.csv", keep=lambda r: r != dropped)
    [b] = evaluate(tmp_path, [b_supplier(b_dir)])["suppliers"]
    assert b["passed"]
    assert (b["rejections"]["matched"], b["rejections"]["total"]) == (33, 33)
    assert b["rejections"]["unexpected"] == [[int(dropped["row"]), dropped["field"], dropped["rule"]]]


def test_a_refused_proposal_fails_the_supplier_before_any_run(tmp_path, b_dir):
    def refuse(store, name, headers, rows):
        raise ProposalRefused("the answer names a column not in the source")
    report = evaluate(tmp_path, [b_supplier(b_dir)], propose=refuse)
    [b] = report["suppliers"]
    assert not report["passed"] and b["status"].startswith("refused (ProposalRefused)")
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    assert not [e for e in store.stage_events() if e.stage == "normalise"]


def test_a_confirmation_that_cannot_give_the_truth_file_fails_the_supplier(tmp_path, b_dir):
    # a truth file with a header the workbook doesn't have: no answers make the confirmed mapping equal it
    text = B_TOML.read_text(encoding="utf-8")
    assert text.count('"Warengruppe",') == 1
    other = tmp_path / "b_other.toml"
    other.write_text(text.replace('"Warengruppe",', '"Produktgruppe",'), encoding="utf-8")
    llms = {"B": lambda store: FakeLLM(truth_answer(B_TOML))}
    report = evaluate(tmp_path, [b_supplier(b_dir, mapping=other)], propose=proposer(llms))
    [b] = report["suppliers"]
    assert not report["passed"] and b["status"].startswith("refused")


def test_only_finished_confirmations_count(tmp_path):
    # D30: a failed confirmation's mapping_review events are not counted again.
    store = Store.open(tmp_path / "s.sqlite")
    for status, corrected in (("failed", True), ("finished", False)):
        store.open_batch("tester")
        store.log_stage("mapping_review", {"supplier": "B", "column": "EAN", "confidence": 0.95,
                                           "corrected": corrected})
        store.close_batch(status)
    assert harness.mapping_reviews(store, "B") == [(0.95, False)]


def test_a_missing_b_names_the_generator(tmp_path):
    b = b_supplier(tmp_path / "absent", fetch="python -m stammdaten.eval.generator_b")
    report = evaluate(tmp_path, [b])
    assert report["suppliers"][0]["status"] == "missing input"
    assert "python -m stammdaten.eval.generator_b" in harness.summary(report)


def test_the_registered_b_is_read_from_input(tmp_path):
    [b] = [s for s in harness.SUPPLIERS if s.name == "B"]
    assert b.input == ROOT / "input/supplier_b/B-Preisliste-seed13.xlsx"
    assert (b.mapping, b.pin, b.expected_rejections) == (
        B_TOML, B_PIN, ROOT / "input/supplier_b/expected_rejections.csv")
    assert load_mapping_file(b.mapping)[0].supplier == b.name
    assert "generator_b" in b.fetch


def test_b_s_truth_file_holds_the_generator_s_headers(b_dir):
    # the truth file is a copy (D32): it goes stale if the generator's columns change
    ws = openpyxl.load_workbook(b_dir / generator_b.file_name(generator_b.SEED), read_only=True)["Preisliste"]
    assert load_mapping_file(B_TOML)[0].headers == next(ws.iter_rows(max_row=1, values_only=True))


# --- python -m stammdaten.eval: the eval with the LLM step (D32) --------------

def test_the_llm_eval_needs_a_key(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    code = eval_main(["--workdir", str(tmp_path / "eval"), "--by", "tester"], env_file=tmp_path / "absent.env")
    assert code == 1 and "No key" in capsys.readouterr().err
    assert not (tmp_path / "eval").exists()


def test_the_llm_eval_proposes_every_supplier(tmp_path, monkeypatch, b_dir, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")
    monkeypatch.setattr(harness, "SUPPLIERS", [supplier(tmp_path), b_supplier(b_dir)])
    made = []

    def llm_factory(store, key):
        made.append(key)
        return GroqLLM(store, key, transport=Replay(recorded_with_self_reports())) if len(made) == 2 else \
            FakeLLM(truth_answer(WAGO_TOML))

    code = eval_main(["--workdir", str(tmp_path / "eval"), "--by", "tester"], llm_factory=llm_factory)
    report = json.loads((tmp_path / "eval" / "results.json").read_text(encoding="utf-8"))
    assert code == 0 and report["llm_step"] and made == ["not-a-key", "not-a-key"]
    assert [s["mapping_accuracy"]["basis"] for s in report["suppliers"]] == ["LLM proposal"] * 2
    out = capsys.readouterr().out
    assert "openai/gpt-oss-20b, prompt column-mapping/1" in out and "Eval passed" in out


def test_a_failing_llm_eval_exits_non_zero(tmp_path, monkeypatch, b_dir):
    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")
    monkeypatch.setattr(harness, "SUPPLIERS", [b_supplier(b_dir)])
    code = eval_main(["--workdir", str(tmp_path / "eval"), "--by", "tester"],
                     llm_factory=lambda store, key: GroqLLM(store, key, transport=Replay(response_of("http_error"))))
    report = json.loads((tmp_path / "eval" / "results.json").read_text(encoding="utf-8"))
    assert code == 1 and report["suppliers"][0]["status"].startswith("refused (LLMHTTPError)")


def test_the_llm_eval_refuses_a_used_workdir(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "stammdaten.sqlite").write_bytes(b"")
    code = eval_main(["--workdir", str(tmp_path / "eval"), "--by", "tester"],
                     llm_factory=lambda store, key: pytest.fail("no LLM for a refused eval"))
    assert code == 1 and "already holds" in capsys.readouterr().err


def test_the_pin_is_checked_before_the_proposal(tmp_path, b_dir):
    calls = []
    def propose(store, name, headers, rows):
        calls.append(name)
        return RECORDED(store, name, headers, rows)
    report = evaluate(tmp_path, [b_supplier(b_dir, pin=pin_file(tmp_path, sha256="0" * 64))], propose=propose)
    assert report["suppliers"][0]["status"].startswith("refused (PinMismatch)") and calls == []


def test_a_truth_file_the_confirmation_gives_otherwise_fails_the_supplier(tmp_path, b_dir):
    # every answer is valid, but the truth lists the headers in another order than the workbook
    text = B_TOML.read_text(encoding="utf-8")
    assert text.count('    "EAN",\n    "EAN Karton",\n') == 1
    other = tmp_path / "b_reordered.toml"
    other.write_text(text.replace('    "EAN",\n    "EAN Karton",\n', '    "EAN Karton",\n    "EAN",\n'),
                     encoding="utf-8")
    report = evaluate(tmp_path, [b_supplier(b_dir, mapping=other)], propose=RECORDED)
    assert report["suppliers"][0]["status"].startswith("refused (EvalRefused)")
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    assert store.mappings("B") == []  # refused before anything was written


def test_a_refused_supplier_leaves_no_batch_open_for_the_next(tmp_path, b_dir):
    def propose(store, name, headers, rows):
        if name == "B":
            raise ProposalRefused("refused")
        return RECORDED(store, name, headers, rows)
    report = evaluate(tmp_path, [b_supplier(b_dir), supplier(tmp_path)], propose=propose)
    assert [(s["supplier"], s["status"][:7], s["passed"]) for s in report["suppliers"]] == [
        ("B", "refused", False), ("WAGO", "ran", True)]


@pytest.mark.parametrize("absent", ["ground_truth", "expected_rejections"])
def test_any_missing_input_file_fails_the_supplier(tmp_path, b_dir, absent):
    report = evaluate(tmp_path, [b_supplier(b_dir, **{absent: tmp_path / "absent.csv"})])
    assert report["suppliers"][0]["status"] == "missing input" and not report["passed"]
    assert report["suppliers"][0]["missing"] == [str(tmp_path / "absent.csv")]


def test_the_stored_decisions_are_the_scripted_human_s(tmp_path, b_dir):
    evaluate(tmp_path, [b_supplier(b_dir)])
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    events = [e.payload for e in store.stage_events() if e.stage == "value_review"]
    assert len(events) == 5 and {e["decided_by"] for e in events} == {"eval:tester"}



# --- a step that fails closes its batch as failed, and the next Supplier runs (rule 5, #71)

def batch_statuses(tmp_path):
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    return store, [status for (status,) in store.conn.execute("SELECT status FROM batches ORDER BY rowid")]


def test_a_failing_confirmation_refuses_its_supplier_and_stores_no_mapping(tmp_path, b_dir, monkeypatch):
    # The last write fails, after the mapping is stored and confirmed (D30 amendment of 11.11.2026).
    log_stage = Store.log_stage

    def failing(self, stage, payload):
        if stage == "mapping_confirmation" and payload["supplier"] == "B":
            raise ValueError("injected failure")
        return log_stage(self, stage, payload)
    monkeypatch.setattr(Store, "log_stage", failing)
    report = evaluate(tmp_path, [b_supplier(b_dir), supplier(tmp_path)], propose=RECORDED)
    b, wago = report["suppliers"]
    assert b["status"] == "refused (ValueError): injected failure" and not b["passed"]
    assert (wago["status"], wago["passed"]) == ("ran", True)
    store, statuses = batch_statuses(tmp_path)
    # B: proposal, failed confirmation; WAGO: proposal, confirmation, run
    assert statuses == ["finished", "failed", "finished", "finished", "finished"]
    assert store.mappings("B") == []
    # D30: what the human made of each proposal stays logged, in the failed batch
    [failed] = [b for (b,) in store.conn.execute("SELECT batch_id FROM batches WHERE status = 'failed'")]
    reviews = [e for e in store.stage_events() if e.stage == "mapping_review" and e.payload["supplier"] == "B"]
    assert len(reviews) == 12 and {e.batch_id for e in reviews} == {failed}


def test_a_failing_decision_refuses_its_supplier_and_stores_no_decision(tmp_path, b_dir, monkeypatch):
    save, calls = Store.save_value_review, []

    def failing(self, review):  # the second save fails, so the first one has already been written
        calls.append(review)
        if len(calls) == 2:
            raise ValueError("injected failure")
        return save(self, review)
    monkeypatch.setattr(Store, "save_value_review", failing)
    report = evaluate(tmp_path, [b_supplier(b_dir), supplier(tmp_path)])
    b, wago = report["suppliers"]
    assert b["status"] == "refused (ValueError): injected failure" and not b["passed"]
    assert (wago["status"], wago["passed"]) == ("ran", True)
    store, statuses = batch_statuses(tmp_path)
    assert statuses == ["finished", "failed", "finished"]  # B's run, B's decisions, WAGO's run
    assert store.conn.execute("SELECT COUNT(*) FROM value_reviews").fetchone() == (0,)
    assert [e for e in store.stage_events() if e.stage == "value_review"] == []


# --- one Supplier's bad input fails that Supplier, not the eval (PR #52 review) --

def empty_truth(b_dir):
    (b_dir / "ground_truth.csv").write_text("", encoding="utf-8")


def truth_without_gtin(b_dir):
    rows = read_rows(b_dir / "ground_truth.csv")
    with (b_dir / "ground_truth.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, [k for k in rows[0] if k != "gtin"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def rejections_with_a_bad_row(b_dir):
    rewrite_csv(b_dir / "expected_rejections.csv", change=lambda r: {**r, "row": "x" + r["row"]})


def rejections_without_rule(b_dir):
    rows = read_rows(b_dir / "expected_rejections.csv")
    with (b_dir / "expected_rejections.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, [k for k in rows[0] if k != "rule"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def bad_mapping_file(b_dir):
    return {"mapping": b_dir / "bad.toml"}, "supplier = \"B\"\n"


def bad_pin_file(b_dir):
    return {"pin": b_dir / "bad_pin.toml"}, "file = \"B-Preisliste-seed13.xlsx\"\n"  # no sha256


@pytest.mark.parametrize("spoil", [empty_truth, truth_without_gtin, rejections_with_a_bad_row,
                                   rejections_without_rule, bad_mapping_file, bad_pin_file])
@pytest.mark.parametrize("llm_step", [False, True])
def test_a_bad_input_file_fails_its_supplier_and_the_next_one_still_runs(tmp_path, b_dir, spoil, llm_step):
    spoilt = spoil(b_dir)
    overrides = {}
    if spoilt:
        overrides, text = spoilt
        next(iter(overrides.values())).write_text(text, encoding="utf-8")
    report = evaluate(tmp_path, [b_supplier(b_dir, **overrides), supplier(tmp_path)],
                      propose=RECORDED if llm_step else None)
    assert not report["passed"]
    b, wago = report["suppliers"]
    assert b["status"].startswith("refused (") and not b["passed"]
    assert (wago["status"], wago["passed"]) == ("ran", True)


# --- Kaiser (#62, D35) ---------------------------------------------------------

KAISER_PIN = ROOT / "src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml"
KAISER_TOML = ROOT / "src/stammdaten/suppliers/kaiser_2026-07-01.toml"
KAISER_TRUTH = ROOT / "src/stammdaten/eval/ground_truth/kaiser_2026-07-01.csv"
KAISER_FILE = ROOT / "input" / tomllib.loads(KAISER_PIN.read_text(encoding="utf-8"))["file"]
needs_kaiser = pytest.mark.skipif(not KAISER_FILE.exists(), reason="Kaiser's file not in input/")


def kaiser_supplier():
    [kaiser] = [s for s in harness.SUPPLIERS if s.name == "Kaiser"]
    return kaiser


def test_the_suppliers_are_wago_b_and_kaiser():
    # both eval commands evaluate harness.SUPPLIERS (tests above), so both run Kaiser
    assert [s.name for s in harness.SUPPLIERS] == ["WAGO", "B", "Kaiser"]


def test_the_registered_kaiser_is_read_from_input():
    kaiser = kaiser_supplier()
    assert kaiser.input == ROOT / "input/Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx" == KAISER_FILE
    assert (kaiser.pin, kaiser.mapping, kaiser.ground_truth) == (KAISER_PIN, KAISER_TOML, KAISER_TRUTH)
    # D35's Rejections are checked by count, not row by row (ruled by the author, 13.11.2026)
    assert kaiser.expected_rejections is None
    assert "scripts/fetch_kaiser.py" in kaiser.fetch


def test_kaiser_s_truth_file_follows_d35():
    mapping, by, on = load_mapping_file(KAISER_TOML)
    assert (mapping.supplier, by, on) == ("Kaiser", "Marcos", "2026-11-13")
    assert len(mapping.headers) == 57 and {"Palette Menge [Z]", "Palette Menge [BE]"} <= set(mapping.headers)
    assert isinstance(mapping.fields["manufacturer"], Missing)
    assert isinstance(mapping.fields["manufacturer_part_number"], Missing)
    assert mapping.fields["name"] == Column("Pro Name")  # D35 note, 13.11.2026
    assert mapping.fields["net_purchase_price"] == Column("Preis", per="Preismengeneinheit")


@needs_kaiser
def test_kaiser_s_truth_file_holds_the_headers_as_read(store):
    # the truth file is a copy (D32); its headers must be the reader's, renames included (D34)
    batch_id = store.open_batch("tester")
    read_xlsx(KAISER_FILE, store)
    [read] = [e.payload for e in store.stage_events() if e.batch_id == batch_id and e.stage == "read"]
    assert list(load_mapping_file(KAISER_TOML)[0].headers) == read["headers"]
    assert [r["header"] for r in read["renamed"]] == ["Palette Menge [Z]", "Palette Menge [BE]"]


@needs_kaiser
@pytest.mark.parametrize("llm_step", [False, True])
def test_kaiser_reproduces_d35_s_forecast(tmp_path, llm_step):
    # with the LLM step, the bracketed headers go through propose, confirm and the run (PR #76 review)
    propose = proposer({"Kaiser": lambda store: FakeLLM(truth_answer(KAISER_TOML))}) if llm_step else None
    [kaiser] = evaluate(tmp_path, [kaiser_supplier()], propose=propose)["suppliers"]
    assert (kaiser["status"], kaiser["passed"]) == ("ran", True)
    assert kaiser["counts"] == {"read": 5175, "accepted": 5149, "rejected": 26, "held": 0, "written": 5149,
                                "rejected_at_export": 0}
    ids = kaiser["identifier_exact_match"]
    assert (ids["matched"], ids["total"], ids["misses"]) == (30, 30, [])  # a row matches when all 3 identifiers do
    assert kaiser["mapping_accuracy"]["rate"] == 1.0
    fields = {line: m for line, m in kaiser["field_accuracy"].items() if line != "no_output"}
    assert all(m["matched"] == m["total"] for m in fields.values()), fields
    assert sum(m["total"] for m in fields.values()) == 30 * 6  # every ground-truth value but the key
    assert kaiser["field_accuracy"]["no_output"] == []
    store = Store.open(tmp_path / "eval" / "stammdaten.sqlite")
    events = [e for e in store.stage_events() if e.batch_id == kaiser["batch_id"]]
    assert Counter((e.payload["field"], e.payload["rule"]) for e in events if e.stage == "reject") == {
        ("supplier_article_number", "identifier.duplicate"): 24, ("net_purchase_price", "price.unreadable"): 2}
    assert Counter(e.payload["rule"] for e in events if e.stage == "export_warning") == {
        "weight.empty_becomes_zero": 36}
    store.conn.close()
