"""Mapping Proposals (#15, D12, D13, D29), with a fake LLM, never the network.
The model proposes a target for every column of B; Confidence comes from the
values, and the self-report is logged but never used."""

import json
import sqlite3

import jsonschema
import pytest

from stammdaten.confidence import column_confidence
from stammdaten.eval.generator_b import HEADERS, SEED, generate
from stammdaten.mapping import Column, Missing, SupplierMapping
from stammdaten.propose import PROMPT_VERSION, SCHEMA, MappingProposal, ProposalRefused, main, propose_mapping
from stammdaten.reader import RawCell, RawRow, read_xlsx
from stammdaten.record import FIELDS, Source
from stammdaten.rows import process_rows
from stammdaten.store import Store

SUPPLIER = "B"
# What a right answer for B looks like: both EANs as gtin, the human picks one in #16 (D29).
TARGETS = {
    "Art.-Nr.": "supplier_article_number", "Hersteller": "manufacturer",
    "Herst.-Nr.": "manufacturer_part_number", "EAN": "gtin", "EAN Karton": "gtin",
    "Kurztext": "name", "Preis": "net_purchase_price", "Preismenge": "net_purchase_price.per",
    "Währung": "currency", "ME": "unit", "Gewicht kg": "weight", "Warengruppe": "none",
}


def answer(targets=TARGETS, self_report="high"):
    return {"mappings": [{"column": c, "field": f, "self_report": self_report} for c, f in targets.items()]}


class FakeLLM:
    """Returns a set answer, checked against the schema as GroqLLM checks it (D28)."""

    def __init__(self, result):
        self.result = result
        self.calls = []

    def complete_json(self, *, prompt_version, messages, schema):
        self.calls.append({"prompt_version": prompt_version, "messages": messages, "schema": schema})
        jsonschema.Draft202012Validator(schema).validate(self.result)
        return self.result


class NoCallLLM:
    def complete_json(self, **_):
        raise AssertionError("rule 2: no LLM call for a Supplier with a confirmed mapping")


@pytest.fixture(scope="module")
def b_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("b") / "b.xlsx"
    path.write_bytes(generate(SEED)["workbook"])
    return path


@pytest.fixture
def store():
    s = Store(sqlite3.connect(":memory:"))
    s.open_batch("tester")
    return s


@pytest.fixture
def b(store, b_path):
    return read_xlsx(b_path, store)


def events(store, stage):
    return [e.payload for e in store.stage_events() if e.stage == stage]


def test_every_column_assigned_to_a_field_gets_a_value_based_confidence(store, b):
    reversed_answer = dict(reversed(TARGETS.items()))  # the source's order, whatever the model's
    proposals = propose_mapping(store, FakeLLM(answer(reversed_answer)), SUPPLIER, HEADERS, b)
    assert proposals == [
        MappingProposal(column, target, "high",
                        None if target == "none" else column_confidence(target, column, b))
        for column, target in TARGETS.items()
    ]
    assert [p.column for p in proposals] == HEADERS  # in the source's order


def test_one_mapping_proposal_event_per_column(store, b):
    proposals = propose_mapping(store, FakeLLM(answer()), SUPPLIER, HEADERS, b)
    assert events(store, "mapping_proposal") == [
        {"supplier": SUPPLIER, "prompt_version": PROMPT_VERSION, "column": p.column,
         "field": p.target, "confidence": p.confidence, "self_report": p.self_report}
        for p in proposals
    ]


def test_the_self_report_is_logged_and_has_no_effect_on_confidence(store, b):
    high = propose_mapping(store, FakeLLM(answer(self_report="high")), SUPPLIER, HEADERS, b)
    low = propose_mapping(store, FakeLLM(answer(self_report="low")), SUPPLIER, HEADERS, b)
    assert [p.confidence for p in high] == [p.confidence for p in low]
    assert {e["self_report"] for e in events(store, "mapping_proposal")} == {"high", "low"}


def test_one_call_with_the_prompt_version_and_the_headers_only(store, b):
    llm = FakeLLM(answer())
    propose_mapping(store, llm, SUPPLIER, HEADERS, b)
    [call] = llm.calls
    assert call["prompt_version"] == PROMPT_VERSION == "column-mapping/1"
    assert call["schema"] == SCHEMA
    assert call["messages"][-1]["content"] == "Column headers: " + json.dumps(HEADERS, ensure_ascii=False)
    sent = json.dumps(call["messages"], ensure_ascii=False)
    # D29: headers only, no cell value of a row (short values like "Stk" could match the prompt's own words)
    for cell in b[0].cells.values():
        if cell.cell_type == "s" and len(cell.value) > 4:
            assert cell.value not in sent


def test_the_schema_meets_strict_mode():
    # Groq's strict mode: every object lists all its properties as required, and no others
    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)
    found = list(objects(SCHEMA))
    assert len(found) == 2
    for obj in found:
        assert obj["additionalProperties"] is False
        assert sorted(obj["required"]) == sorted(obj["properties"])


def without(column):
    return {c: f for c, f in TARGETS.items() if c != column}


@pytest.mark.parametrize("targets, unknown, missing, duplicate", [
    # D29: rule 1 in column form, a column the source doesn't hold, never matched loosely
    pytest.param({**without("Währung"), "Waehrung": "currency"}, 1, ["Währung"], [], id="renamed"),
    pytest.param({**TARGETS, "Rabatt": "none"}, 1, [], [], id="extra"),
    pytest.param(without("ME"), 0, ["ME"], [], id="left-out"),
])
def test_an_answer_that_doesnt_name_every_header_once_is_refused(store, b, targets, unknown, missing, duplicate):
    with pytest.raises(ProposalRefused):
        propose_mapping(store, FakeLLM(answer(targets)), SUPPLIER, HEADERS, b)
    assert events(store, "mapping_proposal") == []
    # names of source headers only; a column the model made up is counted, never logged (D28)
    assert events(store, "mapping_proposal_refused") == [
        {"supplier": SUPPLIER, "prompt_version": PROMPT_VERSION,
         "unknown": unknown, "missing": missing, "duplicate": duplicate}]


def test_a_header_named_twice_is_refused(store, b):
    twice = answer()
    twice["mappings"].append({"column": "EAN", "field": "none", "self_report": "low"})
    with pytest.raises(ProposalRefused):
        propose_mapping(store, FakeLLM(twice), SUPPLIER, HEADERS, b)
    assert events(store, "mapping_proposal") == []
    assert events(store, "mapping_proposal_refused")[0]["duplicate"] == ["EAN"]


def test_no_rows_read_are_refused_before_any_call(store):
    llm = FakeLLM(answer())
    with pytest.raises(ValueError, match="no rows"):
        propose_mapping(store, llm, SUPPLIER, HEADERS, [])
    assert llm.calls == []


def b_mapping(store, **columns):
    """A confirmed mapping for B reading only the given fields from columns."""
    fields = {f: Column(columns[f]) if f in columns else Missing() for f in FIELDS}
    version = store.save_mapping(SupplierMapping(SUPPLIER, fields, tuple(HEADERS)))
    return store.confirm_mapping(SUPPLIER, version, by="Tester")


def test_a_weight_unit_counts_only_where_the_proposed_weight_column_holds_a_weight(store):
    # D29 amended after the PR #48 review: process_rows empties the unit wherever the weight is missing
    headers = ["Nr", "Name", "Gewicht", "Einheit"]
    cells = [{"Nr": "1", "Name": "a", "Gewicht": 0.5, "Einheit": "kg"},
             {"Nr": "2", "Name": "b", "Einheit": "kg"},
             {"Nr": "3", "Name": "c", "Gewicht": "ca. 4 g", "Einheit": "kg"}]  # filled, but no weight
    unit_rows = [RawRow("u.xlsx", "S", n, {h: RawCell(v, "n" if isinstance(v, float) else "s",
                                                      Source("u.xlsx", "S", "ABCD"[headers.index(h)], n))
                                           for h, v in row.items()})
                 for n, row in enumerate(cells, start=2)]
    targets = {"Nr": "supplier_article_number", "Name": "name", "Gewicht": "weight", "Einheit": "weight_unit"}
    proposals = propose_mapping(store, FakeLLM(answer(targets)), "U", headers, unit_rows)
    assert proposals[3].confidence == 1 / 3
    no_weight = propose_mapping(store, FakeLLM(answer({**targets, "Gewicht": "none"})), "U", headers, unit_rows)
    assert no_weight[3].confidence == 0  # no column proposed for the weight: the unit is empty everywhere

    # the same share of units survives process_rows under the mapping the first answer describes
    fields = {f: Missing() for f in FIELDS} | {f: Column(h) for h, f in targets.items()}
    version = store.save_mapping(SupplierMapping("U", fields, tuple(headers)))
    store.confirm_mapping("U", version, by="Tester")
    accepted = process_rows(store, "U", unit_rows).accepted
    assert [r.weight_unit.value for r in accepted] == ["kg", None, None]

def test_rule_2_a_confirmed_mapping_is_returned_without_an_llm_call(store, b):
    confirmed = b_mapping(store, supplier_article_number="Art.-Nr.", name="Kurztext")
    assert propose_mapping(store, NoCallLLM(), SUPPLIER, HEADERS, b) == confirmed
    assert events(store, "mapping_proposal") == []
    assert events(store, "llm_call") == []


def test_rule_1_a_wrong_identifier_column_can_only_copy_from_the_source(store, b):
    # D29 amended: B's Preis holds 386 number cells, 8 empty ones and 6 text prices (price.decimal_comma)
    wrong = {**TARGETS, "Art.-Nr.": "none", "Preis": "supplier_article_number"}
    proposals = propose_mapping(store, FakeLLM(answer(wrong)), SUPPLIER, HEADERS, b)
    assert next(p for p in proposals if p.column == "Preis").confidence == 6 / 400

    b_mapping(store, supplier_article_number="Preis", name="Kurztext")
    result = process_rows(store, SUPPLIER, b)
    rejected = [r for r in result.rejections if r.field == "supplier_article_number"]
    assert len({r.row for r in rejected}) == 394
    assert [r.rule for r in rejected].count("identifier.number_cell") == 386
    assert [r.rule for r in rejected].count("identifier.missing") == 8
    assert len(result.accepted) == 6
    by_row = {row.row: row for row in b}
    for record in result.accepted:
        value = record.supplier_article_number
        assert value.value == by_row[value.source.row].cells["Preis"].value


# --- python -m stammdaten.propose: one batch, proposals ranked by Confidence


def cli(tmp_path, b_path, monkeypatch, result, key_line="GROQ_API_KEY=test-key\n"):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    env_file = tmp_path / "test.env"
    env_file.write_text(key_line, encoding="utf-8")
    llm = FakeLLM(result)
    db = tmp_path / "store.sqlite"
    argv = ["--supplier", SUPPLIER, "--input", str(b_path), "--db", str(db), "--by", "tester"]
    code = main(argv, env_file=env_file, llm_factory=lambda store, key: llm)
    return code, db, llm


def statuses(db):
    with sqlite3.connect(db) as conn:
        return [status for (status,) in conn.execute("SELECT status FROM batches")]


def test_the_command_prints_the_proposals_ranked_by_confidence(tmp_path, b_path, monkeypatch, capsys):
    code, db, llm = cli(tmp_path, b_path, monkeypatch, answer())
    assert code == 0 and len(llm.calls) == 1
    assert statuses(db) == ["finished"]
    logged = [e.payload for e in Store.open(db).stage_events() if e.stage == "mapping_proposal"]
    assert [p["column"] for p in logged] == HEADERS  # the header row the reader logged, in its order
    # highest Confidence first, ties in the source's order, `none` (no Confidence) last
    ranked = sorted(logged, key=lambda p: (p["confidence"] is None, -(p["confidence"] or 0)))
    rows = [line.split("\t") for line in capsys.readouterr().out.splitlines() if "\t" in line][1:]
    assert rows == [["-" if p["confidence"] is None else f"{p['confidence']:.1%}", p["column"], p["field"],
                     p["self_report"]] for p in ranked]


def test_without_a_key_nothing_is_opened_or_sent(tmp_path, b_path, monkeypatch, capsys):
    code, db, llm = cli(tmp_path, b_path, monkeypatch, answer(), key_line="OTHER=x\n")
    assert code == 1 and llm.calls == []
    assert "GROQ_API_KEY" in capsys.readouterr().err
    assert not db.exists()


def test_a_refused_answer_fails_the_batch(tmp_path, b_path, monkeypatch, capsys):
    code, db, _ = cli(tmp_path, b_path, monkeypatch, answer(without("ME")))
    assert code == 1
    assert statuses(db) == ["failed"]
    assert "ProposalRefused" in capsys.readouterr().err


def test_with_a_confirmed_mapping_the_command_proposes_nothing(tmp_path, b_path, monkeypatch, capsys):
    store = Store.open(tmp_path / "store.sqlite")
    b_mapping(store, supplier_article_number="Art.-Nr.", name="Kurztext")
    store.conn.close()
    code, _, llm = cli(tmp_path, b_path, monkeypatch, answer())
    assert code == 0 and llm.calls == []
    assert "confirmed" in capsys.readouterr().out
