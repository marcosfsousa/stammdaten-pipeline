"""SQLite article store. Every field write is tagged with the open batch (rule 5)
and leaves a provenance record in the same transaction (rule 6)."""

import json
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timezone
from decimal import Decimal

from stammdaten import mapping, provenance, value_review
from stammdaten.mapping import MappingState, SupplierMapping, UnconfirmedMapping
from stammdaten.provenance import ProvenanceRecord, StageEvent
from stammdaten.record import DECIMAL_FIELDS, FIELDS, ArticleRecord, FieldKind, FieldValue, PriceCells, Source
from stammdaten.value_review import Decision, ValueReview

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    started_by TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS article_fields (
    supplier TEXT NOT NULL,
    supplier_article_number TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    confidence REAL NOT NULL,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    raw TEXT,
    PRIMARY KEY (supplier, supplier_article_number, field)
);
CREATE TABLE IF NOT EXISTS accepted_records (
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    supplier TEXT NOT NULL,
    supplier_article_number TEXT NOT NULL,
    PRIMARY KEY (batch_id, supplier, supplier_article_number)
);
"""


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_batch_id():
    return f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def _state(field_value: FieldValue) -> dict:
    value = field_value.value
    source = field_value.source
    state = {
        "value": None if value is None else str(value),
        "source": {"file": source.file, "sheet": source.sheet, "column": source.column, "row": source.row},
        "kind": field_value.kind.value,
        "confidence": float(field_value.confidence),
    }
    raw = field_value.raw
    if raw is not None:  # a repaired value (D31) or a price (#66); no other state changes
        state["raw"] = asdict(raw) if isinstance(raw, PriceCells) else raw
    return state


class Store:
    def __init__(self, conn: sqlite3.Connection, clock=_utc_now, new_batch_id=_new_batch_id):
        self.conn = conn
        self._clock = clock
        self._new_batch_id = new_batch_id
        self._batch_id = None
        conn.executescript(SCHEMA + provenance.SCHEMA + ";" + provenance.STAGE_SCHEMA + ";" + mapping.SCHEMA
                           + ";" + value_review.SCHEMA)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(article_fields)")]
        if "raw" not in columns:  # a store from before D31
            with conn:
                conn.execute("ALTER TABLE article_fields ADD COLUMN raw TEXT")

    @classmethod
    def open(cls, path, **kwargs):
        return cls(sqlite3.connect(path), **kwargs)

    @property
    def batch_id(self) -> str | None:
        """The open batch, or None."""
        return self._batch_id

    def open_batch(self, started_by: str) -> str:
        if self._batch_id is not None:
            raise RuntimeError(f"batch {self._batch_id} is still open")
        batch_id = self._new_batch_id()
        with self.conn:
            self.conn.execute(
                "INSERT INTO batches (batch_id, started_at, started_by, status) VALUES (?, ?, ?, 'open')",
                (batch_id, self._clock(), started_by),
            )
        self._batch_id = batch_id
        return batch_id

    def close_batch(self, status: str = "finished") -> None:
        if self._batch_id is None:
            raise RuntimeError("no batch is open")
        with self.conn:
            self.conn.execute(
                "UPDATE batches SET finished_at = ?, status = ? WHERE batch_id = ?",
                (self._clock(), status, self._batch_id),
            )
        self._batch_id = None

    def batch_status(self, batch_id: str) -> str | None:
        """`open`, the status it was closed with, or None for no such batch."""
        row = self.conn.execute("SELECT status FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()
        return None if row is None else row[0]

    def upsert(self, supplier: str, record: ArticleRecord) -> None:
        if self._batch_id is None:
            raise RuntimeError("upsert outside an open batch")
        if not isinstance(supplier, str) or not supplier.strip():
            raise ValueError("a record cannot be upserted without a supplier")
        key = record.supplier_article_number.value
        if key is None or not key.strip():
            raise ValueError("a record without a supplier article number cannot be upserted")

        ts = self._clock()
        current = self._current_states(supplier, key)
        with self.atomic():
            # Even when no field changes: the batch accepted the record (D24 amendment, #66).
            self.conn.execute(
                "INSERT OR IGNORE INTO accepted_records (batch_id, supplier, supplier_article_number)"
                " VALUES (?, ?, ?)",
                (self._batch_id, supplier, key),
            )
            for field in FIELDS:
                new = _state(getattr(record, field))
                old = current.get(field)
                if old is not None and {k: v for k, v in old.items() if k != "batch_id"} == new:
                    continue
                self.conn.execute(
                    "INSERT INTO article_fields"
                    " (supplier, supplier_article_number, field, value, source, kind, confidence, batch_id, raw)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT (supplier, supplier_article_number, field) DO UPDATE SET"
                    " value = excluded.value, source = excluded.source, kind = excluded.kind,"
                    " confidence = excluded.confidence, batch_id = excluded.batch_id, raw = excluded.raw",
                    (supplier, key, field, new["value"], provenance.to_json(new["source"]),
                     new["kind"], new["confidence"], self._batch_id, provenance.to_json(new.get("raw"))),
                )
                provenance.write(self.conn, ProvenanceRecord(
                    batch_id=self._batch_id,
                    ts=ts,
                    stage="upsert",
                    supplier=supplier,
                    supplier_article_number=key,
                    field=field,
                    old=old,
                    new=new,
                ))

    def accepted_keys(self, batch_id: str, supplier: str) -> list[str] | None:
        """The supplier article numbers the batch accepted for the Supplier, in
        order, or None when they were not recorded: a batch from before #66
        whose `normalise` events count more accepted rows than are stored."""
        keys = [k for (k,) in self.conn.execute(
            "SELECT supplier_article_number FROM accepted_records WHERE batch_id = ? AND supplier = ?"
            " ORDER BY supplier_article_number",
            (batch_id, supplier),
        )]
        counted = sum(
            payload["accepted"]
            for (text,) in self.conn.execute(
                "SELECT payload FROM stage_events WHERE batch_id = ? AND stage = 'normalise'", (batch_id,))
            if (payload := provenance.from_json(text)).get("supplier") == supplier
        )
        return None if counted > len(keys) else keys

    def log_stage(self, stage: str, payload: dict) -> None:
        if self._batch_id is None:
            raise RuntimeError("stage event outside an open batch")
        if not isinstance(stage, str) or not stage.strip():
            raise ValueError("a stage event needs a stage name")
        with self.atomic():
            provenance.write_stage_event(self.conn, StageEvent(
                batch_id=self._batch_id, ts=self._clock(), stage=stage, payload=payload,
            ))

    def save_mapping(self, proposal: SupplierMapping) -> int:
        """Store a Mapping Proposal as the Supplier's next version, unconfirmed."""
        if not isinstance(proposal, SupplierMapping):
            raise TypeError(f"expected SupplierMapping, not {type(proposal).__name__}")
        if proposal.version is not None or proposal.state is not MappingState.PROPOSED:
            raise ValueError("only a new, unconfirmed proposal can be saved; a stored version is never edited")
        with self.atomic():
            (latest,) = self.conn.execute(
                "SELECT MAX(version) FROM supplier_mappings WHERE supplier = ?", (proposal.supplier,)
            ).fetchone()
            version = (latest or 0) + 1
            self.conn.execute(
                "INSERT INTO supplier_mappings (supplier, version, fields, headers, state, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (proposal.supplier, version, mapping.fields_to_json(proposal.fields),
                 json.dumps(list(proposal.headers), ensure_ascii=False),
                 MappingState.PROPOSED.value, self._clock()),
            )
        return version

    def confirm_mapping(self, supplier: str, version: int, by: str, at: str | None = None) -> SupplierMapping:
        """The Mapping Confirmation: a named human approves the latest version, once.
        `at` is when they confirmed it, if not now (a reviewed mapping file)."""
        with self.atomic():
            versions = self.mappings(supplier)
            current = next((m for m in versions if m.version == version), None)
            if current is None:
                raise LookupError(f"{supplier} has no mapping version {version}")
            if current.state is MappingState.CONFIRMED:
                raise ValueError(f"{supplier} mapping version {version} is already confirmed")
            if version != versions[-1].version:
                raise ValueError(f"only the latest version of {supplier}'s mapping can be confirmed, "
                                 f"version {versions[-1].version}")
            # Built before the write, so a confirmation the model refuses is never stored.
            confirmed = replace(current, state=MappingState.CONFIRMED, confirmed_by=by,
                                confirmed_at=self._clock() if at is None else at)
            self.conn.execute(
                "UPDATE supplier_mappings SET state = ?, confirmed_by = ?, confirmed_at = ?"
                " WHERE supplier = ? AND version = ?",
                (confirmed.state.value, confirmed.confirmed_by, confirmed.confirmed_at, supplier, version),
            )
        return confirmed

    def confirmed_mapping(self, supplier: str) -> SupplierMapping:
        """The gate before normalisation (rule 2): the Supplier's latest mapping,
        only if a human confirmed it. Logs which version the run uses."""
        if self._batch_id is None:
            raise RuntimeError("a mapping is used inside an open batch")
        versions = self.mappings(supplier)
        if not versions:
            raise UnconfirmedMapping(f"{supplier} has no Supplier Mapping")
        latest = versions[-1]
        if latest.state is not MappingState.CONFIRMED:
            raise UnconfirmedMapping(f"{supplier} mapping version {latest.version} is not confirmed")
        self.log_stage("mapping", {
            "supplier": supplier,
            "version": latest.version,
            "state": latest.state.value,
            "confirmed_by": latest.confirmed_by,
            "confirmed_at": latest.confirmed_at,
        })
        return latest

    def save_value_review(self, review: ValueReview) -> ValueReview:
        """Store a Value Review decision once, with its stage event (D31). A key
        already decided is refused: a decision is never edited."""
        if self._batch_id is None:
            raise RuntimeError("a Value Review decision is saved inside an open batch")
        if not isinstance(review, ValueReview):
            raise TypeError(f"expected ValueReview, not {type(review).__name__}")
        if review.decided_at is not None or review.batch_id is not None:
            raise ValueError("when and in which batch a decision was stored is set by the store")
        saved = replace(review, decided_at=self._clock(), batch_id=self._batch_id)
        with self.atomic():
            key = (saved.supplier, saved.supplier_article_number, saved.column, saved.raw)
            if self.value_review(*key) is not None:
                raise ValueError(f"{saved.supplier} {saved.supplier_article_number} {saved.column} "
                                 f"{saved.raw!r} is already decided")
            self.conn.execute(
                "INSERT INTO value_reviews (supplier, supplier_article_number, column_header, raw, proposed,"
                " decision, value, decided_by, decided_at, pending_batch, batch_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (saved.supplier, saved.supplier_article_number, saved.column, provenance.to_json(saved.raw),
                 saved.proposed, saved.decision.value, saved.value, saved.decided_by, saved.decided_at,
                 saved.pending_batch, saved.batch_id),
            )
            self.log_stage("value_review", {
                "supplier": saved.supplier, "supplier_article_number": saved.supplier_article_number,
                "column": saved.column, "raw": saved.raw, "proposed": saved.proposed,
                "decision": saved.decision.value, "value": saved.value, "decided_by": saved.decided_by,
                "decided_at": saved.decided_at, "pending_batch": saved.pending_batch,
            })
        return saved

    def value_review(self, supplier: str, supplier_article_number: str, column: str, raw) -> ValueReview | None:
        """The decision for this repaired cell, or None. `raw` is matched as JSON,
        so a number and its text are different keys."""
        row = self.conn.execute(
            "SELECT proposed, decision, value, decided_by, decided_at, pending_batch, batch_id"
            " FROM value_reviews WHERE supplier = ? AND supplier_article_number = ? AND column_header = ?"
            " AND raw = ?",
            (supplier, supplier_article_number, column, provenance.to_json(raw)),
        ).fetchone()
        if row is None:
            return None
        proposed, decision, value, decided_by, decided_at, pending_batch, batch_id = row
        return ValueReview(supplier, supplier_article_number, column, raw, proposed, Decision(decision), value,
                           decided_by, pending_batch, decided_at, batch_id)

    def mappings(self, supplier: str) -> list[SupplierMapping]:
        """Every stored version for the Supplier, oldest first, confirmed or not."""
        cursor = self.conn.execute(
            "SELECT version, fields, headers, state, confirmed_by, confirmed_at FROM supplier_mappings"
            " WHERE supplier = ? ORDER BY version",
            (supplier,),
        )
        return [
            SupplierMapping(
                supplier=supplier,
                fields=mapping.fields_from_json(fields),
                headers=tuple(json.loads(headers)),
                version=version,
                state=MappingState(state),
                confirmed_by=confirmed_by,
                confirmed_at=confirmed_at,
            )
            for version, fields, headers, state, confirmed_by, confirmed_at in cursor
        ]

    @contextmanager
    def atomic(self):
        """Field writes and their provenance commit or roll back together, whatever
        transaction mode the caller's connection uses. `with conn:` alone is not
        enough: under isolation_level=None or autocommit=True each statement
        commits on its own. A savepoint opens a transaction in every mode, and
        releasing the outermost one commits it. Savepoints nest, so a step of
        several writes (a Value Review's decisions, a confirmed mapping) wraps
        them in one, and a failure partway writes none of them (rule 5, #71)."""
        self.conn.execute("SAVEPOINT upsert")
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK TO upsert")
            self.conn.execute("RELEASE upsert")
            raise
        self.conn.execute("RELEASE upsert")

    def _current_states(self, supplier: str, key: str) -> dict[str, dict]:
        cursor = self.conn.execute(
            "SELECT field, value, source, kind, confidence, batch_id, raw FROM article_fields"
            " WHERE supplier = ? AND supplier_article_number = ?",
            (supplier, key),
        )
        return {field: _field_state(*rest) for field, *rest in cursor}

    def get(self, supplier: str, supplier_article_number: str) -> ArticleRecord | None:
        states = self._current_states(supplier, supplier_article_number)
        return _record(states) if states else None

    def records(self, supplier: str) -> list[ArticleRecord]:
        """Every current record of the Supplier, in supplier article number order."""
        cursor = self.conn.execute(
            "SELECT supplier_article_number, field, value, source, kind, confidence, batch_id, raw"
            " FROM article_fields WHERE supplier = ? ORDER BY supplier_article_number",
            (supplier,),
        )
        by_key: dict[str, dict[str, dict]] = {}
        for key, field, *rest in cursor:
            by_key.setdefault(key, {})[field] = _field_state(*rest)
        return [_record(states) for states in by_key.values()]

    def provenance(self) -> list[ProvenanceRecord]:
        return provenance.read_all(self.conn)

    def stage_events(self, batch_id: str | None = None, stage: str | None = None) -> list[StageEvent]:
        return provenance.read_stage_events(self.conn, batch_id, stage)

    def batch(self, batch_id: str) -> dict | None:
        """The batch's row: who started it, when, when it closed and how; None for no such batch."""
        row = self.conn.execute(
            "SELECT started_at, finished_at, started_by, status FROM batches WHERE batch_id = ?", (batch_id,)
        ).fetchone()
        return None if row is None else dict(zip(("started_at", "finished_at", "started_by", "status"), row))

    def field_write(self, supplier: str, supplier_article_number: str, field: str,
                    as_of: str) -> ProvenanceRecord | None:
        """The last write of the field by `as_of` or a batch opened before it,
        so the field as it stood after that batch (#67). Batches are taken in
        the order they were started, by `started_at` (UTC) and, within one second,
        by rowid: a rowid alone may be renumbered by VACUUM (PR #96 review). This
        holds while one store writes at a time (weeks 3-4 item 10)."""
        row = self.conn.execute(
            "SELECT p.batch_id, p.ts, p.stage, p.supplier, p.supplier_article_number, p.field, p.old, p.new"
            " FROM provenance p JOIN batches b ON b.batch_id = p.batch_id"
            " WHERE p.supplier = ? AND p.supplier_article_number = ? AND p.field = ?"
            " AND (b.started_at, b.rowid) <= (SELECT started_at, rowid FROM batches WHERE batch_id = ?)"
            " ORDER BY p.id DESC LIMIT 1",
            (supplier, supplier_article_number, field, as_of),
        ).fetchone()
        if row is None:
            return None
        return ProvenanceRecord(*row[:6], old=provenance.from_json(row[6]), new=provenance.from_json(row[7]))


def _field_state(value, source, kind, confidence, batch_id, raw) -> dict:
    state = {
        "value": value,
        "source": provenance.from_json(source),
        "kind": kind,
        "confidence": confidence,
        "batch_id": batch_id,
    }
    if raw is not None:  # stored as JSON, so the number a cell held stays a number
        state["raw"] = provenance.from_json(raw)
    return state


def _record(states: dict[str, dict]) -> ArticleRecord:
    values = {}
    for field, state in states.items():
        value = state["value"]
        if value is not None and field in DECIMAL_FIELDS:
            value = Decimal(value)
        values[field] = FieldValue(
            value=value,
            source=Source(**state["source"]),
            kind=FieldKind(state["kind"]),
            confidence=state["confidence"],
            raw=PriceCells(**raw) if isinstance(raw := state.get("raw"), dict) else raw,
        )
    return ArticleRecord(**values)
