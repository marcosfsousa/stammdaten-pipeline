"""Supplier Mappings (rule 7): how one Supplier's columns map to Article Record
fields. A mapping is stored as a numbered proposal and becomes usable only
through a Mapping Confirmation by a named human; a change is a new version that
needs its own confirmation (rule 2: no unconfirmed proposal reaches normalisation)."""

import json
import tomllib
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path

from stammdaten.record import DECIMAL_FIELDS, FIELDS, IDENTIFIER_FIELDS, FieldKind

SCHEMA = """
CREATE TABLE IF NOT EXISTS supplier_mappings (
    supplier TEXT NOT NULL,
    version INTEGER NOT NULL,
    fields TEXT NOT NULL,
    headers TEXT NOT NULL,
    state TEXT NOT NULL,
    created_at TEXT NOT NULL,
    confirmed_by TEXT,
    confirmed_at TEXT,
    PRIMARY KEY (supplier, version)
)
"""


class MappingState(Enum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"


class UnconfirmedMapping(LookupError):
    """The Supplier has no confirmed mapping in its latest version."""


@dataclass(frozen=True)
class Column:
    """Read from a source column. `per` names a second column the value is
    expressed per, e.g. a price per Preiseinheit."""

    header: str
    per: str | None = None


@dataclass(frozen=True)
class Constant:
    """A value no column carries, e.g. the Manufacturer of a manufacturer's own list."""

    value: str
    kind: FieldKind


@dataclass(frozen=True)
class SameAs:
    """A copy of another field read from a column (D20: manufacturer part number)."""

    field: str


@dataclass(frozen=True)
class Missing:
    """The source has no such field: it stays empty and flagged (rule 3)."""


Entry = Column | Constant | SameAs | Missing
CONSTANT_KINDS = (FieldKind.LOOKUP, FieldKind.RULE)
STORE_KEY = "supplier_article_number"
PER_FIELDS = ("net_purchase_price",)


def _named(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class SupplierMapping:
    supplier: str
    fields: dict[str, Entry]
    headers: tuple[str, ...]
    version: int | None = None
    state: MappingState = MappingState.PROPOSED
    confirmed_by: str | None = None
    confirmed_at: str | None = None

    def __post_init__(self):
        if not _named(self.supplier):
            raise ValueError("a mapping needs a supplier")
        headers = tuple(self.headers)
        object.__setattr__(self, "headers", headers)
        if not headers or not all(_named(h) for h in headers):
            raise ValueError("a mapping needs its source headers, each named")
        if len(set(headers)) != len(headers):
            raise ValueError("a mapping's source headers must be unique")
        missing = [f for f in FIELDS if f not in self.fields]
        unknown = [f for f in self.fields if f not in FIELDS]
        if missing or unknown:
            raise ValueError(f"a mapping covers every field once; missing {missing}, unknown {unknown}")
        for field in FIELDS:
            self._check_entry(field, self.fields[field])
        self._check_state()

    def _check_entry(self, field, entry):
        if field in IDENTIFIER_FIELDS and isinstance(entry, Constant):
            raise ValueError(f"{field}: an identifier is copied from the source, never a constant (rule 1)")
        if field == STORE_KEY and not isinstance(entry, Column):
            raise ValueError(f"{field}: the store key is read from a column of its own")
        if isinstance(entry, Column):
            if entry.header is None:
                raise ValueError(f"{field}: a column entry needs a header")
            if entry.per is not None and (field not in PER_FIELDS or entry.per == entry.header):
                raise ValueError(f"{field}: `per` names a price's quantity column, other than the price's own")
            for header in (entry.header, entry.per):
                if header is not None and header not in self.headers:
                    raise ValueError(f"{field}: column {header!r} is not in the source headers")
        elif isinstance(entry, Constant):
            if field in DECIMAL_FIELDS:
                raise ValueError(f"{field}: a number is read from a column, never a constant")
            if not _named(entry.value):
                raise ValueError(f"{field}: a constant needs a value")
            if entry.kind not in CONSTANT_KINDS:
                raise ValueError(f"{field}: a constant is coded from a lookup or derived by a rule, "
                                 f"not {entry.kind.value}")
        elif isinstance(entry, SameAs):
            if not isinstance(self.fields.get(entry.field), Column):
                raise ValueError(f"{field}: same_as {entry.field!r} must name a field read from a column")
            # Normalisation builds fields in record order, so the copied one comes first.
            # Identifiers lead the record, so an identifier can only copy an identifier
            # and never skips the identifier check (rule 1).
            if FIELDS.index(entry.field) > FIELDS.index(field):
                raise ValueError(f"{field}: same_as {entry.field!r} must name a field before it")
        elif not isinstance(entry, Missing):
            raise TypeError(f"{field}: unknown mapping entry {entry!r}")

    def _check_state(self):
        if not isinstance(self.state, MappingState):
            raise TypeError("state must be a MappingState")
        if self.state is MappingState.CONFIRMED:
            if not _named(self.confirmed_by):
                raise ValueError("a confirmed mapping needs confirmed_by, the confirming human")
            if not _named(self.confirmed_at):
                raise ValueError("a confirmed mapping needs confirmed_at")
        elif self.confirmed_by is not None or self.confirmed_at is not None:
            raise ValueError("a proposed mapping has no confirmed_by or confirmed_at")


NONE = "none"  # a column proposed for no field


@dataclass(frozen=True)
class MappingProposal:
    """One source column and what the model assigns it to (D29): a field,
    `net_purchase_price.per` or `none`. Made on the LLM side, read on both."""

    column: str
    target: str
    self_report: str  # logged, never used (D12)
    confidence: float | None  # None for `none`: no field rule to check it against


# --- storage form


def fields_to_json(fields: dict[str, Entry]) -> str:
    return json.dumps({field: _entry_to_dict(fields[field]) for field in FIELDS},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fields_from_json(text: str) -> dict[str, Entry]:
    return {field: _entry_from_dict(field, data) for field, data in json.loads(text).items()}


def _entry_to_dict(entry: Entry) -> dict:
    if isinstance(entry, Column):
        return {"column": entry.header} | ({"per": entry.per} if entry.per is not None else {})
    if isinstance(entry, Constant):
        return {"constant": entry.value, "kind": entry.kind.value}
    if isinstance(entry, SameAs):
        return {"same_as": entry.field}
    return {"missing": True}


SHAPES = {
    frozenset({"column"}), frozenset({"column", "per"}),
    frozenset({"constant", "kind"}), frozenset({"same_as"}), frozenset({"missing"}),
}


def _entry_from_dict(field: str, data) -> Entry:
    if not isinstance(data, dict) or frozenset(data) not in SHAPES:
        raise ValueError(f"{field}: {data!r} is not a mapping entry")
    if "column" in data:
        return Column(data["column"], data.get("per"))
    if "constant" in data:
        try:
            kind = FieldKind(data["kind"])
        except ValueError:
            raise ValueError(f"{field}: unknown kind {data['kind']!r}") from None
        return Constant(data["constant"], kind)
    if "same_as" in data:
        return SameAs(data["same_as"])
    if data["missing"] is not True:
        raise ValueError(f"{field}: missing must be true")
    return Missing()


# --- mapping files: a hand-coded mapping and the human who confirmed it


def load_mapping_file(path: Path) -> tuple[SupplierMapping, str, str]:
    """A mapping file holds a proposal plus `confirmed_by` and `confirmed_on`,
    filled in by the human who reviewed it, never by the code that wrote it."""
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    fields = data.get("fields")
    if not isinstance(fields, dict):
        raise ValueError(f"{Path(path).name}: no [fields] table")
    mapping = SupplierMapping(
        supplier=data.get("supplier"),
        fields={field: _entry_from_dict(field, entry) for field, entry in fields.items()},
        headers=tuple(data.get("headers", ())),
    )
    return mapping, data.get("confirmed_by", ""), data.get("confirmed_on", "")


def store_confirmed_file(store, path: Path) -> SupplierMapping:
    """Store a mapping file as confirmed by the human named in it. The same
    mapping again reuses its confirmation (rule 7); a changed one is a new version."""
    mapping, by, on = load_mapping_file(path)
    if not _named(by):
        raise ValueError(f"{Path(path).name}: confirmed_by is empty, so the mapping is not confirmed")
    if isinstance(on, date) and not isinstance(on, datetime):
        on = on.isoformat()  # an unquoted TOML date
    try:
        if date.fromisoformat(on).isoformat() != on:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{Path(path).name}: confirmed_on must be a date as YYYY-MM-DD, got {on!r}") from None

    versions = store.mappings(mapping.supplier)
    latest = versions[-1] if versions else None
    if latest is not None and (latest.fields, latest.headers) == (mapping.fields, mapping.headers):
        if latest.state is MappingState.CONFIRMED:
            return latest
        return store.confirm_mapping(mapping.supplier, latest.version, by=by, at=on)
    version = store.save_mapping(mapping)
    return store.confirm_mapping(mapping.supplier, version, by=by, at=on)
