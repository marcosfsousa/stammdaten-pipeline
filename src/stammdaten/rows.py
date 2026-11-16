"""Raw rows to Article Records through the Supplier's confirmed mapping (rules 1,
2, 3, 4, 8; D20, D22). A row with an invalid import-critical field is rejected
as a whole and logged per failing field; the run goes on. Accepted rows are
upserted under the open batch. A row whose GTIN a rule repaired is held for
Value Review until a human's stored decision settles it (D31)."""

from collections import Counter
from dataclasses import dataclass, replace

from stammdaten.mapping import Column, Constant, SameAs
from stammdaten.normalise import normalise_price, normalise_text, normalise_weight
from stammdaten.reader import RawCell, RawRow
from stammdaten.record import FIELDS, ArticleRecord, FieldKind, FieldValue, PriceCells, Source
from stammdaten.store import Store
from stammdaten.validate import check_gtin, check_identifier, repair_gtin
from stammdaten.value_review import Decision

IDENTIFIER_CHECKS = {
    "supplier_article_number": check_identifier,
    "manufacturer_part_number": check_identifier,
    "gtin": check_gtin,
}
# Import-critical when missing (D22); every other field stays empty and flagged.
REQUIRED = {"supplier_article_number": "identifier.missing", "name": "name.missing"}
# A unit is empty when its value is (A's ground truth: no weight, no weight unit).
UNIT_OF = {"weight_unit": "weight"}
REPAIRED = "gtin.repaired"  # not a failure: the row waits for Value Review (D31)


@dataclass(frozen=True)
class Rejection:
    file: str
    sheet: str
    row: int
    field: str
    rule: str
    column: str | None
    value: str | int | float | None


@dataclass(frozen=True)
class Held:
    """A row waiting for Value Review: `header` names the GTIN column, `column`
    its letter, as in a Rejection; `raw` is the cell, `proposed` its repair."""

    file: str
    sheet: str
    row: int
    supplier_article_number: str
    header: str
    column: str
    raw: int
    proposed: str


@dataclass(frozen=True)
class Result:
    accepted: list[ArticleRecord]
    rejections: list[Rejection]
    held: list[Held]


def process_rows(store: Store, supplier: str, rows: list[RawRow]) -> Result:
    mapping = store.confirmed_mapping(supplier)  # rule 2: raises unless confirmed
    key = mapping.fields["supplier_article_number"].header
    seen = Counter(r.cells[key].value for r in rows if key in r.cells and r.cells[key].cell_type == "s")

    accepted, rejections, held = [], [], []
    for row in rows:
        values, failures = _build(row, mapping)
        cell = row.cells.get(key)
        if cell is not None and cell.cell_type == "s" and seen[cell.value] > 1:
            failures.insert(0, ("supplier_article_number", "identifier.duplicate", cell))  # D22
        repaired = [f for f in failures if f[1] == REPAIRED]
        failures = [f for f in failures if f[1] != REPAIRED]
        if not failures and repaired:
            (_, _, gtin_cell), header = repaired[0], mapping.fields["gtin"].header
            decision = store.value_review(supplier, cell.value, header, gtin_cell.value)
            if decision is None:
                held.append(Held(row.file, row.sheet, row.row, cell.value, header, gtin_cell.source.column,
                                 gtin_cell.value, values["gtin"].value))
                continue
            if decision.decision is Decision.REJECTED:
                failures.append(("gtin", "gtin.review_rejected", gtin_cell))
            else:
                values["gtin"] = replace(values["gtin"], value=decision.value)
        if failures:
            rejections += [_rejection(row, field, rule, cell) for field, rule, cell in failures]
        else:
            accepted.append(ArticleRecord(**values))

    for rejection in rejections:
        store.log_stage("reject", {
            "file": rejection.file, "sheet": rejection.sheet, "row": rejection.row,
            "field": rejection.field, "rule": rejection.rule,
            "column": rejection.column, "value": rejection.value,
        })
    for item in held:
        store.log_stage("value_review_pending", {
            "file": item.file, "sheet": item.sheet, "row": item.row, "supplier": supplier,
            "supplier_article_number": item.supplier_article_number, "header": item.header,
            "column": item.column, "raw": item.raw, "proposed": item.proposed,
        })
    for record in accepted:
        store.upsert(supplier, record)
    store.log_stage("normalise", {
        "supplier": supplier,
        "rows": len(rows),
        "accepted": len(accepted),
        "rejected": len(rows) - len(accepted) - len(held),
        "held": len(held),
    })
    return Result(accepted, rejections, held)


def _build(row: RawRow, mapping) -> tuple[dict[str, FieldValue], list[tuple[str, str, RawCell | None]]]:
    row_source = Source(row.file, row.sheet, None, row.row)
    missing = FieldValue(None, row_source, FieldKind.VERBATIM, 0.0)  # rule 3: empty and flagged
    values, failures = {}, []
    for field in FIELDS:  # in record order: a same_as or unit field follows the field it names
        entry = mapping.fields[field]
        cell, rule = None, None
        if isinstance(entry, Column):
            cell = row.cells.get(entry.header)
            value, rule = _read(field, entry, cell, row, missing)
            if rule is not None and rule.startswith("price.per_"):
                cell = row.cells.get(entry.per)  # log the Preiseinheit that failed, not the price
        elif isinstance(entry, SameAs):
            source = values[entry.field]
            raw = None if isinstance(source.raw, PriceCells) else source.raw  # a price's cells stay with it (#66)
            value = missing if source.missing else replace(source, kind=FieldKind.RULE, raw=raw)  # D20
        elif isinstance(entry, Constant):
            value = FieldValue(entry.value, row_source, entry.kind, 1.0)
        else:
            value = missing
        if field in UNIT_OF and values[UNIT_OF[field]].missing:
            value = missing
        if rule is None and value.missing and field in REQUIRED:
            rule = REQUIRED[field]
        if rule is not None:
            failures.append((field, rule, cell))
        values[field] = value
    return values, failures


def _read(field, entry: Column, cell: RawCell | None, row: RawRow, missing: FieldValue):
    """The field's value from its cell, and the failing rule if it is rejected."""
    if cell is None:
        return missing, None
    # A cell that yields no value is missing, but still points at its cell (rule 8).
    missing = replace(missing, source=cell.source)
    if cell.cell_type == "e" or (cell.cell_type == "s" and not cell.value.strip()):
        return missing, None  # D22: an error cell or whitespace only is missing, never text
    found = lambda value, kind: FieldValue(value, cell.source, kind, 1.0)
    if field in IDENTIFIER_CHECKS:
        rule = IDENTIFIER_CHECKS[field](cell.value, cell.cell_type)
        repaired = repair_gtin(cell.value, cell.cell_type) if field == "gtin" else None
        if repaired is not None:  # D31: a number cell that lost its leading zeros
            return FieldValue(repaired, cell.source, FieldKind.RULE, 1.0, raw=cell.value), REPAIRED
        return (missing, rule) if rule else (found(cell.value, FieldKind.VERBATIM), None)
    if field == "net_purchase_price":
        per_cell = None if entry.per is None else row.cells.get(entry.per)
        if entry.per is None:
            per = (1, "n")  # the confirmed mapping says the price is per one unit
        else:
            per = (None, None) if per_cell is None else (per_cell.value, per_cell.cell_type)
        value, rule = normalise_price((cell.value, cell.cell_type), per)
        if value is None:
            return missing, rule
        # The cells behind the quotient, as read (#66); a Preiseinheit is present, or the row is rejected.
        cells = PriceCells(cell.value, None if per_cell is None else per_cell.value,
                           None if per_cell is None else per_cell.source.column)
        return FieldValue(value, cell.source, FieldKind.RULE, 1.0, raw=cells), None
    if field == "weight":
        value = normalise_weight(cell.value, cell.cell_type)
        return (missing, None) if value is None else (found(value, FieldKind.RULE), None)
    value = normalise_text(cell.value, cell.cell_type)
    kind = FieldKind.VERBATIM if cell.cell_type == "s" else FieldKind.RULE  # a number written as text
    return (missing, None) if value is None else (found(value, kind), None)


def _rejection(row: RawRow, field: str, rule: str, cell: RawCell | None) -> Rejection:
    return Rejection(
        row.file, row.sheet, row.row, field, rule,
        None if cell is None else cell.source.column,
        None if cell is None else cell.value,
    )
