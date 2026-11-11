import sqlite3

import pytest

from stammdaten.__main__ import main
from stammdaten.review import ReviewRefused, interact, pending_items, record
from stammdaten.rows import Held, process_rows
from stammdaten.store import Store
from stammdaten.value_review import Decision, ValueReview

from test_rows import FILE, SHEET, SUPPLIER, confirm, raw
from test_store import CONNECTION_MODES, Ticker

LOST = {"100-2": 212345678909, "100-3": 36000291452}  # 0212345678909 and 0036000291452 as number cells


def rows():
    return [raw(row=2), raw(row=3, Nr=("100-2", "s"), EAN=(LOST["100-2"], "n")),
            raw(row=4, Nr=("100-3", "s"), EAN=(LOST["100-3"], "n"))]


def held(row, nr, proposed):
    return Held(FILE, SHEET, row, nr, "EAN", "C", LOST[nr], proposed)


HELD_2, HELD_3 = held(3, "100-2", "0212345678909"), held(4, "100-3", "0036000291452")


@pytest.fixture
def store():
    ticker = Ticker()
    s = Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)
    confirm(s)
    return s


def run(store, rows=rows, status="finished", supplier=SUPPLIER):
    batch = store.open_batch("tester")
    process_rows(store, supplier, rows())
    store.close_batch(status)
    return batch


def decision(item, decision=Decision.ACCEPTED, value=None, by="marcos", pending_batch="batch-1"):
    value = item.proposed if decision is Decision.ACCEPTED else value
    return ValueReview(SUPPLIER, item.supplier_article_number, item.header, item.raw, item.proposed, decision,
                       value, by, pending_batch)


# --- what is waiting: the latest finished run's held rows with no decision yet (D31)


def test_pending_items_are_the_rows_the_run_held(store):
    batch = run(store)
    pending = pending_items(store, SUPPLIER)
    assert pending.batch_id == batch
    assert pending.items == (HELD_2, HELD_3)


def test_the_latest_finished_run_counts(store):
    run(store)
    later = run(store, rows=lambda: rows()[:2])
    run(store, status="failed")
    pending = pending_items(store, SUPPLIER)
    assert (pending.batch_id, pending.items) == (later, (HELD_2,))


def test_a_decided_item_is_no_longer_pending(store):
    batch = run(store)
    store.open_batch("marcos")
    store.save_value_review(decision(HELD_2, pending_batch=batch))
    store.close_batch()
    assert pending_items(store, SUPPLIER).items == (HELD_3,)


def test_a_later_failed_run_is_named(store):
    # PR #50 review: the items come from an older finished run; the human is told.
    finished = run(store)
    failed = run(store, status="failed")
    pending = pending_items(store, SUPPLIER)
    assert (pending.batch_id, pending.later_failed) == (finished, (failed,))
    _, said = prompts(pending, Human(**{"100-2": "a", "100-3": "a"}, **CONFIRM))
    assert f"run {failed}" in said and "failed" in said


def test_no_later_failed_run_says_nothing_of_one(store):
    run(store, status="failed")
    run(store)
    pending = pending_items(store, SUPPLIER)
    assert pending.later_failed == ()
    _, said = prompts(pending, Human(**{"100-2": "a", "100-3": "a"}, **CONFIRM))
    assert "failed" not in said


def test_no_finished_run_is_refused(store):
    run(store, status="failed")
    with pytest.raises(ReviewRefused, match="no finished run"):
        pending_items(store, SUPPLIER)


def test_only_the_suppliers_runs_count(store):
    run(store)
    with pytest.raises(ReviewRefused, match="no finished run"):
        pending_items(store, "other")


def test_a_run_that_held_nothing_leaves_nothing_pending(store):
    run(store, rows=lambda: rows()[:1])
    assert pending_items(store, SUPPLIER).items == ()


# --- recording: everything checked before anything is written


def test_decisions_are_saved_and_logged(store):
    batch = run(store)
    store.open_batch("marcos")
    saved = record(store, [decision(HELD_2, pending_batch=batch),
                           decision(HELD_3, Decision.REJECTED, pending_batch=batch)])
    assert [s.batch_id for s in saved] == ["batch-2", "batch-2"]
    assert store.value_review(SUPPLIER, "100-3", "EAN", LOST["100-3"]).decision is Decision.REJECTED
    assert len([e for e in store.stage_events() if e.stage == "value_review"]) == 2


def test_a_decided_item_refuses_the_whole_record(store):
    batch = run(store)
    store.open_batch("marcos")
    store.save_value_review(decision(HELD_3, pending_batch=batch))
    with pytest.raises(ReviewRefused, match="100-3"):
        record(store, [decision(HELD_2, pending_batch=batch), decision(HELD_3, pending_batch=batch)])
    assert store.value_review(SUPPLIER, "100-2", "EAN", LOST["100-2"]) is None


def test_the_same_item_twice_is_refused(store):
    batch = run(store)
    store.open_batch("marcos")
    with pytest.raises(ReviewRefused):
        record(store, [decision(HELD_2, pending_batch=batch), decision(HELD_2, pending_batch=batch)])
    assert store.value_review(SUPPLIER, "100-2", "EAN", LOST["100-2"]) is None


# --- the prompts, with `ask` and `say` injected


class Human:
    """Answers each prompt from a script keyed by its label, the text before `: `."""

    def __init__(self, **script):
        self.script = {k: list(v) if isinstance(v, list) else [v] for k, v in script.items()}
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        assert len(self.prompts) <= 50, "the prompts don't end"
        assert prompt.endswith(": "), prompt
        label = prompt[:-2]
        if label in self.script and self.script[label]:
            return self.script[label].pop(0)
        raise AssertionError(f"unscripted prompt {prompt!r}")


CONFIRM = {"Record 2 decisions as marcos? [y/N]": "y"}


@pytest.fixture
def pending(store):
    run(store)
    return pending_items(store, SUPPLIER)


def prompts(pending, human, by="marcos"):
    said = []
    return interact(pending, SUPPLIER, by, human, said.append), "\n".join(said)


def test_accept_edit_and_reject(pending):
    human = Human(**{"100-2": "a", "100-3": "edit 036000291452"}, **CONFIRM)
    result, _ = prompts(pending, human)
    assert result == [decision(HELD_2), decision(HELD_3, Decision.EDITED, "036000291452")]

    human = Human(**{"100-2": "r", "100-3": "a"}, **CONFIRM)
    result, _ = prompts(pending, human)
    assert result == [decision(HELD_2, Decision.REJECTED), decision(HELD_3)]


def test_each_item_shows_its_cell_raw_value_and_repair(pending):
    _, said = prompts(pending, Human(**{"100-2": "a", "100-3": "a"}, **CONFIRM))
    assert f"{FILE} {SHEET}!C3" in said and "212345678909" in said and "0212345678909" in said
    assert "check digit" in said  # why it is asked: the check digit can't confirm the padding (D11)


@pytest.mark.parametrize("bad", [
    "",  # no default: each repair is decided, never waved through
    "x",
    "edit",
    "edit 4006381333931",  # a valid GTIN, but not the source's digits (rule 1)
    "edit 0212345678908",
    "edit 0212345678909",  # the proposal: that is an acceptance
])
def test_an_answer_outside_d31_is_asked_again(pending, bad):
    human = Human(**{"100-2": [bad, "a"], "100-3": "a"}, **CONFIRM)
    result, said = prompts(pending, human)
    assert result[0] == decision(HELD_2)
    assert human.prompts.count("100-2: ") == 2


def test_anything_but_y_records_nothing(pending):
    human = Human(**{"100-2": "a", "100-3": "a", "Record 2 decisions as marcos? [y/N]": "yes"})
    assert prompts(pending, human)[0] is None


@pytest.mark.parametrize("by", ["", "  "])
def test_a_blank_name_is_refused_before_the_first_prompt(pending, by):
    human = Human()
    with pytest.raises(ReviewRefused):
        prompts(pending, human, by=by)
    assert human.prompts == []


# --- the command: `python -m stammdaten review`


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "store.sqlite"
    s = Store(sqlite3.connect(path))
    confirm(s)
    run(s)
    s.conn.close()
    return path


def review(db, human, by="marcos"):
    return main(["review", "--supplier", SUPPLIER, "--by", by, "--db", str(db)], ask=human)


def test_the_command_records_the_decisions(db, capsys):
    assert review(db, Human(**{"100-2": "a", "100-3": "r"}, **CONFIRM)) == 0
    s = Store(sqlite3.connect(db))
    assert s.value_review(SUPPLIER, "100-2", "EAN", LOST["100-2"]).decided_by == "marcos"
    [batch] = [e.batch_id for e in s.stage_events() if e.stage == "value_review"][:1]
    assert s.batch_status(batch) == "finished"
    assert "2 decisions" in capsys.readouterr().out


def test_declining_writes_nothing(db, capsys):
    human = Human(**{"100-2": "a", "100-3": "a", "Record 2 decisions as marcos? [y/N]": "n"})
    assert review(db, human) == 1
    s = Store(sqlite3.connect(db))
    assert [e for e in s.stage_events() if e.stage == "value_review"] == []
    assert s.conn.execute("SELECT COUNT(*) FROM batches").fetchone() == (1,)  # only the run


def test_ending_the_input_writes_nothing(db):
    def ended(prompt):
        raise EOFError

    assert review(db, ended) == 1
    assert Store(sqlite3.connect(db)).conn.execute("SELECT COUNT(*) FROM batches").fetchone() == (1,)


def test_nothing_pending_says_so(db, capsys):
    review(db, Human(**{"100-2": "a", "100-3": "a"}, **CONFIRM))
    human = Human()
    assert review(db, human) == 0
    assert human.prompts == [] and "nothing to review" in capsys.readouterr().out.lower()


def test_no_store_is_refused(tmp_path, capsys):
    assert review(tmp_path / "none.sqlite", Human()) == 1
    assert not (tmp_path / "none.sqlite").exists()


# --- a step that fails closes its batch as failed, and writes nothing (rule 5, #71)


def fail_on_second_save(monkeypatch):
    """The second decision's save fails, so the first one has already been written."""
    save, calls = Store.save_value_review, []

    def failing(self, review):
        calls.append(review)
        if len(calls) == 2:
            raise ValueError("injected failure")
        return save(self, review)
    monkeypatch.setattr(Store, "save_value_review", failing)


def test_a_failing_record_closes_its_batch_as_failed_and_stores_no_decision(db, monkeypatch, capsys):
    fail_on_second_save(monkeypatch)
    assert review(db, Human(**{"100-2": "a", "100-3": "a"}, **CONFIRM)) == 1
    assert "Review refused: injected failure" in capsys.readouterr().err
    s = Store(sqlite3.connect(db))
    assert [status for (status,) in s.conn.execute("SELECT status FROM batches ORDER BY rowid")] == [
        "finished", "failed"]  # the run, then the review
    assert s.conn.execute("SELECT COUNT(*) FROM value_reviews").fetchone() == (0,)
    assert [e for e in s.stage_events() if e.stage == "value_review"] == []


@pytest.mark.parametrize("mode", CONNECTION_MODES)
def test_a_failing_record_stores_no_decision_in_every_connection_mode(mode, monkeypatch):
    ticker = Ticker()
    s = Store(sqlite3.connect(":memory:", **CONNECTION_MODES[mode]), clock=ticker.now, new_batch_id=ticker.batch_id)
    confirm(s)
    batch = run(s)
    fail_on_second_save(monkeypatch)
    s.open_batch("marcos")
    with pytest.raises(ValueError, match="injected failure"):
        record(s, [decision(HELD_2, pending_batch=batch), decision(HELD_3, pending_batch=batch)])
    s.close_batch("failed")
    assert s.conn.execute("SELECT COUNT(*) FROM value_reviews").fetchone() == (0,)
    assert [e for e in s.stage_events() if e.stage == "value_review"] == []
