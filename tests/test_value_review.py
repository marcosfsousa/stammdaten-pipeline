import sqlite3
import pytest

from stammdaten.store import Store
from stammdaten.value_review import Decision, ValueReview

from test_store import Ticker

RAW = 212345678909  # 0212345678909 as a number cell holds it


def review(decision=Decision.ACCEPTED, value="0212345678909", **overrides):
    fields = dict(supplier="B", supplier_article_number="B-7", column="EAN", raw=RAW,
                  proposed="0212345678909", decision=decision, value=value,
                  decided_by="marcos", pending_batch="run-1")
    fields.update(overrides)
    return ValueReview(**fields)


@pytest.fixture
def store():
    ticker = Ticker()
    return Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)


# --- what a decision may say (D31)


@pytest.mark.parametrize("decision, value", [
    (Decision.ACCEPTED, "0212345678909"),
    (Decision.EDITED, "212345678909"),  # GTIN-12: the same number with no zero in front
    (Decision.EDITED, "00212345678909"),  # GTIN-14
    (Decision.REJECTED, None),
])
def test_a_decision_keeps_to_the_source_digits(decision, value):
    assert review(decision, value).value == value


@pytest.mark.parametrize("decision, value", [
    (Decision.ACCEPTED, "00212345678909"),  # accepting keeps the proposal
    (Decision.ACCEPTED, None),
    (Decision.EDITED, "0212345678909"),  # the proposal itself is an acceptance, not an edit
    (Decision.EDITED, "4006381333931"),  # a valid GTIN, but not the source's digits (rule 1)
    (Decision.EDITED, "0212345678908"),  # one digit changed
    (Decision.EDITED, "000212345678909"),  # 15 digits
    (Decision.EDITED, " 0212345678909"),
    (Decision.EDITED, None),
    (Decision.REJECTED, "0212345678909"),  # a rejection keeps no value
])
def test_a_decision_outside_d31_is_refused(decision, value):
    with pytest.raises(ValueError):
        review(decision, value)


@pytest.mark.parametrize("overrides", [
    {"proposed": "00212345678909"},  # not what repair_gtin gives for the raw value
    {"raw": "212345678909", "proposed": "0212345678909"},  # a text cell is never repaired
    {"raw": 4006381333931, "proposed": "4006381333931", "value": "4006381333931"},  # 13 digits
])
def test_a_proposal_must_be_the_repair_of_its_raw_value(overrides):
    with pytest.raises(ValueError):
        review(**overrides)


@pytest.mark.parametrize("by", ["", "  ", None])
def test_a_decision_needs_a_named_human(by):
    with pytest.raises(ValueError):
        review(decided_by=by)


def test_decision_must_be_a_decision():
    with pytest.raises(TypeError):
        review(decision="accepted")


# --- stored once, never edited, logged


def test_a_decision_is_stored_with_when_and_the_batch(store):
    batch = store.open_batch(started_by="marcos")
    saved = store.save_value_review(review(Decision.EDITED, "212345678909"))

    assert saved == review(Decision.EDITED, "212345678909", decided_at="2026-10-20T17:00:02+00:00",
                           batch_id=batch)
    assert store.value_review("B", "B-7", "EAN", RAW) == saved


def test_a_decision_is_logged_as_a_stage_event(store):
    batch = store.open_batch(started_by="marcos")
    store.save_value_review(review(Decision.REJECTED, None))

    [event] = [e for e in store.stage_events() if e.stage == "value_review"]
    assert event.batch_id == batch
    assert event.payload == {
        "supplier": "B", "supplier_article_number": "B-7", "column": "EAN", "raw": RAW,
        "proposed": "0212345678909", "decision": "rejected", "value": None,
        "decided_by": "marcos", "decided_at": "2026-10-20T17:00:02+00:00", "pending_batch": "run-1",
    }


def test_a_decision_is_written_once(store):
    store.open_batch(started_by="marcos")
    store.save_value_review(review())

    with pytest.raises(ValueError):
        store.save_value_review(review(Decision.REJECTED, None, decided_by="someone else"))
    assert store.value_review("B", "B-7", "EAN", RAW).decision is Decision.ACCEPTED
    assert len([e for e in store.stage_events() if e.stage == "value_review"]) == 1


def test_a_decision_is_saved_inside_an_open_batch(store):
    with pytest.raises(RuntimeError):
        store.save_value_review(review())


def test_a_stored_decision_is_never_passed_in(store):
    # decided_at and batch_id come from the store, not the caller.
    store.open_batch(started_by="marcos")
    with pytest.raises(ValueError):
        store.save_value_review(review(decided_at="2026-01-01T00:00:00+00:00"))
    with pytest.raises(ValueError):
        store.save_value_review(review(batch_id="other"))


def test_a_decision_and_its_event_roll_back_together(store, monkeypatch):
    store.open_batch(started_by="marcos")

    def failing(*args, **kwargs):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr("stammdaten.store.provenance.write_stage_event", failing)
    with pytest.raises(sqlite3.OperationalError):
        store.save_value_review(review())
    assert store.value_review("B", "B-7", "EAN", RAW) is None


@pytest.mark.parametrize("other", [
    {"supplier": "A"},
    {"supplier_article_number": "B-8"},
    {"column": "EAN Karton"},
    {"raw": 36000291452},  # a changed cell in a new file is asked again (D31)
])
def test_the_key_is_supplier_article_column_and_raw_value(store, other):
    store.open_batch(started_by="marcos")
    store.save_value_review(review())

    key = {"supplier": "B", "supplier_article_number": "B-7", "column": "EAN", "raw": RAW} | other
    assert store.value_review(**key) is None


def test_a_raw_number_and_its_text_are_different_keys(store):
    store.open_batch(started_by="marcos")
    store.save_value_review(review())

    assert store.value_review("B", "B-7", "EAN", "212345678909") is None


def test_decisions_survive_reopening_the_store(tmp_path):
    path = tmp_path / "store.sqlite"
    first = Store(sqlite3.connect(path))
    first.open_batch(started_by="marcos")
    saved = first.save_value_review(review())
    first.close_batch()

    assert Store(sqlite3.connect(path)).value_review("B", "B-7", "EAN", RAW) == saved


def test_review_is_immutable():
    with pytest.raises(AttributeError):
        review().value = "x"
