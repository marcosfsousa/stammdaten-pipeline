"""Provenance records (rule 6): built by code from the write itself, never by a model."""

import json
import sqlite3
from dataclasses import dataclass

SCHEMA = """
CREATE TABLE IF NOT EXISTS provenance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    ts TEXT NOT NULL,
    stage TEXT NOT NULL,
    supplier TEXT NOT NULL,
    supplier_article_number TEXT NOT NULL,
    field TEXT NOT NULL,
    old TEXT,
    new TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class ProvenanceRecord:
    """One field write. `old` is None on insert; otherwise it holds the previous
    field state including its batch ID, which a rollback restores."""

    batch_id: str
    ts: str
    stage: str
    supplier: str
    supplier_article_number: str
    field: str
    old: dict | None
    new: dict


def to_json(payload):
    return None if payload is None else json.dumps(payload, sort_keys=True, separators=(",", ":"))


def from_json(text):
    return None if text is None else json.loads(text)


def write(conn: sqlite3.Connection, record: ProvenanceRecord) -> None:
    if not isinstance(record, ProvenanceRecord):
        raise TypeError(f"expected ProvenanceRecord, not {type(record).__name__}")
    conn.execute(
        "INSERT INTO provenance (batch_id, ts, stage, supplier, supplier_article_number, field, old, new)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (record.batch_id, record.ts, record.stage, record.supplier,
         record.supplier_article_number, record.field, to_json(record.old), to_json(record.new)),
    )


def read_all(conn: sqlite3.Connection) -> list[ProvenanceRecord]:
    cursor = conn.execute(
        "SELECT batch_id, ts, stage, supplier, supplier_article_number, field, old, new"
        " FROM provenance ORDER BY id"
    )
    return [
        ProvenanceRecord(*row[:6], old=from_json(row[6]), new=from_json(row[7]))
        for row in cursor
    ]
