"""The Ameise Exporter (D23, docs/ameise-format.md): stored Article Records to a
CSV for JTL-Ameise's article import, and export validation of such a file.
The Exporter translates; it never changes a record."""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from stammdaten.record import ArticleRecord
from stammdaten.store import Store
from stammdaten.validate import check_gtin

# Wawi field names, so Ameise pre-maps the columns. No `Artikelnummer` (D23).
COLUMNS = {
    "Artikelnummer (Lieferant)": "supplier_article_number",
    "HAN": "manufacturer_part_number",
    "GTIN": "gtin",
    "Hersteller": "manufacturer",
    "Artikelname": "name",
    "Netto-EK": "net_purchase_price",
    "Verkaufseinheit": "unit",
    "Artikelgewicht": "weight",
}
HEADER = tuple(COLUMNS)
# The record keeps the Supplier's unit (D20); Wawi gets its own name for it.
# Exact spellings only (D34).
UNITS = {"Stck": "Stk", "ST": "Stk"}
# Weights are written in kg (D34): the power of ten each unit is shifted by,
# so the conversion is exact and never rounded. Matched case-insensitively,
# ASCII only; any other spelling is a Rejection at export (`weight.unit`).
# Artikelgewicht in kg is UNCONFIRMED (docs/ameise-format.md).
WEIGHT_UNITS = {"kg": 0, "g": -3}
EMPTY_BECOMES = {
    "weight": "weight.empty_becomes_zero",  # D19: Ameise turns an empty weight into 0
    "net_purchase_price": "price.empty_may_become_zero",  # UNCONFIRMED for Netto-EK
}
# Wawi cuts a longer Artikelname to its first 255 characters and imports the
# row; the Exporter writes the name in full and warns (D23, 11.11.2026).
# Counted in code points; how Ameise counts is UNCONFIRMED.
NAME_MAX = 255


def export_ameise(store: Store, supplier: str, path: Path, currency: str = "EUR",
                  keys: set[str] | None = None) -> None:
    """Export the Supplier's current records, or only those whose supplier
    article number is in `keys`: a run exports what it accepted (D24)."""
    if store.batch_id is None:
        raise RuntimeError("an export runs inside an open batch")
    records = store.records(supplier)
    if keys is not None:
        unknown = set(keys) - {r.supplier_article_number.value for r in records}
        if unknown:
            raise KeyError(f"not in the store for {supplier}: {sorted(unknown)}")
        records = [r for r in records if r.supplier_article_number.value in keys]
    rejects, warnings, rows = [], [], []
    units = Counter()
    for record in records:
        failures = _failures(record, currency)
        if failures:
            rejects += [_reject(record, field, rule) for field, rule in failures]
            continue
        rows.append([_cell(record, field) for field in COLUMNS.values()])
        unit = record.unit.value
        if unit is not None and unit not in UNITS and unit not in UNITS.values():
            units[unit] += 1
        warnings += [
            {"supplier_article_number": record.supplier_article_number.value, "field": field, "rule": rule}
            for field, rule in EMPTY_BECOMES.items() if getattr(record, field).missing
        ]
        if len(record.name.value) > NAME_MAX:
            warnings.append({"supplier_article_number": record.supplier_article_number.value,
                             "field": "name", "rule": "name.cut_at_255", "length": len(record.name.value)})

    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", quotechar='"', doublequote=True,
                        quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    data = text.getvalue().encode("utf-8")  # no BOM (D23)
    Path(path).write_bytes(data)

    for payload in rejects:
        store.log_stage("export_reject", payload)  # `reject` is normalisation's
    for payload in warnings:
        store.log_stage("export_warning", payload)
    store.log_stage("export", {
        "supplier": supplier,
        "file": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "currency": currency,
        "rows_written": len(rows),
        "rows_rejected": len({p["supplier_article_number"] for p in rejects}),
        "weight_empty": sum(w["field"] == "weight" for w in warnings),
        "price_empty": sum(w["field"] == "net_purchase_price" for w in warnings),
        "name_cut": sum(w["field"] == "name" for w in warnings),
        "units_as_they_stand": dict(units),
    })


def _failures(record: ArticleRecord, currency: str) -> list[tuple[str, str]]:
    """Rejections at export (D23), in record field order. The store holds
    records whatever produced them, so nothing is written that export
    validation would refuse."""
    failures = []
    gtin = record.gtin.value
    rule = None if gtin is None else check_gtin(gtin, "s")
    if rule is not None:
        failures.append(("gtin", rule))
    if record.name.missing or not record.name.value.strip():
        failures.append(("name", "name.missing"))
    price = record.net_purchase_price.value
    if price is not None and price < 0:
        failures.append(("net_purchase_price", "price.negative"))
    if price is not None and record.currency.value != currency:
        failures.append(("currency", "currency.mismatch"))  # Ameise has no currency field
    weight = record.weight.value
    if weight is not None and weight < 0:
        failures.append(("weight", "weight.negative"))
    if weight is not None and _kg_shift(record.weight_unit.value) is None:
        failures.append(("weight_unit", "weight.unit"))
    return failures


def _reject(record: ArticleRecord, field: str, rule: str) -> dict:
    value = getattr(record, field)
    return {
        "supplier_article_number": record.supplier_article_number.value,
        "file": value.source.file, "sheet": value.source.sheet, "row": value.source.row,
        "field": field, "rule": rule, "column": value.source.column,
        "value": None if value.missing else str(value.value),
    }


def _kg_shift(unit: str | None) -> int | None:
    if unit is None or not unit.isascii():  # KELVIN SIGN + g lowercases to "kg"
        return None
    return WEIGHT_UNITS.get(unit.lower())


def _cell(record: ArticleRecord, field: str) -> str:
    value = getattr(record, field).value
    if value is None:
        return ""
    if field == "weight":
        # Shift the exponent: Decimal arithmetic would round past 28 digits.
        sign, digits, exponent = value.as_tuple()
        value = Decimal((sign, digits, exponent + _kg_shift(record.weight_unit.value)))
    if isinstance(value, Decimal):
        # Fixed point, never an exponent or a rounding; -0 is written as 0 (D23).
        return format(value.copy_abs() if value.is_zero() else value, "f").replace(".", ",")
    if field == "unit":
        return UNITS.get(value, value)
    return value


# --- Export validation: reads the file back with its own parsing and checks,
# none shared with the formatting above (global rule 1).

NUMBER = re.compile(r"[0-9]+(,[0-9]+)?")
ASCII_DIGITS = re.compile(r"[0-9]+")
NUMBER_COLUMNS = ("Netto-EK", "Artikelgewicht")


@dataclass(frozen=True)
class Problem:
    line: int
    column: str | None
    rule: str


def check_ameise_file(path: Path) -> list[Problem]:
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return [Problem(1, None, "encoding.bom")]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [Problem(1, None, "encoding.not_utf8")]

    records, problems = _split(text)
    if problems:
        return problems
    if not records or tuple(records[0][1]) != HEADER:
        return [Problem(1, None, "header")]

    seen = set()
    for line, fields in records[1:]:
        if len(fields) != len(HEADER):
            problems.append(Problem(line, None, "row.field_count"))
            continue
        row = dict(zip(HEADER, fields))
        key = row["Artikelnummer (Lieferant)"]
        if not key.strip():
            problems.append(Problem(line, "Artikelnummer (Lieferant)", "supplier_article_number.empty"))
        elif key in seen:
            problems.append(Problem(line, "Artikelnummer (Lieferant)", "supplier_article_number.duplicate"))
        seen.add(key)
        if not row["Artikelname"].strip():
            problems.append(Problem(line, "Artikelname", "name.empty"))
        for column in NUMBER_COLUMNS:
            if row[column] and not NUMBER.fullmatch(row[column]):
                problems.append(Problem(line, column, "number.format"))
        rule = _gtin_rule(row["GTIN"])
        if rule:
            problems.append(Problem(line, "GTIN", rule))
    return problems


def _split(text: str) -> tuple[list[tuple[int, list[str]]], list[Problem]]:
    """Records as (line, fields). A quoted field may hold `;`, `""` and line
    breaks; outside quotes every record ends in CRLF, the last one included."""
    records, fields, field = [], [], []
    line, start, i, quoted, was_quoted = 1, 1, 0, False, False
    while i < len(text):
        ch = text[i]
        if quoted:
            if ch == '"' and text[i + 1:i + 2] == '"':
                field.append('"')
                i += 1
            elif ch == '"':
                quoted = False
            else:
                field.append(ch)
                line += ch == "\n"
        elif ch == '"' and not field and not was_quoted:
            quoted = was_quoted = True
        elif ch == ";":
            fields.append("".join(field))
            field, was_quoted = [], False
        elif ch == "\r" and text[i + 1:i + 2] == "\n":
            fields.append("".join(field))
            records.append((start, fields))
            fields, field, was_quoted = [], [], False
            line += 1
            start = line
            i += 1
        elif ch in "\r\n":
            return records, [Problem(line, None, "line_ending")]
        elif ch == '"' or was_quoted:
            return records, [Problem(line, None, "quoting")]
        else:
            field.append(ch)
        i += 1
    if quoted:
        return records, [Problem(start, None, "quoting")]
    if fields or field or was_quoted:
        return records, [Problem(start, None, "line_ending")]  # the last record has no CRLF
    return records, []


def _gtin_rule(value: str) -> str | None:
    if not value:
        return None
    if not ASCII_DIGITS.fullmatch(value):
        return "gtin.not_digits"
    if len(value) not in (8, 12, 13, 14):
        return "gtin.length"
    # Weights 3 and 1 from the left of a GTIN-14 with leading zeros.
    padded = value.rjust(14, "0")
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(padded[:13]))
    if (total + int(padded[13])) % 10:
        return "gtin.check_digit"
    return None
