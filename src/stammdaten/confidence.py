"""Value-based Confidence of a Mapping Proposal (D12, D29): the share of the rows
read whose cell in the proposed column passes the checks process_rows applies to
the proposed field. Plain code on the deterministic side; the model's
self-report never enters it."""

from collections import Counter

from stammdaten.mapping import STORE_KEY
from stammdaten.normalise import normalise_price, normalise_text, normalise_weight
from stammdaten.reader import RawCell, RawRow
from stammdaten.record import FIELDS
from stammdaten.validate import check_gtin, check_identifier

PER = "net_purchase_price.per"  # the price's quantity column, an assignment of its own (D25)
TARGETS = (*FIELDS, PER)


def _price(cell: RawCell) -> bool:
    return normalise_price((cell.value, cell.cell_type), (1, "n"))[0] is not None  # per one unit


def _per(cell: RawCell) -> bool:
    # the quantity check normalise_price applies; a price of 0 divides exactly by any quantity
    return normalise_price((0, "n"), (cell.value, cell.cell_type))[1] is None


CHECKS = {field: lambda c: normalise_text(c.value, c.cell_type) is not None for field in FIELDS} | {
    "supplier_article_number": lambda c: check_identifier(c.value, c.cell_type) is None,
    "manufacturer_part_number": lambda c: check_identifier(c.value, c.cell_type) is None,
    "gtin": lambda c: check_gtin(c.value, c.cell_type) is None,
    "net_purchase_price": _price,
    "weight": lambda c: normalise_weight(c.value, c.cell_type) is not None,
    PER: _per,
}


def _missing(cell: RawCell | None) -> bool:
    # D22: an error cell or whitespace only is missing, never text
    return cell is None or cell.cell_type == "e" or (cell.cell_type == "s" and not cell.value.strip())


def column_confidence(target: str, header: str, rows: list[RawRow], weight_headers: list[str] = ()) -> float:
    """`weight_headers` are the columns proposed for the weight: process_rows
    empties the weight unit wherever the weight is missing (D29 amended)."""
    if target not in CHECKS:
        raise ValueError(f"{target!r} has no check, so no Confidence")
    if not rows:
        raise ValueError("no rows read, so no Confidence")
    check = CHECKS[target]
    # D22: process_rows rejects a store key whose text repeats in the column
    seen = Counter(c.value for row in rows if (c := row.cells.get(header)) is not None and c.cell_type == "s")

    def passes(row: RawRow) -> bool:
        cell = row.cells.get(header)
        if _missing(cell) or not check(cell):
            return False
        if target == STORE_KEY and cell.cell_type == "s" and seen[cell.value] > 1:
            return False
        if target == "weight_unit":
            return any(not _missing(w := row.cells.get(h)) and CHECKS["weight"](w) for h in weight_headers)
        return True

    return sum(1 for row in rows if passes(row)) / len(rows)
