"""Supplier B end to end through the commands (#16, D30, D31): propose (a fake
LLM, never the network), confirm (a scripted human), run to an Ameise CSV,
Value Review of the repaired GTINs (a scripted human), run again. The result is
checked against the generator's own record of what B plants, not against the
run's counts; a second round makes zero LLM calls."""

import csv
import json
import shlex
from decimal import Decimal
from pathlib import Path

import pytest

from stammdaten import propose
import stammdaten.__main__ as cli
from stammdaten.__main__ import DEFAULT_DB, main, review_hint
from stammdaten.eval import generator_b
from stammdaten.record import FIELDS
from stammdaten.store import Store

from test_confirm import CONFIRM, PROPOSED, Human
from test_review import Human as Reviewer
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


def review_b(db, articles):
    human = Reviewer(**{a: "a" for a in articles}, **{f"Record {len(articles)} decisions as marcos? [y/N]": "y"})
    return main(["review", "--supplier", "B", "--by", "marcos", "--db", str(db)], ask=human)


def read_csv(path, **kwargs):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, **kwargs))


def as_written(value):
    """A record value as B's ground truth writes it (D27)."""
    if value is None:
        return ""
    return format(value, "f") if isinstance(value, Decimal) else value


def run_events(store, stage=None):
    """The latest run's events, or those of one stage."""
    batch = [e.batch_id for e in store.stage_events() if e.stage == "run"][-1]
    return [e for e in store.stage_events() if e.batch_id == batch and (stage is None or e.stage == stage)]


def check_against_truth(store, truth, out_csv):
    """Every value of every record in the store against the ground truth, and the
    Ameise CSV holding exactly the run's records."""
    records = {r.supplier_article_number.value: r for r in store.records("B")}
    assert records.keys() == truth.keys()
    mismatches = [(key, field) for key, record in records.items() for field in FIELDS
                  if as_written(getattr(record, field).value) != truth[key][field]]
    assert mismatches == []
    written = read_csv(out_csv, delimiter=";")
    assert sorted(r["Artikelnummer (Lieferant)"] for r in written) == sorted(truth)


def test_b_runs_end_to_end_and_a_second_round_makes_no_llm_call(b):
    workbook, db, out = b
    expected = workbook.parent
    truth = {r["supplier_article_number"]: r for r in read_csv(expected / "ground_truth.csv")}
    kinds = json.loads((expected / "mess.json").read_text(encoding="utf-8"))["kinds"]
    for_review = sorted(r for k in kinds.values() if k["outcome"].startswith("review ") for r in k["rows"])
    assert len(truth) == 366 and for_review == [7, 85, 132, 238, 302]  # D27 as amended by D31

    assert propose_b(workbook, db) == 0
    assert calls() == 1
    assert confirm_b(db) == 0
    assert run_b(workbook, db, out / "one.csv") == 0

    # first run: the 34 Rejections B plants, row by row, as the generator recorded them
    store = Store.open(db)
    rejected = sorted((e.payload["row"], e.payload["field"], e.payload["rule"])
                      for e in run_events(store, "reject"))
    planted = sorted((int(r["row"]), r["field"], r["rule"]) for r in read_csv(expected / "expected_rejections.csv"))
    assert len(planted) == 34 and rejected == planted

    # the rows B plants for Value Review are held: not in the store, not in the CSV
    held = {e.payload["row"]: e.payload["supplier_article_number"] for e in run_events(store, "value_review_pending")}
    assert sorted(held) == for_review
    check_against_truth(store, {k: v for k, v in truth.items() if k not in held.values()}, out / "one.csv")
    [summary] = [e.payload for e in run_events(store, "run")]
    assert (summary["read"], summary["accepted"], summary["rejected"], summary["held"], summary["written"]) == (
        400, 361, 34, 5, 361)
    store.conn.close()

    # Value Review: a human accepts every repair; the next run applies the decisions
    assert review_b(db, sorted(held.values())) == 0
    assert run_b(workbook, db, out / "two.csv") == 0
    store = Store.open(db)
    assert run_events(store, "value_review_pending") == []
    check_against_truth(store, truth, out / "two.csv")
    for key in held.values():
        gtin = store.get("B", key).gtin
        assert gtin.kind.value == "rule" and isinstance(gtin.raw, int) and gtin.value == "0" + str(gtin.raw)
    [summary] = [e.payload for e in run_events(store, "run")]
    assert (summary["read"], summary["accepted"], summary["rejected"], summary["held"], summary["written"]) == (
        400, 366, 34, 0, 366)
    store.conn.close()

    # second round: proposing returns the confirmed mapping, the run takes it and the
    # stored decisions; no LLM call, no new review item
    assert propose_b(workbook, db) == 0
    assert run_b(workbook, db, out / "three.csv") == 0
    assert calls() == 1
    assert (out / "three.csv").read_bytes() == (out / "two.csv").read_bytes()
    store = Store.open(db)
    assert len(store.mappings("B")) == 1
    assert run_events(store, "value_review_pending") == []
    store.conn.close()


def printed_review_command(out: str) -> list[str]:
    """The `review` command a run prints for its held rows, split as a shell would."""
    [line] = [line for line in out.splitlines() if "python -m stammdaten review" in line]
    command = line.split(": ", 1)[1].removesuffix(", then run again.")
    words = shlex.split(command)
    assert words[:3] == ["python", "-m", "stammdaten"]
    return words[3:]


def test_the_review_command_a_run_prints_reviews_that_runs_store(b, tmp_path, capsys, monkeypatch):
    """Followed as printed, the hint opens the store the run used, not the default
    store: the held rows are decided there and the next run holds none."""
    workbook, _, out = b
    monkeypatch.setattr(cli, "DEFAULT_DB", tmp_path / "default" / "stammdaten.sqlite")  # never the real one
    db = tmp_path / "a store" / "stammdaten.sqlite"  # not the default, with a space
    assert propose_b(workbook, db) == 0 and confirm_b(db) == 0
    capsys.readouterr()
    assert run_b(workbook, db, out / "one.csv") == 0
    argv = printed_review_command(capsys.readouterr().out)
    store = Store.open(db)
    held = sorted(e.payload["supplier_article_number"] for e in run_events(store, "value_review_pending"))
    store.conn.close()
    assert len(held) == 5

    argv = [w.replace("<name>", "marcos") for w in argv]
    human = Reviewer(**{a: "a" for a in held}, **{f"Record {len(held)} decisions as marcos? [y/N]": "y"})
    assert main(argv, ask=human) == 0
    assert run_b(workbook, db, out / "two.csv") == 0
    store = Store.open(db)
    assert run_events(store, "value_review_pending") == []
    store.conn.close()


@pytest.mark.parametrize("db", [DEFAULT_DB, Path("out/demo/stammdaten.sqlite"), Path("C:/a b/stammdaten.sqlite")],
                         ids=["default", "relative", "with a space"])
def test_the_review_hint_names_the_runs_store(db, monkeypatch):
    """The hint parses, with the real parser, to the store the run used; the
    default store is left implicit."""
    seen = {}
    monkeypatch.setattr(cli, "_review", lambda args, ask: seen.setdefault("db", args.db) and 0)
    words = shlex.split(review_hint("B", db))
    assert words[:3] == ["python", "-m", "stammdaten"]
    main([w.replace("<name>", "marcos") for w in words[3:]])
    assert Path(seen["db"]) == Path(db)
    assert ("--db" in words) == (db != DEFAULT_DB)
