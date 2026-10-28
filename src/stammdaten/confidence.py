"""Value-based Confidence of a Mapping Proposal (D12, D29): the share of the rows
read whose cell in the proposed column passes the checks process_rows applies to
the proposed field. Plain code on the deterministic side; the model's
self-report never enters it."""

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


def column_confidence(target: str, header: str, rows: list[RawRow]) -> float:
    if target not in CHECKS:
        raise ValueError(f"{target!r} has no check, so no Confidence")
    if not rows:
        raise ValueError("no rows read, so no Confidence")
    check = CHECKS[target]
    passed = sum(1 for row in rows if not _missing(cell := row.cells.get(header)) and check(cell))
    return passed / len(rows)
