"""Supplier B end to end through the commands (#16, D30): propose (a fake LLM,
never the network), confirm (a scripted human), run to an Ameise CSV. The
result is checked against the generator's own record of what B plants, not
against the run's counts; a second round makes zero LLM calls."""

import csv
from decimal import Decimal

import pytest

from stammdaten import propose
from stammdaten.__main__ import main
from stammdaten.eval import generator_b
from stammdaten.record import FIELDS
from stammdaten.store import Store

from test_confirm import CONFIRM, PROPOSED, Human
from test_propose import FakeLLM, answer

PIN = "src/stammdaten/eval/ground_truth/supplier_b.source.toml"


class CountingLLM(FakeLLM):
    """B's first real proposal, counting the calls made."""

    def __init__(self, store, key):
        super().__init__(answer(PROPOSED))
        CountingLLM.made.append(self)

    made = []


@pytest.fixture
def b(tmp_path, monkeypatch, request):
    workbook = generator_b.write(generator_b.SEED, tmp_path / "supplier_b")
    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")  # read by load_key; the fake never sends it
    monkeypatch.setattr(CountingLLM, "made", [])
    monkeypatch.chdir(request.config.rootpath)  # the pin path is relative to the repo
    return workbook, tmp_path / "stammdaten.sqlite", tmp_path / "out"


def calls():
    return sum(len(llm.calls) for llm in CountingLLM.made)


def propose_b(workbook, db):
    return propose.main(["--supplier", "B", "--input", str(workbook), "--db", str(db), "--by", "tester"],
                        llm_factory=CountingLLM)


def confirm_b(db):
    human = Human(**{"weight_unit": "constant kg", "weight_unit kind": "rule"}, **CONFIRM)
    return main(["confirm", "--supplier", "B", "--by", "marcos", "--db", str(db)], ask=human)


def run_b(workbook, db, out):
    return main(["run", "--supplier", "B", "--input", str(workbook), "--pin", PIN, "--stored-mapping",
                 "--db", str(db), "--out", str(out), "--by", "tester"])


def read_csv(path, **kwargs):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, **kwargs))


def as_written(value):
    """A record value as B's ground truth writes it (D27)."""
    if value is None:
        return ""
    return format(value, "f") if isinstance(value, Decimal) else value


def test_b_runs_end_to_end_and_a_second_round_makes_no_llm_call(b):
    workbook, db, out = b
    expected = workbook.parent

    assert propose_b(workbook, db) == 0
    assert calls() == 1
    assert confirm_b(db) == 0
    assert run_b(workbook, db, out / "one.csv") == 0

    store = Store.open(db)
    [run_batch] = [e.batch_id for e in store.stage_events() if e.stage == "run"]
    events = [e for e in store.stage_events() if e.batch_id == run_batch]

    # the 39 Rejections B plants, row by row, as the generator recorded them
    rejected = sorted((e.payload["row"], e.payload["field"], e.payload["rule"])
                      for e in events if e.stage == "reject")
    planted = sorted((int(r["row"]), r["field"], r["rule"]) for r in read_csv(expected / "expected_rejections.csv"))
    assert len(planted) == 39 and rejected == planted

    # every value of every accepted record, against the ground truth
    truth = {r["supplier_article_number"]: r for r in read_csv(expected / "ground_truth.csv")}
    records = {r.supplier_article_number.value: r for r in store.records("B")}
    assert len(truth) == 361 and records.keys() == truth.keys()
    mismatches = [(key, field) for key, record in records.items() for field in FIELDS
                  if as_written(getattr(record, field).value) != truth[key][field]]
    assert mismatches == []

    # the Ameise CSV holds exactly those articles
    written = read_csv(out / "one.csv", delimiter=";")
    assert sorted(r["Artikelnummer (Lieferant)"] for r in written) == sorted(truth)
    [summary] = [e.payload for e in events if e.stage == "run"]
    assert (summary["read"], summary["accepted"], summary["rejected"], summary["written"]) == (400, 361, 39, 361)
    store.conn.close()

    # second round: proposing returns the confirmed mapping, the run takes it; no LLM call
    assert propose_b(workbook, db) == 0
    assert run_b(workbook, db, out / "two.csv") == 0
    assert calls() == 1
    assert (out / "two.csv").read_bytes() == (out / "one.csv").read_bytes()
    store = Store.open(db)
    assert len(store.mappings("B")) == 1
    store.conn.close()
