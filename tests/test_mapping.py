import sqlite3
from dataclasses import replace
from pathlib import Path

import openpyxl
import pytest

from stammdaten.mapping import (
    Column,
    Constant,
    MappingState,
    Missing,
    SameAs,
    SupplierMapping,
    UnconfirmedMapping,
    load_mapping_file,
    store_confirmed_file,
)
from stammdaten.provenance import StageEvent
from stammdaten.record import FIELDS, IDENTIFIER_FIELDS, FieldKind
from stammdaten.store import Store

from test_store import Ticker

FIXTURE = Path(__file__).parent / "fixtures" / "wago_v0926_fixture.xlsx"
WAGO_TOML = Path(__file__).parents[1] / "src" / "stammdaten" / "suppliers" / "wago_v0926.toml"

HEADERS = ("Nr", "Text", "EAN", "Preis", "PE", "Gewicht")


def entries(**overrides):
    base = {
        "supplier_article_number": Column("Nr"),
        "manufacturer_part_number": SameAs("supplier_article_number"),
        "gtin": Column("EAN"),
        "manufacturer": Constant("Maker GmbH", FieldKind.LOOKUP),
        "name": Column("Text"),
        "net_purchase_price": Column("Preis", per="PE"),
        "currency": Constant("EUR", FieldKind.LOOKUP),
        "unit": Missing(),
        "weight": Column("Gewicht"),
        "weight_unit": Constant("kg", FieldKind.RULE),
    }
    base.update(overrides)
    return base


def proposal(supplier="supplier-a", **overrides):
    return SupplierMapping(supplier=supplier, fields=entries(**overrides), headers=HEADERS)


@pytest.fixture
def store():
    ticker = Ticker()
    return Store(sqlite3.connect(":memory:"), clock=ticker.now, new_batch_id=ticker.batch_id)


# --- the mapping itself


def test_a_proposal_covers_every_field_once():
    assert set(proposal().fields) == set(FIELDS)
    fields = entries()
    del fields["gtin"]
    with pytest.raises(ValueError, match="gtin"):
        SupplierMapping(supplier="s", fields=fields, headers=HEADERS)
    with pytest.raises(ValueError, match="colour"):
        SupplierMapping(supplier="s", fields={**entries(), "colour": Column("Text")}, headers=HEADERS)


@pytest.mark.parametrize("overrides, message", [
    ({"gtin": Column("GTIN")}, "GTIN"),
    ({"net_purchase_price": Column("Preis", per="Preiseinheit")}, "Preiseinheit"),
    ({"manufacturer_part_number": SameAs("colour")}, "colour"),
    ({"manufacturer_part_number": SameAs("manufacturer")}, "manufacturer"),
    ({"name": SameAs("name")}, "name"),
    ({"manufacturer": Constant(" ", FieldKind.LOOKUP)}, "manufacturer"),
    ({"manufacturer": Constant("Maker GmbH", FieldKind.MODEL)}, "model"),
    ({"manufacturer": Constant("Maker GmbH", FieldKind.VERBATIM)}, "verbatim"),
    ({"name": "Text"}, "name"),
    # rule 1: an identifier is copied from the source, never a constant
    ({"gtin": Constant("4006209000000", FieldKind.LOOKUP)}, "gtin"),
    ({"manufacturer_part_number": Constant("X-1", FieldKind.RULE)}, "manufacturer_part_number"),
    # the store key is read from a column: never a constant, never missing
    ({"supplier_article_number": Constant("X-1", FieldKind.LOOKUP),
      "manufacturer_part_number": Column("Nr")}, "supplier_article_number"),
    ({"supplier_article_number": Missing(), "manufacturer_part_number": Column("Nr")}, "supplier_article_number"),
    ({"supplier_article_number": SameAs("gtin"), "manufacturer_part_number": Column("Nr")},
     "supplier_article_number"),
    # `per` is a price's quantity, a column other than the price's own
    ({"weight": Column("Gewicht", per="PE")}, "weight"),
    ({"net_purchase_price": Column("Preis", per="Preis")}, "net_purchase_price"),
    # shapes normalisation can't build, which would crash a run (PR #30 review)
    ({"manufacturer_part_number": SameAs("gtin")}, "same_as 'gtin' must name a field before it"),
    ({"manufacturer_part_number": SameAs("name")}, "same_as 'name' must name a field before it"),
    ({"weight": Constant("1.000", FieldKind.RULE)}, "weight: a number is read from a column"),
    ({"net_purchase_price": Constant("5", FieldKind.LOOKUP)}, "net_purchase_price: a number is read from a column"),
])
def test_an_entry_must_point_at_something_real(overrides, message):
    with pytest.raises((ValueError, TypeError), match=message):
        proposal(**overrides)


def test_identifiers_lead_the_record():
    # The same_as order rule relies on it: an identifier can then only copy an identifier.
    assert FIELDS[:len(IDENTIFIER_FIELDS)] == IDENTIFIER_FIELDS


def test_a_source_without_gtin_or_part_number_leaves_them_missing():
    """Rule 3: a missing identifier stays missing and is flagged later; only the store key must exist."""
    mapping = proposal(gtin=Missing(), manufacturer_part_number=Missing())
    assert mapping.fields["gtin"] == Missing()


@pytest.mark.parametrize("headers", [(), ("Nr", "Nr", "Text", "EAN", "Preis", "PE", "Gewicht"), ("Nr", " ")])
def test_headers_are_named_and_unique(headers):
    with pytest.raises(ValueError):
        SupplierMapping(supplier="s", fields=entries(), headers=headers)


@pytest.mark.parametrize("supplier", ["", "  ", None])
def test_a_mapping_needs_a_supplier(supplier):
    with pytest.raises((ValueError, TypeError)):
        proposal(supplier=supplier)


def test_confirmed_needs_who_and_when_and_proposed_has_neither():
    with pytest.raises(ValueError, match="confirmed_by"):
        replace(proposal(), state=MappingState.CONFIRMED, confirmed_at="2026-10-22")
    with pytest.raises(ValueError, match="confirmed_by"):
        replace(proposal(), state=MappingState.CONFIRMED, confirmed_by=" ", confirmed_at="2026-10-22")
    with pytest.raises(ValueError, match="confirmed_at"):
        replace(proposal(), state=MappingState.CONFIRMED, confirmed_by="marcos")
    with pytest.raises(ValueError, match="proposed"):
        replace(proposal(), confirmed_by="marcos")


# --- criterion 1: stored per Supplier, with state, who confirmed it and when


def test_save_stores_a_numbered_proposal(store):
    assert store.save_mapping(proposal()) == 1
    assert store.save_mapping(proposal(unit=Column("Text"))) == 2
    assert store.save_mapping(proposal(supplier="supplier-b")) == 1

    stored = store.mappings("supplier-a")
    assert [m.version for m in stored] == [1, 2]
    assert stored[0] == replace(proposal(), version=1)
    assert stored[1].fields["unit"] == Column("Text")
    assert all(m.state is MappingState.PROPOSED for m in stored)


def test_only_a_fresh_proposal_can_be_saved(store):
    with pytest.raises(ValueError):
        store.save_mapping(replace(proposal(), version=3))
    with pytest.raises(ValueError):
        store.save_mapping(replace(proposal(), state=MappingState.CONFIRMED,
                                   confirmed_by="marcos", confirmed_at="2026-10-22"))
    assert store.mappings("supplier-a") == []


def test_confirm_records_who_and_when(store):
    store.save_mapping(proposal())
    confirmed = store.confirm_mapping("supplier-a", 1, by="marcos")

    expected = replace(proposal(), version=1, state=MappingState.CONFIRMED,
                       confirmed_by="marcos", confirmed_at="2026-10-20T17:00:02+00:00")
    assert confirmed == expected
    assert store.mappings("supplier-a") == [expected]


def test_confirm_can_carry_the_time_the_human_confirmed(store):
    store.save_mapping(proposal())
    confirmed = store.confirm_mapping("supplier-a", 1, by="marcos", at="2026-10-22")
    assert confirmed.confirmed_at == "2026-10-22"


@pytest.mark.parametrize("by", ["", "   ", None])
def test_confirm_needs_a_human(store, by):
    store.save_mapping(proposal())
    with pytest.raises((ValueError, TypeError)):
        store.confirm_mapping("supplier-a", 1, by=by)
    assert store.mappings("supplier-a")[0].state is MappingState.PROPOSED


@pytest.mark.parametrize("by, at", [
    ("marcos", ""), ("marcos", "   "), ("marcos", 20261022), ("", "2026-10-22"), (None, None),
])
def test_a_refused_confirmation_writes_nothing(store, by, at):
    """A confirmation is checked before it is written: a refused one leaves the
    proposal readable and still open to a valid confirmation."""
    store.save_mapping(proposal())
    with pytest.raises((ValueError, TypeError)):
        store.confirm_mapping("supplier-a", 1, by=by, at=at)
    assert store.mappings("supplier-a") == [replace(proposal(), version=1)]
    assert store.confirm_mapping("supplier-a", 1, by="marcos", at="2026-10-22").confirmed_at == "2026-10-22"


def test_confirm_refuses_unknown_versions(store):
    with pytest.raises(LookupError):
        store.confirm_mapping("supplier-a", 1, by="marcos")
    store.save_mapping(proposal())
    with pytest.raises(LookupError):
        store.confirm_mapping("supplier-a", 2, by="marcos")


# --- rule 2: an unconfirmed Mapping Proposal can't reach normalisation


def test_rule2_an_unconfirmed_proposal_does_not_pass_the_gate(store):
    store.save_mapping(proposal())
    store.open_batch(started_by="marcos")
    with pytest.raises(UnconfirmedMapping, match="supplier-a"):
        store.confirmed_mapping("supplier-a")


def test_rule2_a_supplier_without_any_mapping_does_not_pass_the_gate(store):
    store.open_batch(started_by="marcos")
    with pytest.raises(UnconfirmedMapping):
        store.confirmed_mapping("supplier-a")


def test_the_gate_is_used_inside_a_run(store):
    store.save_mapping(proposal())
    store.confirm_mapping("supplier-a", 1, by="marcos")
    with pytest.raises(RuntimeError, match="batch"):
        store.confirmed_mapping("supplier-a")


def test_the_gate_logs_which_mapping_the_run_uses(store):
    store.save_mapping(proposal())
    store.confirm_mapping("supplier-a", 1, by="marcos", at="2026-10-22")
    store.open_batch(started_by="marcos")
    store.confirmed_mapping("supplier-a")

    assert store.stage_events() == [StageEvent(
        batch_id="batch-1", ts="2026-10-20T17:00:03+00:00", stage="mapping",
        payload={"supplier": "supplier-a", "version": 1, "state": "confirmed",
                 "confirmed_by": "marcos", "confirmed_at": "2026-10-22"},
    )]


# --- rule 7: one confirmation per Supplier, reused until the format changes


def test_rule7_a_confirmed_mapping_is_reused_without_a_second_confirmation(tmp_path):
    path = tmp_path / "store.db"
    first = Store.open(path)
    first.save_mapping(proposal())
    first.confirm_mapping("supplier-a", 1, by="marcos")
    first.conn.close()

    again = Store.open(path)
    again.open_batch(started_by="marcos")
    reused = again.confirmed_mapping("supplier-a")
    assert reused.version == 1
    assert reused.confirmed_by == "marcos"
    assert reused.fields == proposal().fields


def test_rule7_a_confirmation_belongs_to_one_supplier(store):
    store.save_mapping(proposal("supplier-a"))
    store.save_mapping(proposal("supplier-b"))
    store.confirm_mapping("supplier-a", 1, by="marcos")
    store.open_batch(started_by="marcos")

    assert store.confirmed_mapping("supplier-a").version == 1
    with pytest.raises(UnconfirmedMapping, match="supplier-b"):
        store.confirmed_mapping("supplier-b")


def test_rule7_a_changed_mapping_needs_its_own_confirmation(store):
    store.save_mapping(proposal())
    store.confirm_mapping("supplier-a", 1, by="marcos")
    store.save_mapping(proposal(unit=Column("Text")))
    store.open_batch(started_by="marcos")

    with pytest.raises(UnconfirmedMapping, match="version 2"):
        store.confirmed_mapping("supplier-a")

    store.confirm_mapping("supplier-a", 2, by="marcos")
    assert store.confirmed_mapping("supplier-a").fields["unit"] == Column("Text")


def test_rule7_a_confirmation_is_given_once(store):
    store.save_mapping(proposal())
    store.confirm_mapping("supplier-a", 1, by="marcos", at="2026-10-22")
    with pytest.raises(ValueError, match="already confirmed"):
        store.confirm_mapping("supplier-a", 1, by="someone-else")
    assert store.mappings("supplier-a")[0].confirmed_by == "marcos"


def test_rule7_only_the_latest_version_can_be_confirmed(store):
    store.save_mapping(proposal())
    store.save_mapping(proposal(unit=Column("Text")))
    with pytest.raises(ValueError, match="latest"):
        store.confirm_mapping("supplier-a", 1, by="marcos")


# --- mapping files: a hand-coded mapping, confirmed by the human named in it

TOML_BODY = """
supplier = "supplier-a"
confirmed_by = "{by}"
confirmed_on = "{on}"
headers = ["Nr", "Text", "EAN", "Preis", "PE", "Gewicht"]

[fields]
supplier_article_number = {{ column = "Nr" }}
manufacturer_part_number = {{ same_as = "supplier_article_number" }}
gtin = {{ column = "EAN" }}
manufacturer = {{ constant = "Maker GmbH", kind = "lookup" }}
name = {{ column = "Text" }}
net_purchase_price = {{ column = "Preis", per = "PE" }}
currency = {{ constant = "EUR", kind = "lookup" }}
unit = {{ missing = true }}
weight = {{ column = "Gewicht" }}
weight_unit = {{ constant = "kg", kind = "rule" }}
"""


def mapping_file(tmp_path, by="marcos", on="2026-10-22", body=TOML_BODY):
    path = tmp_path / "mapping.toml"
    path.write_text(body.format(by=by, on=on), encoding="utf-8")
    return path


def test_a_mapping_file_reads_as_a_proposal_plus_its_confirmation(tmp_path):
    mapping, by, on = load_mapping_file(mapping_file(tmp_path))
    assert mapping == proposal()
    assert (by, on) == ("marcos", "2026-10-22")


@pytest.mark.parametrize("body_change", [
    ('{ column = "Nr" }', '{ column = "Nr", kind = "rule" }'),
    ('{ missing = true }', '{ missing = false }'),
    ('{ missing = true }', '{ }'),
    ('kind = "rule"', 'kind = "guess"'),
])
def test_a_mapping_file_entry_must_be_exactly_one_known_shape(tmp_path, body_change):
    with pytest.raises(ValueError):
        load_mapping_file(mapping_file(tmp_path, body=TOML_BODY.replace(*body_change)))


@pytest.mark.parametrize("by, on", [("", "2026-10-22"), ("marcos", ""), (" ", " "), ("marcos", "22.10.2026")])
def test_a_mapping_file_without_a_confirmation_is_not_stored_as_confirmed(store, tmp_path, by, on):
    with pytest.raises(ValueError):
        store_confirmed_file(store, mapping_file(tmp_path, by=by, on=on))
    assert store.mappings("supplier-a") == []


def test_a_mapping_file_may_write_the_date_as_a_toml_date(store, tmp_path):
    body = TOML_BODY.replace('confirmed_on = "{on}"', "confirmed_on = {on}")
    stored = store_confirmed_file(store, mapping_file(tmp_path, body=body))
    assert stored.confirmed_at == "2026-10-22"


def test_a_mapping_file_date_is_a_date_not_a_time(store, tmp_path):
    body = TOML_BODY.replace('confirmed_on = "{on}"', "confirmed_on = {on}")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        store_confirmed_file(store, mapping_file(tmp_path, on="2026-10-22T10:30:00", body=body))
    assert store.mappings("supplier-a") == []


def test_storing_a_mapping_file_confirms_it_as_the_human_named_in_it(store, tmp_path):
    stored = store_confirmed_file(store, mapping_file(tmp_path))
    assert stored == replace(proposal(), version=1, state=MappingState.CONFIRMED,
                             confirmed_by="marcos", confirmed_at="2026-10-22")


def test_rule7_storing_the_same_file_again_reuses_the_confirmation(store, tmp_path):
    path = mapping_file(tmp_path)
    store_confirmed_file(store, path)
    store_confirmed_file(store, path)
    assert [m.version for m in store.mappings("supplier-a")] == [1]


def test_rule7_a_changed_file_is_stored_as_a_new_confirmed_version(store, tmp_path):
    store_confirmed_file(store, mapping_file(tmp_path))
    changed = TOML_BODY.replace("unit = {{ missing = true }}", 'unit = {{ column = "Text" }}')
    stored = store_confirmed_file(store, mapping_file(tmp_path, body=changed))
    assert stored.version == 2
    assert stored.fields["unit"] == Column("Text")


# --- criterion 2: A's hand-coded mapping (D20)


def test_wago_mapping_follows_d20():
    mapping, _, _ = load_mapping_file(WAGO_TOML)
    assert mapping.supplier == "WAGO"
    assert mapping.fields == {
        "supplier_article_number": Column("Artikelnummer"),
        "manufacturer_part_number": SameAs("supplier_article_number"),
        "gtin": Column("GTIN /EAN Nummer"),
        "manufacturer": Constant("WAGO GmbH", FieldKind.LOOKUP),
        "name": Column("Bezeichung deutsch"),
        "net_purchase_price": Column("Listenpreis pro Preiseinheit", per="Preiseinheit"),
        "currency": Column("Währung"),
        "unit": Column("Mengeneinheit"),
        "weight": Column("Artikelgewicht in kg"),
        "weight_unit": Constant("kg", FieldKind.RULE),
    }


def test_wago_mapping_headers_are_the_fixture_headers():
    """Anchor: the fixture's header row, read from the workbook, not from the mapping."""
    mapping, _, _ = load_mapping_file(WAGO_TOML)
    wb = openpyxl.load_workbook(FIXTURE, read_only=True)
    try:
        header_row = [c.value for c in next(wb.worksheets[0].iter_rows())]
    finally:
        wb.close()
    assert list(mapping.headers) == header_row


def test_wago_mapping_is_confirmed_by_a_human(store):
    """Fails until the author has reviewed wago_v0926.toml and filled in
    confirmed_by and confirmed_on (#8): the agent never confirms in their name."""
    stored = store_confirmed_file(store, WAGO_TOML)
    assert stored.state is MappingState.CONFIRMED
    assert stored.confirmed_by.strip()
