"""Mapping Confirmation (#16, D30): the human's answers to the Mapping Proposals
become one Supplier Mapping. Plain code on the deterministic side; nothing here
calls a model."""

import sqlite3

import pytest

from stammdaten.confidence import PER
from stammdaten.confirm import ConfirmationRefused, build_mapping, confirm, logged_proposals, reviews
from stammdaten.eval.generator_b import HEADERS, SEED, generate
from stammdaten.mapping import (NONE, Column, Constant, MappingProposal, MappingState, Missing, SameAs,
                                SupplierMapping)
from stammdaten.propose import PROMPT_VERSION, propose_mapping
from stammdaten.reader import read_xlsx
from stammdaten.record import FieldKind
from stammdaten.store import Store

from test_propose import FakeLLM, answer
from test_store import Ticker

SUPPLIER = "B"
# The first real proposal for B (28.10.2026): `EAN Karton` and `Warengruppe` as none.
PROPOSED = {
    "Art.-Nr.": "supplier_article_number", "Hersteller": "manufacturer",
    "Herst.-Nr.": "manufacturer_part_number", "EAN": "gtin", "EAN Karton": NONE,
    "Kurztext": "name", "Preis": "net_purchase_price", "Preismenge": PER,
    "Währung": "currency", "ME": "unit", "Gewicht kg": "weight", "Warengruppe": NONE,
}
KG = {"weight_unit": Constant("kg", FieldKind.RULE)}


def proposals(targets=PROPOSED):
    return [MappingProposal(c, t, "high", None if t == NONE else 0.9) for c, t in targets.items()]


def test_b_accepted_as_proposed_gives_b_mapping():
    mapping = build_mapping(SUPPLIER, HEADERS, PROPOSED, KG)
    assert mapping == SupplierMapping(SUPPLIER, {
        "supplier_article_number": Column("Art.-Nr."),
        "manufacturer_part_number": Column("Herst.-Nr."),
        "gtin": Column("EAN"),
        "manufacturer": Column("Hersteller"),
        "name": Column("Kurztext"),
        "net_purchase_price": Column("Preis", per="Preismenge"),
        "currency": Column("Währung"),
        "unit": Column("ME"),
        "weight": Column("Gewicht kg"),
        "weight_unit": Constant("kg", FieldKind.RULE),
    }, tuple(HEADERS))


def test_mapping_is_proposed_not_confirmed():
    # Confirming is the store's job, with a named human (rule 7).
    mapping = build_mapping(SUPPLIER, HEADERS, PROPOSED, KG)
    assert (mapping.version, mapping.confirmed_by, mapping.confirmed_at) == (None, None, None)
    assert mapping.state.value == "proposed"


def test_price_without_quantity_column_has_no_per():
    mapping = build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Preismenge": NONE}, KG)
    assert mapping.fields["net_purchase_price"] == Column("Preis")


def test_quantity_column_without_price_is_refused():
    fills = KG | {"net_purchase_price": Missing()}
    with pytest.raises(ValueError, match="Preismenge.*no column for net_purchase_price"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Preis": NONE}, fills)


def test_two_quantity_columns_are_refused():
    with pytest.raises(ValueError, match=r"net_purchase_price\.per.*'Preismenge'.*'Warengruppe'"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Warengruppe": PER}, KG)


def test_two_columns_for_one_field_are_refused():
    # The human picks one before the mapping is built (D30).
    with pytest.raises(ValueError, match=r"gtin.*'EAN'.*'EAN Karton'"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"EAN Karton": "gtin"}, KG)


def test_every_header_needs_an_answer():
    answers = dict(PROPOSED)
    del answers["Warengruppe"]
    with pytest.raises(ValueError, match="no answer for.*Warengruppe"):
        build_mapping(SUPPLIER, HEADERS, answers, KG)


def test_an_answer_for_a_column_not_in_the_source_is_refused():
    with pytest.raises(ValueError, match="not in the source.*Gewicht g"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Gewicht g": NONE}, KG)


@pytest.mark.parametrize("target", ["Gewicht", "weight_kg", "", None, "net_purchase_price.PER"])
def test_unknown_target_is_refused(target):
    with pytest.raises(ValueError, match="Kurztext.*not a target"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Kurztext": target}, KG)


def test_field_no_column_fills_needs_a_fill():
    with pytest.raises(ValueError, match="weight_unit.*no column and no entry"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, {})


def test_fill_for_a_field_a_column_fills_is_refused():
    with pytest.raises(ValueError, match="name.*column 'Kurztext'.*and an entry"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, KG | {"name": Missing()})


def test_fill_for_an_unknown_field_is_refused():
    with pytest.raises(ValueError, match="not a field.*colour"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, KG | {"colour": Missing()})


def test_fill_is_never_a_column():
    # A column is the answer to a proposal, so a fill can't name one past the review.
    with pytest.raises(ValueError, match="weight_unit.*constant, same_as or missing"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, {"weight_unit": Column("Warengruppe")})


def test_fills_as_same_as_and_missing():
    answers = PROPOSED | {"Herst.-Nr.": NONE, "Gewicht kg": NONE}
    fills = {"manufacturer_part_number": SameAs("supplier_article_number"),
             "weight": Missing(), "weight_unit": Missing()}
    mapping = build_mapping(SUPPLIER, HEADERS, answers, fills)
    assert mapping.fields["manufacturer_part_number"] == SameAs("supplier_article_number")
    assert (mapping.fields["weight"], mapping.fields["weight_unit"]) == (Missing(), Missing())


def test_mapping_rules_still_apply():
    # SupplierMapping refuses a constant identifier (rule 1); building doesn't get round it.
    answers = PROPOSED | {"EAN": NONE}
    with pytest.raises(ValueError, match="rule 1"):
        build_mapping(SUPPLIER, HEADERS, answers, KG | {"gtin": Constant("4012345678901", FieldKind.RULE)})


def test_answers_are_not_changed():
    answers, fills = dict(PROPOSED), dict(KG)
    build_mapping(SUPPLIER, HEADERS, answers, fills)
    assert (answers, fills) == (PROPOSED, KG)


# --- corrections per proposal (D30)


def test_accepted_proposals_are_not_corrected():
    assert [r.corrected for r in reviews(proposals(), PROPOSED)] == [False] * len(HEADERS)


def test_review_carries_proposal_and_answer():
    [ean, karton] = [r for r in reviews(proposals(), PROPOSED | {"EAN Karton": "gtin", "EAN": NONE})
                     if r.column in ("EAN", "EAN Karton")]
    assert (ean.column, ean.proposed, ean.confidence, ean.chosen, ean.corrected) == \
        ("EAN", "gtin", 0.9, NONE, True)
    # a `none` proposal keeps its missing Confidence; #18 counts it outside the bands
    assert (karton.proposed, karton.confidence, karton.chosen, karton.corrected) == \
        (NONE, None, "gtin", True)


def test_column_losing_a_pick_counts_as_corrected():
    both = proposals(PROPOSED | {"EAN Karton": "gtin"})
    [karton] = [r for r in reviews(both, PROPOSED) if r.column == "EAN Karton"]
    assert (karton.proposed, karton.chosen, karton.corrected) == ("gtin", NONE, True)


def test_reviews_follow_the_proposals_order():
    assert [r.column for r in reviews(list(reversed(proposals())), PROPOSED)] == list(reversed(HEADERS))


def test_review_needs_an_answer_for_every_proposal():
    answers = dict(PROPOSED)
    del answers["ME"]
    with pytest.raises(ValueError, match="no answer for.*ME"):
        reviews(proposals(), answers)


# --- proposals read back from the proposal run's log, written by the real propose_mapping


@pytest.fixture(scope="module")
def b_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("b") / "b.xlsx"
    path.write_bytes(generate(SEED)["workbook"])
    return path


@pytest.fixture
def store():
    ticker = Ticker()
    return Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)


@pytest.fixture
def propose(store, b_path):
    """Run one proposal batch as `python -m stammdaten.propose` does, closed with `status`."""
    def run(targets=PROPOSED, supplier=SUPPLIER, status="finished"):
        batch_id = store.open_batch("tester")
        rows = read_xlsx(b_path, store)
        result = propose_mapping(store, FakeLLM(answer(targets)), supplier, HEADERS, rows)
        store.close_batch(status)
        return batch_id, result
    return run


def stage(store, name):
    return [e.payload for e in store.stage_events() if e.stage == name]


def test_logged_proposals_are_the_ones_proposed(store, propose):
    batch_id, proposed = propose()
    logged = logged_proposals(store, SUPPLIER)
    assert (logged.batch_id, logged.prompt_version, logged.headers) == (batch_id, PROMPT_VERSION, tuple(HEADERS))
    assert logged.proposals == proposed


def test_latest_finished_proposal_batch_by_default(store, propose):
    first, _ = propose(PROPOSED | {"EAN Karton": "gtin"})
    latest, _ = propose()
    propose(status="failed")
    assert logged_proposals(store, SUPPLIER).batch_id == latest
    assert logged_proposals(store, SUPPLIER, batch=first).batch_id == first


def test_only_the_suppliers_proposals_in_a_batch(store, b_path):
    batch_id = store.open_batch("tester")
    rows = read_xlsx(b_path, store)
    propose_mapping(store, FakeLLM(answer(PROPOSED | {"EAN Karton": "gtin"})), "C", HEADERS, rows)
    proposed = propose_mapping(store, FakeLLM(answer()), SUPPLIER, HEADERS, rows)
    store.close_batch()
    assert logged_proposals(store, SUPPLIER, batch=batch_id).proposals == proposed


def test_named_batch_must_be_finished(store, propose):
    failed, _ = propose(status="failed")
    with pytest.raises(ConfirmationRefused, match=f"{failed}.*failed"):
        logged_proposals(store, SUPPLIER, batch=failed)


def test_named_batch_must_hold_the_suppliers_proposals(store, propose):
    other, _ = propose(supplier="C")
    with pytest.raises(ConfirmationRefused, match=f"{other}.*no Mapping Proposals for B"):
        logged_proposals(store, SUPPLIER, batch=other)
    with pytest.raises(ConfirmationRefused, match="no-such-batch"):
        logged_proposals(store, SUPPLIER, batch="no-such-batch")


def test_no_proposal_batch_is_refused(store, propose):
    propose(supplier="C")
    propose(status="failed")
    with pytest.raises(ConfirmationRefused, match="no finished proposal batch for B"):
        logged_proposals(store, SUPPLIER)


def test_proposals_not_matching_the_headers_read_are_refused(store, propose):
    batch_id, _ = propose()
    # one header's proposal event lost from the log
    store.conn.execute("DELETE FROM stage_events WHERE stage = 'mapping_proposal' "
                       "AND json_extract(payload, '$.column') = 'ME'")
    with pytest.raises(ConfirmationRefused, match=f"{batch_id}.*do not match the headers"):
        logged_proposals(store, SUPPLIER)


# --- the confirmation itself


def confirm_b(store, logged, answers=PROPOSED, fills=KG, by="marcos"):
    store.open_batch("tester")
    try:
        return confirm(store, SUPPLIER, by, logged, answers, fills)
    finally:
        store.close_batch()


def test_confirmation_stores_the_mapping_with_who_and_when(store, propose):
    propose()
    logged = logged_proposals(store, SUPPLIER)
    mapping = confirm_b(store, logged)

    [stored] = store.mappings(SUPPLIER)
    assert stored == mapping
    assert (stored.state, stored.version, stored.confirmed_by) == (MappingState.CONFIRMED, 1, "marcos")
    assert stored.confirmed_at.startswith("2026-10-20T17:00:")  # the store's clock
    assert stored.fields == build_mapping(SUPPLIER, HEADERS, PROPOSED, KG).fields
    assert stage(store, "mapping_confirmation") == [{
        "supplier": SUPPLIER, "version": 1, "confirmed_by": "marcos",
        "confirmed_at": stored.confirmed_at, "proposal_batch": logged.batch_id,
    }]


def test_one_review_event_per_proposal(store, propose):
    propose()
    logged = logged_proposals(store, SUPPLIER)
    confirm_b(store, logged, PROPOSED | {"EAN": NONE, "EAN Karton": "gtin"})

    events = stage(store, "mapping_review")
    assert [e["column"] for e in events] == HEADERS
    by_column = {e["column"]: e for e in events}
    assert by_column["EAN Karton"] == {
        "supplier": SUPPLIER, "proposal_batch": logged.batch_id, "prompt_version": PROMPT_VERSION,
        "column": "EAN Karton", "proposed": NONE, "confidence": None, "chosen": "gtin", "corrected": True,
    }
    [ean] = [p for p in logged.proposals if p.column == "EAN"]
    assert (by_column["EAN"]["confidence"], by_column["EAN"]["chosen"]) == (ean.confidence, NONE)
    assert sorted(c for c, e in by_column.items() if e["corrected"]) == ["EAN", "EAN Karton"]


def test_one_field_set_event_per_fill(store, propose):
    propose()
    answers = PROPOSED | {"Herst.-Nr.": NONE}
    fills = KG | {"manufacturer_part_number": SameAs("supplier_article_number")}
    confirm_b(store, logged_proposals(store, SUPPLIER), answers, fills)
    assert stage(store, "mapping_field_set") == [
        {"supplier": SUPPLIER, "field": "manufacturer_part_number", "entry": {"same_as": "supplier_article_number"}},
        {"supplier": SUPPLIER, "field": "weight_unit", "entry": {"constant": "kg", "kind": "rule"}},
    ]


CONFIRMATION_STAGES = {"mapping_review", "mapping_field_set", "mapping_confirmation"}


def assert_refused_writes_nothing(store, logged, match, **kwargs):
    before = len(store.stage_events())
    with pytest.raises(ValueError, match=match):  # ConfirmationRefused is a ValueError
        confirm_b(store, logged, **kwargs)
    assert not {e.stage for e in store.stage_events()[before:]} & CONFIRMATION_STAGES


@pytest.mark.parametrize("by", ["", "   ", None])
def test_confirmation_needs_a_named_human(store, propose, by):
    propose()
    assert_refused_writes_nothing(store, logged_proposals(store, SUPPLIER), "named human", by=by)
    assert store.mappings(SUPPLIER) == []


def test_refused_answers_write_nothing(store, propose):
    propose()
    assert_refused_writes_nothing(store, logged_proposals(store, SUPPLIER), "gtin",
                                  answers=PROPOSED | {"EAN Karton": "gtin"})
    assert store.mappings(SUPPLIER) == []


def test_a_confirmed_supplier_is_not_confirmed_again(store, propose):
    # rule 7: once per Supplier; a changed format is drift detection's (D30)
    propose()
    logged = logged_proposals(store, SUPPLIER)
    confirm_b(store, logged)
    assert_refused_writes_nothing(store, logged, "already has confirmed mapping version 1")
    assert len(store.mappings(SUPPLIER)) == 1


def test_confirmation_uses_the_logged_headers(store, propose):
    propose()
    with pytest.raises(ValueError, match="not in the source.*Extra"):
        confirm_b(store, logged_proposals(store, SUPPLIER), answers=PROPOSED | {"Extra": NONE})


def test_confirmation_needs_an_open_batch(store, propose):
    propose()
    logged = logged_proposals(store, SUPPLIER)
    with pytest.raises(RuntimeError, match="batch"):
        confirm(store, SUPPLIER, "marcos", logged, PROPOSED, KG)
    assert store.mappings(SUPPLIER) == []
