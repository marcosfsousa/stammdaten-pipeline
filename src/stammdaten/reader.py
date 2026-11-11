"""XLSX reader (D21): the first worksheet becomes raw rows of verbatim cells,
each with its source location. The read is logged as a stage event (rule 6)."""

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

from stammdaten.record import Source
from stammdaten.store import Store

# openpyxl data types passed on: text, number, error. Anything else (a date,
# a boolean) would already be a converted value, so it is refused, not passed on.
CELL_TYPES = {"s", "n", "e"}


@dataclass(frozen=True)
class RawCell:
    value: str | int | float
    cell_type: str
    source: Source


@dataclass(frozen=True)
class RawRow:
    file: str
    sheet: str
    row: int
    cells: dict[str, RawCell]


def read_xlsx(path: Path, store: Store) -> list[RawRow]:
    path = Path(path)
    # One read: the logged hash is of exactly the bytes parsed, so a file that
    # changes on disk mid-read can't pass a pin it doesn't match (#33 review).
    data = path.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        # Read-only mode stops at the stored <dimension>, which some exporters
        # write too small; without this, rows past it vanish without an error.
        ws.reset_dimensions()
        rows = ws.iter_rows()
        headers, renamed = _headers(next(rows, ()), f"{path.name} {ws.title}")
        raw = []
        for row_number, row in enumerate(rows, start=2):
            cells = {}
            for index, cell in enumerate(row):
                if cell.value is None or cell.value == "":
                    continue  # empty text is missing like an empty cell (rule 3)
                column = get_column_letter(index + 1)
                if index >= len(headers) or headers[index] is None:
                    raise ValueError(f"{path.name} {ws.title}!{column}{row_number}: value under no header")
                if cell.data_type not in CELL_TYPES:
                    raise TypeError(f"{path.name} {ws.title}!{column}{row_number}: "
                                    f"unsupported cell type {cell.data_type!r}")
                cells[headers[index]] = RawCell(
                    cell.value, cell.data_type, Source(path.name, ws.title, column, row_number),
                )
            if cells:
                raw.append(RawRow(path.name, ws.title, row_number, cells))
        sheet = ws.title
    finally:
        wb.close()

    store.log_stage("read", {
        "file": path.name,
        "sha256": sha256,
        "sheet": sheet,
        "headers": [h for h in headers if h is not None],
        "renamed": renamed,
        "rows": len(raw),
    })
    return raw


def _headers(row, where: str) -> tuple[list[str | None], list[dict]]:
    """Row 1's headers. A header that appears more than once gets its column
    letter on every occurrence (D34): `Palette Menge [Z]`, `Palette Menge [BE]`.
    Returns the headers by column (None for no header) and the renames."""
    headers = [None if c.value is None or c.value == "" else str(c.value) for c in row]
    named = [h for h in headers if h is not None]
    if not named:
        raise ValueError(f"{where}: no header row")
    repeated = {h for h in named if named.count(h) > 1}
    for blank in sorted(h for h in repeated if not h.strip()):
        # Renamed, a blank header would look named ("  [B]") to the mapping's
        # check, so a column with no visible name could be mapped (PR #76 review).
        columns = ", ".join(get_column_letter(i + 1) for i, h in enumerate(headers) if h == blank)
        raise ValueError(f"{where}: repeated blank header {blank!r} at columns {columns}")
    renamed = []
    for index, header in enumerate(headers):
        if header in repeated:
            column = get_column_letter(index + 1)
            headers[index] = f"{header} [{column}]"
            renamed.append({"header": headers[index], "original": header, "column": column})
    as_read = [h for h in headers if h is not None]
    if len(as_read) != len(set(as_read)):
        clashes = sorted({h for h in as_read if as_read.count(h) > 1})
        raise ValueError(f"{where}: a renamed header equals another header: {clashes}")
    return headers, renamed
