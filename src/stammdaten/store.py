"""SQLite article store. Every field write is tagged with the open batch (rule 5)
and leaves a provenance record in the same transaction (rule 6)."""

import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal

from stammdaten import provenance
from stammdaten.provenance import ProvenanceRecord, StageEvent
from stammdaten.record import DECIMAL_FIELDS, FIELDS, ArticleRecord, FieldKind, FieldValue, Source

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
    PRIMARY KEY (supplier, supplier_article_number, field)
);
"""


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_batch_id():
    return f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def _state(field_value: FieldValue) -> dict:
    value = field_value.value
    source = field_value.source
    return {
        "value": None if value is None else str(value),
        "source": {"file": source.file, "sheet": source.sheet, "column": source.column, "row": source.row},
        "kind": field_value.kind.value,
        "confidence": float(field_value.confidence),
    }


class Store:
    def __init__(self, conn: sqlite3.Connection, clock=_utc_now, new_batch_id=_new_batch_id):
        self.conn = conn
        self._clock = clock
        self._new_batch_id = new_batch_id
        self._batch_id = None
        conn.executescript(SCHEMA + provenance.SCHEMA + ";" + provenance.STAGE_SCHEMA)

    @classmethod
    def open(cls, path, **kwargs):
        return cls(sqlite3.connect(path), **kwargs)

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
        with self._atomic():
            for field in FIELDS:
                new = _state(getattr(record, field))
                old = current.get(field)
                if old is not None and {k: v for k, v in old.items() if k != "batch_id"} == new:
                    continue
                self.conn.execute(
                    "INSERT INTO article_fields"
                    " (supplier, supplier_article_number, field, value, source, kind, confidence, batch_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT (supplier, supplier_article_number, field) DO UPDATE SET"
                    " value = excluded.value, source = excluded.source, kind = excluded.kind,"
                    " confidence = excluded.confidence, batch_id = excluded.batch_id",
                    (supplier, key, field, new["value"], provenance.to_json(new["source"]),
                     new["kind"], new["confidence"], self._batch_id),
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

    def log_stage(self, stage: str, payload: dict) -> None:
        if self._batch_id is None:
            raise RuntimeError("stage event outside an open batch")
        if not isinstance(stage, str) or not stage.strip():
            raise ValueError("a stage event needs a stage name")
        with self._atomic():
            provenance.write_stage_event(self.conn, StageEvent(
                batch_id=self._batch_id, ts=self._clock(), stage=stage, payload=payload,
            ))

    @contextmanager
    def _atomic(self):
        """Field writes and their provenance commit or roll back together, whatever
        transaction mode the caller's connection uses. `with conn:` alone is not
        enough: under isolation_level=None or autocommit=True each statement
        commits on its own. A savepoint opens a transaction in every mode, and
        releasing the outermost one commits it."""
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
            "SELECT field, value, source, kind, confidence, batch_id FROM article_fields"
            " WHERE supplier = ? AND supplier_article_number = ?",
            (supplier, key),
        )
        return {
            field: {
                "value": value,
                "source": provenance.from_json(source),
                "kind": kind,
                "confidence": confidence,
                "batch_id": batch_id,
            }
            for field, value, source, kind, confidence, batch_id in cursor
        }

    def get(self, supplier: str, supplier_article_number: str) -> ArticleRecord | None:
        states = self._current_states(supplier, supplier_article_number)
        if not states:
            return None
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
            )
        return ArticleRecord(**values)

    def provenance(self) -> list[ProvenanceRecord]:
        return provenance.read_all(self.conn)

    def stage_events(self) -> list[StageEvent]:
        return provenance.read_stage_events(self.conn)
