"""Mapping Confirmation (#16, D30): the human's answers to the Mapping Proposals
become one Supplier Mapping. Plain code on the deterministic side; nothing here
calls a model."""

import sqlite3

import pytest

from stammdaten.confidence import PER
from stammdaten.confirm import (ConfirmationRefused, LoggedProposals, build_mapping, confirm, interact,
                                logged_proposals, reviews)
from stammdaten.eval.generator_b import HEADERS, SEED, generate
from stammdaten.mapping import (NONE, Column, Constant, MappingProposal, MappingState, Missing, SameAs,
                                SupplierMapping)
from stammdaten.propose import PROMPT_VERSION, propose_mapping
from stammdaten.reader import read_xlsx
from stammdaten.record import FieldKind
from stammdaten.store import Store

from test_propose import FakeLLM, answer
from test_store import CONNECTION_MODES, Ticker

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


def test_build_mapping_keeps_same_as_and_missing():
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


# PR #49 review: a refusal no answer can fix is found before the first prompt, not after.


def log_proposal_batch(store, headers):
    """A proposal batch as propose_mapping logs it, for headers the generator can't make."""
    batch_id = store.open_batch("tester")
    store.log_stage("read", {"headers": list(headers)})
    for header in headers:
        store.log_stage("mapping_proposal", {"supplier": SUPPLIER, "prompt_version": PROMPT_VERSION,
                                             "column": header, "field": NONE, "confidence": None,
                                             "self_report": "low"})
    store.close_batch()
    return batch_id


@pytest.mark.parametrize("headers, problem", [
    (["Art.-Nr.", " ", "Kurztext"], r"' ' is not named"),
    (["Art.-Nr.", "", "Kurztext"], r"'' is not named"),
    (["Art.-Nr.", "EAN", "EAN"], r"'EAN' is repeated"),
])
def test_headers_no_mapping_can_hold_are_refused_when_read(store, headers, problem):
    # the reader keeps a whitespace-only header; SupplierMapping refuses it whatever the answers
    batch_id = log_proposal_batch(store, headers)
    with pytest.raises(ConfirmationRefused, match=f"{batch_id}.*{problem}"):
        logged_proposals(store, SUPPLIER)


def test_logged_proposals_never_hold_such_headers():
    proposals = [MappingProposal(h, NONE, "low", None) for h in ("Art.-Nr.", " ")]
    with pytest.raises(ConfirmationRefused, match="' ' is not named"):
        LoggedProposals("b", PROMPT_VERSION, ("Art.-Nr.", " "), proposals)


# --- the confirmation itself


def confirm_b(store, logged, answers=PROPOSED, fills=KG, by="marcos"):
    store.open_batch("tester")
    try:
        return confirm(store, SUPPLIER, by, logged, answers, fills)
    finally:
        store.close_batch()


@pytest.mark.parametrize("mode", CONNECTION_MODES)
def test_a_confirmation_failing_at_its_last_write_stores_no_mapping_in_every_connection_mode(
        mode, b_path, monkeypatch):
    ticker = Ticker()
    store = Store(sqlite3.connect(":memory:", **CONNECTION_MODES[mode]), clock=ticker.now,
                  new_batch_id=ticker.batch_id)
    store.open_batch("tester")
    propose_mapping(store, FakeLLM(answer(PROPOSED)), SUPPLIER, HEADERS, read_xlsx(b_path, store))
    store.close_batch()
    logged = logged_proposals(store, SUPPLIER)
    log_stage = Store.log_stage

    def failing(self, stage, payload):
        if stage == "mapping_confirmation":
            raise ValueError("injected failure")
        return log_stage(self, stage, payload)
    monkeypatch.setattr(Store, "log_stage", failing)
    store.open_batch("tester")
    with pytest.raises(ValueError, match="injected failure"):
        confirm(store, SUPPLIER, "marcos", logged, PROPOSED, KG)
    store.close_batch("failed")
    assert store.mappings(SUPPLIER) == []
    # D30: what the human made of each proposal stays logged, in the failed batch
    assert len(stage(store, "mapping_review")) == len(HEADERS)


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


# --- the prompts (D30): a scripted human answers by prompt label


class Human:
    """Answers each prompt from a script keyed by the prompt's label, the text
    before `: `; a review prompt (`column -> target`) is keyed by its column and
    accepted with Enter unless scripted. Each key's answers are used in order."""

    def __init__(self, **script):
        self.script = {k: list(v) if isinstance(v, list) else [v] for k, v in script.items()}
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        assert len(self.prompts) <= 200, "the prompts don't end"  # e.g. a review that keeps starting over
        assert prompt.endswith(": "), prompt
        label = prompt[:-2]
        key = label.split(" -> ")[0] if " -> " in label else label
        if key in self.script and self.script[key]:
            return self.script[key].pop(0)
        if " -> " in label:
            return ""
        raise AssertionError(f"unscripted prompt {prompt!r}")


CONFIRM = {"Confirm as marcos? [y/N]": "y"}


@pytest.fixture
def logged(store, propose):
    propose()
    return logged_proposals(store, SUPPLIER)


def run_prompts(logged, human):
    said = []
    result = interact(logged, "marcos", human, said.append)
    return result, "\n".join(said)


def test_accepting_every_proposal(logged):
    human = Human(**{"weight_unit": "constant kg", "weight_unit kind": "rule"}, **CONFIRM)
    result, said = run_prompts(logged, human)
    assert result == (PROPOSED, KG)
    # everything shown before the confirmation is asked
    assert "weight_unit" in said and "constant 'kg' (rule)" in said


def test_proposals_asked_highest_confidence_first(logged):
    human = Human(**{"weight_unit": "constant kg", "weight_unit kind": "rule"}, **CONFIRM)
    _, said = run_prompts(logged, human)
    ranked = sorted(logged.proposals, key=lambda p: (p.confidence is None, -(p.confidence or 0)))
    asked = [p.split(" -> ")[0] for p in human.prompts if " -> " in p]
    assert asked == [p.column for p in ranked]
    assert asked[0] == "Preismenge" and asked[-2:] == ["EAN Karton", "Warengruppe"]
    # the table shows each Confidence, `-` for none
    assert "90.5%" in said and "-" in said


def test_correcting_a_proposal(logged):
    human = Human(**{"EAN": "none", "EAN Karton": "gtin", "weight_unit": "constant kg",
                     "weight_unit kind": "rule"}, **CONFIRM)
    (answers, _), _ = run_prompts(logged, human)
    assert answers == PROPOSED | {"EAN": NONE, "EAN Karton": "gtin"}


def test_an_unknown_target_is_asked_again(logged):
    human = Human(**{"Kurztext": ["title", " name "], "weight_unit": "constant kg",
                     "weight_unit kind": "rule"}, **CONFIRM)
    (answers, _), said = run_prompts(logged, human)
    assert answers["Kurztext"] == "name"
    assert "'title' is not a target" in said
    assert "Starting the review over" not in said  # asked again at once, not caught by the mapping check
    assert sum(p.startswith("Kurztext -> ") for p in human.prompts) == 2


def test_two_columns_for_one_field_the_human_picks_one(logged):
    human = Human(**{"EAN Karton": "gtin", "Column for gtin": ["3", "x", "2"], "weight_unit": "constant kg",
                     "weight_unit kind": "rule"}, **CONFIRM)
    (answers, _), said = run_prompts(logged, human)
    assert (answers["EAN"], answers["EAN Karton"]) == (NONE, "gtin")
    assert "1) EAN" in said and "2) EAN Karton" in said
    assert len([p for p in human.prompts if p.startswith("Column for gtin")]) == 3


def test_fills_as_same_as_and_missing(logged):
    human = Human(**{"Herst.-Nr.": "none", "manufacturer_part_number": "same_as supplier_article_number",
                     "weight_unit": "missing"}, **CONFIRM)
    (_, fills), _ = run_prompts(logged, human)
    assert fills == {"manufacturer_part_number": SameAs("supplier_article_number"), "weight_unit": Missing()}


def test_a_refused_fill_is_asked_again(logged):
    # a weight is a number: never a constant (SupplierMapping), so the human answers again
    human = Human(**{"Gewicht kg": "none", "weight": ["constant 0.5", "kilos", "missing"],
                     "weight kind": "rule", "weight_unit": "missing"}, **CONFIRM)
    (_, fills), said = run_prompts(logged, human)
    assert fills == {"weight": Missing(), "weight_unit": Missing()}
    assert "a number is read from a column" in said
    assert "constant <value>, same_as <field> or missing" in said


def test_a_constant_needs_a_kind(logged):
    human = Human(**{"weight_unit": "constant kg", "weight_unit kind": ["verbatim", "", "lookup"]}, **CONFIRM)
    (_, fills), _ = run_prompts(logged, human)
    assert fills == {"weight_unit": Constant("kg", FieldKind.LOOKUP)}


def test_answers_that_make_no_mapping_start_the_review_over(logged):
    # a quantity column with no price column: said why, then every proposal asked again
    human = Human(**{"Preis": ["none", ""], "weight_unit": "constant kg", "weight_unit kind": "rule"},
                  **CONFIRM)
    (answers, _), said = run_prompts(logged, human)
    assert answers == PROPOSED
    assert "no column for net_purchase_price" in said
    assert sum(p.startswith("Art.-Nr. -> ") for p in human.prompts) == 2


def test_no_store_key_column_starts_the_review_over(logged):
    human = Human(**{"Art.-Nr.": ["none", ""], "weight_unit": "constant kg", "weight_unit kind": "rule"},
                  **CONFIRM)
    (answers, _), said = run_prompts(logged, human)
    assert answers == PROPOSED
    assert "supplier_article_number" in said and "column of its own" in said


@pytest.mark.parametrize("reply", ["", "n", "no", "yes please", "Y "])
def test_anything_but_y_confirms_nothing(logged, reply):
    human = Human(**{"weight_unit": "constant kg", "weight_unit kind": "rule",
                     "Confirm as marcos? [y/N]": reply})
    result, _ = run_prompts(logged, human)
    assert (result is not None) == (reply.strip().lower() == "y")  # only `Y ` confirms here


# --- the command: python -m stammdaten confirm


@pytest.fixture
def db(tmp_path, b_path):
    """A store file holding one finished proposal batch for B."""
    path = tmp_path / "stammdaten.sqlite"
    s = Store.open(path)
    s.open_batch("tester")
    propose_mapping(s, FakeLLM(answer(PROPOSED)), SUPPLIER, HEADERS, read_xlsx(b_path, s))
    s.close_batch()
    s.conn.close()
    return path


def confirm_command(db, human, *extra):
    from stammdaten.__main__ import main
    return main(["confirm", "--supplier", SUPPLIER, "--by", "marcos", "--db", str(db), *extra], ask=human)


def test_the_command_confirms_and_reports(db, capsys):
    human = Human(**{"weight_unit": "constant kg", "weight_unit kind": "rule"}, **CONFIRM)
    assert confirm_command(db, human) == 0
    store = Store.open(db)
    [mapping] = store.mappings(SUPPLIER)
    assert (mapping.state, mapping.confirmed_by) == (MappingState.CONFIRMED, "marcos")
    [batch_id] = {e.batch_id for e in store.stage_events() if e.stage == "mapping_confirmation"}
    assert store.batch_status(batch_id) == "finished"
    assert f"{SUPPLIER} mapping version 1 confirmed by marcos" in capsys.readouterr().out


def test_the_command_needs_a_name(db):
    from stammdaten.__main__ import main
    with pytest.raises(SystemExit):
        main(["confirm", "--supplier", SUPPLIER, "--db", str(db)], ask=Human())


def test_declining_writes_nothing(db, capsys):
    before = len(Store.open(db).stage_events())
    human = Human(**{"weight_unit": "missing", "Confirm as marcos? [y/N]": "n"})
    assert confirm_command(db, human) == 1
    store = Store.open(db)
    assert store.mappings(SUPPLIER) == [] and len(store.stage_events()) == before
    assert store.conn.execute("SELECT COUNT(*) FROM batches").fetchone() == (1,)  # the proposal batch only
    assert "nothing stored" in capsys.readouterr().err


def test_end_of_input_writes_nothing(db, capsys):
    def gone(prompt):
        raise EOFError
    assert confirm_command(db, gone) == 1
    assert Store.open(db).mappings(SUPPLIER) == []
    assert "nothing stored" in capsys.readouterr().err


def test_a_confirmed_supplier_is_refused_before_any_prompt(db, capsys):
    confirm_command(db, Human(**{"weight_unit": "missing"}, **CONFIRM))
    human = Human()
    assert confirm_command(db, human) == 1
    assert human.prompts == []
    assert "already has confirmed mapping version 1" in capsys.readouterr().err


def test_no_proposals_is_refused(tmp_path, capsys):
    human = Human()
    assert confirm_command(tmp_path / "empty.sqlite", human) == 1
    assert human.prompts == [] and not (tmp_path / "empty.sqlite").exists()  # no store made on the way
    assert "no finished proposal batch for B" in capsys.readouterr().err


def test_a_named_proposal_batch(db, capsys):
    assert confirm_command(db, Human(), "--proposals", "no-such-batch") == 1
    assert "no-such-batch" in capsys.readouterr().err


@pytest.mark.parametrize("by", ["", "   "])
def test_a_blank_name_is_refused_before_any_prompt(logged, by):
    human = Human()
    with pytest.raises(ConfirmationRefused, match="named human"):
        interact(logged, by, human, lambda line: None)
    assert human.prompts == []


def test_the_command_refuses_a_blank_name_before_any_prompt(db, capsys):
    from stammdaten.__main__ import main
    human = Human()
    assert main(["confirm", "--supplier", SUPPLIER, "--by", "   ", "--db", str(db)], ask=human) == 1
    assert human.prompts == []
    assert "named human" in capsys.readouterr().err
    assert Store.open(db).conn.execute("SELECT COUNT(*) FROM batches").fetchone() == (1,)  # the proposal batch


def test_the_command_refuses_headers_no_mapping_can_hold_before_any_prompt(tmp_path, capsys):
    db = tmp_path / "stammdaten.sqlite"
    store = Store.open(db)
    log_proposal_batch(store, ["Art.-Nr.", " ", "Kurztext"])
    store.conn.close()
    human = Human()
    assert confirm_command(db, human) == 1
    assert human.prompts == []
    assert "' ' is not named" in capsys.readouterr().err


def test_a_confirmation_refused_after_the_prompts_fails_its_batch(db, capsys, monkeypatch):
    # e.g. a second confirmation that got in between the prompts and the write
    from stammdaten import confirm as module

    def refused(*args):
        raise ConfirmationRefused("B already has confirmed mapping version 1")
    monkeypatch.setattr(module, "confirm", refused)
    human = Human(**{"weight_unit": "missing"}, **CONFIRM)
    assert confirm_command(db, human) == 1
    store = Store.open(db)
    statuses = store.conn.execute("SELECT status FROM batches ORDER BY rowid").fetchall()
    assert statuses == [("finished",), ("failed",)]  # the proposal batch, then the confirmation's
    assert "Confirmation refused: B already has" in capsys.readouterr().err
