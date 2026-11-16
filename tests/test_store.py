import json
import sqlite3
from dataclasses import replace
from decimal import Decimal

import pytest

from stammdaten import provenance
from stammdaten.provenance import ProvenanceRecord, StageEvent
from stammdaten.record import FIELDS, FieldKind, FieldValue, PriceCells, Source
from stammdaten.store import Store

from test_record import SRC, fv, make_record

SUPPLIER = "supplier-a"


class Ticker:
    """Deterministic clock and batch IDs, so expected records are written by hand."""

    def __init__(self):
        self.ticks = 0
        self.batches = 0

    def now(self):
        self.ticks += 1
        return f"2026-10-20T17:00:{self.ticks:02d}+00:00"

    def batch_id(self):
        self.batches += 1
        return f"batch-{self.batches}"


def rows(store, sql, *params):
    return store.conn.execute(sql, params).fetchall()


# --- criterion 1: every field stored with source, Field Kind and Confidence


def test_upsert_stores_every_field_with_its_metadata(store):
    record = make_record(
        name=fv("Test article", kind=FieldKind.MODEL, confidence=0.4),
        weight=fv(None, kind=FieldKind.VERBATIM, confidence=0.0),
    )
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, record)

    stored = store.get(SUPPLIER, "A-1001")
    assert stored == record


def test_stored_values_are_text_and_null_never_a_guess(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(weight=fv(None)))

    by_field = dict(rows(
        store, "SELECT field, value FROM article_fields WHERE supplier_article_number = ?", "A-1001",
    ))
    assert by_field["gtin"] == "02000000000008"
    assert by_field["net_purchase_price"] == "12.34"
    assert by_field["weight"] is None
    assert set(by_field) == set(FIELDS)


def test_record_without_supplier_article_number_cannot_be_upserted(store):
    store.open_batch(started_by="marcos")
    with pytest.raises(ValueError):
        store.upsert(SUPPLIER, make_record(supplier_article_number=fv(None)))


def test_same_article_number_from_two_suppliers_are_two_records(store):
    store.open_batch(started_by="marcos")
    store.upsert("supplier-a", make_record())
    store.upsert("supplier-b", make_record(name=fv("Other name")))

    assert store.get("supplier-a", "A-1001").name.value == "Test article"
    assert store.get("supplier-b", "A-1001").name.value == "Other name"


# --- #10: the Exporter lists a Supplier's records


def test_records_lists_the_suppliers_records_in_article_number_order(store):
    store.open_batch(started_by="marcos")
    for key in ("B-2", "A-10", "A-2"):
        store.upsert(SUPPLIER, make_record(supplier_article_number=fv(key)))
    store.upsert("supplier-b", make_record(supplier_article_number=fv("A-1")))

    keys = [r.supplier_article_number.value for r in store.records(SUPPLIER)]
    assert keys == ["A-10", "A-2", "B-2"]  # text order, as SQLite and Python both sort


def test_records_are_returned_as_get_returns_them(store):
    record = make_record(weight=fv(None, confidence=0.0), net_purchase_price=fv(Decimal("5E-7")))
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, record)

    assert store.records(SUPPLIER) == [record] == [store.get(SUPPLIER, "A-1001")]


def test_records_of_a_supplier_with_none_is_empty(store):
    assert store.records(SUPPLIER) == []


# --- rule 5: every write is tagged with the batch ID of the run that made it


def test_upsert_outside_an_open_batch_is_refused(store):
    with pytest.raises(RuntimeError):
        store.upsert(SUPPLIER, make_record())


def test_upsert_after_the_batch_is_closed_is_refused(store):
    store.open_batch(started_by="marcos")
    store.close_batch()
    with pytest.raises(RuntimeError):
        store.upsert(SUPPLIER, make_record())


def test_every_field_row_carries_the_open_batch_id(store):
    batch_id = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())

    tags = rows(store, "SELECT DISTINCT batch_id FROM article_fields")
    assert tags == [(batch_id,)]


def test_a_changed_field_is_retagged_with_the_later_batch(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    store.close_batch()
    second = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=fv(Decimal("13.00"))))

    tags = dict(rows(store, "SELECT field, batch_id FROM article_fields"))
    assert tags["net_purchase_price"] == second
    assert tags["name"] == "batch-1"


def test_batch_row_records_who_when_and_status(store):
    batch_id = store.open_batch(started_by="marcos")
    store.close_batch(status="finished")

    assert rows(store, "SELECT batch_id, started_at, finished_at, started_by, status FROM batches") == [
        (batch_id, "2026-10-20T17:00:01+00:00", "2026-10-20T17:00:02+00:00", "marcos", "finished"),
    ]


def test_batch_status_reads_the_batch_row(store):
    finished = store.open_batch(started_by="marcos")
    store.close_batch(status="finished")
    failed = store.open_batch(started_by="marcos")
    store.close_batch(status="failed")
    still_open = store.open_batch(started_by="marcos")

    assert [store.batch_status(b) for b in (finished, failed, still_open)] == ["finished", "failed", "open"]
    assert store.batch_status("no-such-batch") is None


def test_only_one_batch_open_at_a_time(store):
    store.open_batch(started_by="marcos")
    with pytest.raises(RuntimeError):
        store.open_batch(started_by="marcos")


# --- rule 6: every write leaves a provenance record produced by code


def test_insert_leaves_one_provenance_record_per_field(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())

    records = store.provenance()
    assert [r.field for r in records] == list(FIELDS)
    assert records[2] == ProvenanceRecord(
        batch_id="batch-1",
        ts="2026-10-20T17:00:02+00:00",
        stage="upsert",
        supplier=SUPPLIER,
        supplier_article_number="A-1001",
        field="gtin",
        old=None,
        new={
            "value": "02000000000008",
            "source": {"file": "prices.xlsx", "sheet": "Sheet1", "column": "EAN", "row": 7},
            "kind": "verbatim",
            "confidence": 1.0,
        },
    )


def test_update_records_the_old_and_new_field_state(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    store.close_batch()
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=fv(Decimal("13.00"), kind=FieldKind.RULE, confidence=0.9)))

    records = [r for r in store.provenance() if r.batch_id == "batch-2"]
    assert records == [ProvenanceRecord(
        batch_id="batch-2",
        ts="2026-10-20T17:00:05+00:00",
        stage="upsert",
        supplier=SUPPLIER,
        supplier_article_number="A-1001",
        field="net_purchase_price",
        old={
            "value": "12.34",
            "source": {"file": "prices.xlsx", "sheet": "Sheet1", "column": "EAN", "row": 7},
            "kind": "verbatim",
            "confidence": 1.0,
            "batch_id": "batch-1",
        },
        new={
            "value": "13.00",
            "source": {"file": "prices.xlsx", "sheet": "Sheet1", "column": "EAN", "row": 7},
            "kind": "rule",
            "confidence": 0.9,
        },
    )]


def test_metadata_change_alone_is_a_write(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    store.close_batch()
    second = store.open_batch(started_by="marcos")
    moved = FieldValue("Test article", replace(SRC, row=8), FieldKind.VERBATIM, 1.0)
    store.upsert(SUPPLIER, make_record(name=moved))

    assert [r.field for r in store.provenance() if r.batch_id == second] == ["name"]


def test_unchanged_record_writes_nothing(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    store.close_batch()
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())

    assert [r for r in store.provenance() if r.batch_id == "batch-2"] == []
    assert rows(store, "SELECT DISTINCT batch_id FROM article_fields") == [("batch-1",)]


REPAIRED = FieldValue("0212345678909", SRC, FieldKind.RULE, 1.0, raw=212345678909)


def test_raw_value_is_stored_and_read_back(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=REPAIRED))

    assert store.get(SUPPLIER, "A-1001").gtin == REPAIRED
    assert store.records(SUPPLIER)[0].gtin == REPAIRED


def test_provenance_keeps_the_raw_value_of_a_repaired_field(store):
    # D31: the number as the cell held it, not its text, beside the padded value.
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=REPAIRED))

    [gtin] = [r for r in store.provenance() if r.field == "gtin"]
    assert gtin.new == {
        "value": "0212345678909",
        "source": {"file": "prices.xlsx", "sheet": "Sheet1", "column": "EAN", "row": 7},
        "kind": "rule",
        "confidence": 1.0,
        "raw": 212345678909,
    }


def test_unchanged_repaired_record_writes_nothing(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=REPAIRED))
    store.close_batch()
    second = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=REPAIRED))

    assert [r for r in store.provenance() if r.batch_id == second] == []


def test_raw_change_alone_is_a_write(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=REPAIRED))
    store.close_batch()
    second = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=replace(REPAIRED, raw="212345678909")))

    [gtin] = [r for r in store.provenance() if r.batch_id == second]
    assert gtin.old["raw"] == 212345678909 and gtin.new["raw"] == "212345678909"


def test_a_store_from_before_d31_gets_the_raw_column(tmp_path):
    path = tmp_path / "store.sqlite"
    old = Store(sqlite3.connect(path))
    old.open_batch(started_by="marcos")
    old.upsert(SUPPLIER, make_record())
    old.close_batch()
    old.conn.execute("ALTER TABLE article_fields DROP COLUMN raw")
    old.conn.commit()
    old.conn.close()

    store = Store(sqlite3.connect(path))
    assert "raw" in [c[1] for c in rows(store, "PRAGMA table_info(article_fields)")]
    assert store.get(SUPPLIER, "A-1001") == make_record()
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(gtin=REPAIRED))
    assert store.get(SUPPLIER, "A-1001").gtin == REPAIRED


def test_field_write_rolls_back_when_provenance_write_fails(store, monkeypatch):
    calls = []

    def failing_write(conn, record):
        calls.append(record)
        if len(calls) == 3:
            raise sqlite3.OperationalError("disk full")
        provenance.write(conn, record)

    monkeypatch.setattr("stammdaten.store.provenance.write", failing_write)
    store.open_batch(started_by="marcos")
    with pytest.raises(sqlite3.OperationalError):
        store.upsert(SUPPLIER, make_record())

    assert rows(store, "SELECT COUNT(*) FROM article_fields") == [(0,)]
    assert rows(store, "SELECT COUNT(*) FROM provenance") == [(0,)]


def test_provenance_writer_accepts_only_a_provenance_record(store):
    with pytest.raises(TypeError):
        provenance.write(store.conn, "upserted 10 fields for A-1001")
    with pytest.raises(TypeError):
        provenance.write(store.conn, {"field": "gtin"})


def test_provenance_payload_is_stored_as_canonical_json(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())

    (new,) = rows(store, "SELECT new FROM provenance WHERE field = 'gtin'")[0]
    assert new == json.dumps(json.loads(new), sort_keys=True, separators=(",", ":"))


# --- atomicity holds whatever transaction mode the caller's connection uses

CONNECTION_MODES = {
    "default": {},
    "isolation_level=None": {"isolation_level": None},
    "autocommit=True": {"autocommit": True},
    "autocommit=False": {"autocommit": False},
}


@pytest.mark.parametrize("mode", CONNECTION_MODES)
def test_field_write_and_provenance_are_atomic_in_every_connection_mode(mode, monkeypatch):
    store = Store(sqlite3.connect(":memory:", **CONNECTION_MODES[mode]))
    calls = []

    def failing_write(conn, record):
        calls.append(record)
        if len(calls) == 3:
            raise sqlite3.OperationalError("disk full")
        provenance.write(conn, record)

    monkeypatch.setattr("stammdaten.store.provenance.write", failing_write)
    store.open_batch(started_by="marcos")
    with pytest.raises(sqlite3.OperationalError):
        store.upsert(SUPPLIER, make_record())

    assert len(calls) == 3
    assert rows(store, "SELECT COUNT(*) FROM article_fields") == [(0,)]
    assert rows(store, "SELECT COUNT(*) FROM provenance") == [(0,)]


@pytest.mark.parametrize("mode", ["default", "isolation_level=None", "autocommit=True"])
def test_successful_upsert_is_committed(mode, tmp_path):
    path = tmp_path / "store.sqlite"
    store = Store(sqlite3.connect(path, **CONNECTION_MODES[mode]))
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())

    other = sqlite3.connect(path)
    assert other.execute("SELECT COUNT(*) FROM article_fields").fetchone() == (len(FIELDS),)
    assert other.execute("SELECT COUNT(*) FROM provenance").fetchone() == (len(FIELDS),)


@pytest.mark.parametrize("key", ["", "   "])
def test_blank_supplier_article_number_cannot_be_upserted(store, key):
    store.open_batch(started_by="marcos")
    with pytest.raises(ValueError):
        store.upsert(SUPPLIER, make_record(supplier_article_number=fv(key)))


@pytest.mark.parametrize("supplier", ["", "   ", None])
def test_blank_supplier_cannot_be_upserted(store, supplier):
    store.open_batch(started_by="marcos")
    with pytest.raises(ValueError):
        store.upsert(supplier, make_record())


# --- stage events: provenance for a stage as a whole, e.g. a file read (D21)

READ_PAYLOAD = {"file": "prices.xlsx", "sha256": "ab" * 32, "sheet": "Sheet1", "rows": 3}


def test_stage_event_is_tagged_with_the_open_batch(store):
    store.open_batch(started_by="marcos")
    store.log_stage("read", READ_PAYLOAD)

    assert store.stage_events() == [
        StageEvent(batch_id="batch-1", ts="2026-10-20T17:00:02+00:00", stage="read",
                   payload=READ_PAYLOAD),
    ]


def test_stage_event_outside_an_open_batch_is_refused(store):
    with pytest.raises(RuntimeError):
        store.log_stage("read", READ_PAYLOAD)
    assert rows(store, "SELECT COUNT(*) FROM stage_events") == [(0,)]


@pytest.mark.parametrize("stage", ["", "   ", None])
def test_stage_event_needs_a_stage_name(store, stage):
    store.open_batch(started_by="marcos")
    with pytest.raises(ValueError):
        store.log_stage(stage, READ_PAYLOAD)


def test_stage_event_writer_accepts_only_a_stage_event(store):
    with pytest.raises(TypeError):
        provenance.write_stage_event(store.conn, "read 3 rows from prices.xlsx")
    with pytest.raises(TypeError):
        provenance.write_stage_event(store.conn, READ_PAYLOAD)


def test_stage_event_payload_is_stored_as_canonical_json(store):
    store.open_batch(started_by="marcos")
    store.log_stage("read", READ_PAYLOAD)

    (payload,) = rows(store, "SELECT payload FROM stage_events")[0]
    assert payload == json.dumps(READ_PAYLOAD, sort_keys=True, separators=(",", ":"))


@pytest.mark.parametrize("mode", ["default", "isolation_level=None", "autocommit=True"])
def test_stage_event_is_committed(mode, tmp_path):
    path = tmp_path / "store.sqlite"
    store = Store(sqlite3.connect(path, **CONNECTION_MODES[mode]))
    store.open_batch(started_by="marcos")
    store.log_stage("read", READ_PAYLOAD)

    other = sqlite3.connect(path)
    assert other.execute("SELECT COUNT(*) FROM stage_events").fetchone() == (1,)


# --- the raw cells behind a price (#66, D31 amendment of 16.11.2026)

PRICE = FieldValue(Decimal("0.1234"), SRC, FieldKind.RULE, 1.0, raw=PriceCells(12.34, "100", "E"))


def test_price_cells_are_stored_and_read_back(store):
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=PRICE))

    assert store.get(SUPPLIER, "A-1001").net_purchase_price == PRICE
    assert store.records(SUPPLIER)[0].net_purchase_price == PRICE


def test_provenance_keeps_the_price_cells_as_read(store):
    # JSON keeps a number cell apart from a text cell: 12.34 and "100" stay as the cells held them.
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=PRICE))

    [price] = [r for r in store.provenance() if r.field == "net_purchase_price"]
    assert price.new["raw"] == {"price": 12.34, "per": "100", "per_column": "E"}
    (stored,) = rows(store, "SELECT raw FROM article_fields WHERE field = 'net_purchase_price'")[0]
    assert stored == '{"per":"100","per_column":"E","price":12.34}'


def test_a_price_stored_before_its_cells_were_kept_is_rewritten_once(store):
    # Point 4 of #66, ruled (i): the same value gains its cells under the new batch, once.
    store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=replace(PRICE, raw=None)))
    store.close_batch()
    second = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=PRICE))
    store.close_batch()
    third = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(net_purchase_price=PRICE))

    [price] = [r for r in store.provenance() if r.batch_id == second]
    assert price.field == "net_purchase_price"
    assert price.old["value"] == price.new["value"] == "0.1234"
    assert "raw" not in price.old
    assert [r for r in store.provenance() if r.batch_id == third] == []


# --- the records a batch accepted (#66, D24 amendment of 16.11.2026)


def log_normalise(store, accepted):
    store.log_stage("normalise", {"supplier": SUPPLIER, "rows": accepted, "accepted": accepted,
                                  "rejected": 0, "held": 0})


def test_a_batch_stores_the_records_it_upserted(store):
    batch = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record(supplier_article_number=fv("B-2")))
    store.upsert(SUPPLIER, make_record(supplier_article_number=fv("A-1")))
    log_normalise(store, 2)

    assert store.accepted_keys(batch, SUPPLIER) == ["A-1", "B-2"]
    assert rows(store, "SELECT batch_id, supplier, supplier_article_number FROM accepted_records"
                       " ORDER BY supplier_article_number") == [(batch, SUPPLIER, "A-1"), (batch, SUPPLIER, "B-2")]


def test_an_unchanged_record_is_still_accepted_by_the_later_batch(store):
    # D24: upsert leaves unchanged fields on their old batch, so only this list says the run had the record.
    first = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    log_normalise(store, 1)
    store.close_batch()
    second = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    log_normalise(store, 1)

    assert [r for r in store.provenance() if r.batch_id == second] == []
    assert store.accepted_keys(first, SUPPLIER) == ["A-1001"]
    assert store.accepted_keys(second, SUPPLIER) == ["A-1001"]


def test_the_same_record_twice_in_one_batch_is_one_key(store):
    batch = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    store.upsert(SUPPLIER, make_record(name=fv("Renamed")))
    log_normalise(store, 1)

    assert store.accepted_keys(batch, SUPPLIER) == ["A-1001"]


def test_accepted_keys_are_per_supplier_and_batch(store):
    first = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    store.upsert("supplier-b", make_record(supplier_article_number=fv("X-1")))
    store.close_batch()
    second = store.open_batch(started_by="marcos")

    assert store.accepted_keys(first, SUPPLIER) == ["A-1001"]
    assert store.accepted_keys(first, "supplier-b") == ["X-1"]
    assert store.accepted_keys(second, SUPPLIER) == []


def test_a_batch_with_no_upsert_accepted_nothing(store):
    batch = store.open_batch(started_by="marcos")
    log_normalise(store, 0)

    assert store.accepted_keys(batch, SUPPLIER) == []


def test_the_key_rolls_back_with_its_record(store, monkeypatch):
    calls = []

    def failing_write(conn, record):
        calls.append(record)
        if len(calls) == 3:
            raise sqlite3.OperationalError("disk full")
        provenance.write(conn, record)

    monkeypatch.setattr("stammdaten.store.provenance.write", failing_write)
    store.open_batch(started_by="marcos")
    with pytest.raises(sqlite3.OperationalError):
        store.upsert(SUPPLIER, make_record())

    assert rows(store, "SELECT COUNT(*) FROM accepted_records") == [(0,)]


def test_a_store_from_before_66_gains_the_table_and_its_runs_read_as_not_recorded(tmp_path):
    path = tmp_path / "store.sqlite"
    old = Store(sqlite3.connect(path))
    batch = old.open_batch(started_by="marcos")
    old.upsert(SUPPLIER, make_record())
    log_normalise(old, 1)
    old.close_batch()
    empty = old.open_batch(started_by="marcos")
    log_normalise(old, 0)
    old.close_batch()
    old.conn.execute("DROP TABLE accepted_records")
    old.conn.commit()
    old.conn.close()

    store = Store(sqlite3.connect(path))
    assert rows(store, "SELECT COUNT(*) FROM accepted_records") == [(0,)]
    assert store.accepted_keys(batch, SUPPLIER) is None  # accepted 1, none stored: not recorded, not "none"
    assert store.accepted_keys(empty, SUPPLIER) == []  # accepted 0: nothing missing
    new = store.open_batch(started_by="marcos")
    store.upsert(SUPPLIER, make_record())
    log_normalise(store, 1)
    assert store.accepted_keys(new, SUPPLIER) == ["A-1001"]
