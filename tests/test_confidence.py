"""Value-based Confidence of a Mapping Proposal (D12, D29): the share of the rows
read whose cell in the column passes the checks process_rows applies to the
proposed field. An empty, error or absent cell fails."""

import sqlite3

import pytest

from stammdaten.confidence import TARGETS, column_confidence
from stammdaten.eval.generator_b import SEED, generate
from stammdaten.reader import RawCell, RawRow, read_xlsx
from stammdaten.record import FIELDS, Source
from stammdaten.store import Store

FILE, SHEET, HEADER = "list.xlsx", "Sheet1", "Spalte"


def rows(*cells):
    """One raw row per cell, each (value, cell_type) in HEADER, or None for an absent cell."""
    return [RawRow(FILE, SHEET, n, {} if cell is None else {HEADER: RawCell(*cell, Source(FILE, SHEET, "A", n))})
            for n, cell in enumerate(cells, start=2)]


def test_the_targets_are_the_fields_and_the_price_quantity_column():
    assert TARGETS == (*FIELDS, "net_purchase_price.per")


def test_confidence_is_the_share_of_rows_read_whose_cell_passes():
    # one pass among a fail, an absent and an empty cell: the denominator is the rows read
    assert column_confidence("gtin", HEADER, rows(("2000000000015", "s"), ("2000000000016", "s"),
                                                   None, ("  ", "s"))) == 0.25


TEXT_FIELDS = ("manufacturer", "name", "currency", "unit")  # weight_unit also needs a weight: test_propose.py


@pytest.mark.parametrize("target, passing, failing", [
    # the check process_rows applies to each target, one pass and one fail
    ("supplier_article_number", ("100-1", "s"), (1001, "n")),  # D22: a number cell is no copy
    ("manufacturer_part_number", ("100-1", "s"), (1001, "n")),
    ("gtin", ("2000000000015", "s"), ("2000000000016", "s")),  # check digit
    ("net_purchase_price", (12.34, "n"), ("12,34", "s")),  # unreadable
    ("net_purchase_price.per", ("100", "s"), ("1.5", "s")),  # not a whole number
    ("net_purchase_price.per", (3, "n"), (0, "n")),  # 3 passes though a price per 3 can be inexact; 0 isn't positive
    ("weight", (0.0045, "n"), ("ca. 4 g", "s")),  # no number in the text
    *[(field, ("x", "s"), ("  ", "s")) for field in TEXT_FIELDS],  # D29: only how often it's filled
])
def test_each_target_counts_the_cells_its_check_passes(target, passing, failing):
    assert column_confidence(target, HEADER, rows(passing, failing)) == 0.5


def test_an_error_cell_fails_although_its_text_would_pass_the_identifier_check():
    # D22: an error cell is missing, never text (the reader keeps #N/A as its value)
    assert column_confidence("supplier_article_number", HEADER, rows(("#N/A", "e"))) == 0


def test_a_repeated_store_key_fails_as_process_rows_rejects_it():
    # D22, D29 amended after the PR #48 review: a text value repeated in the store key's column
    # rejects every row holding it; other identifiers have no such rule
    repeated = rows(("A", "s"), ("A", "s"), ("B", "s"))
    assert column_confidence("supplier_article_number", HEADER, repeated) == 1 / 3
    assert column_confidence("manufacturer_part_number", HEADER, repeated) == 1


@pytest.mark.parametrize("target", ["none", "colour", "net_purchase_price.PER", ""])
def test_a_target_with_no_check_has_no_confidence(target):
    with pytest.raises(ValueError, match="no Confidence"):
        column_confidence(target, HEADER, rows(("x", "s")))


def test_no_rows_read_give_no_confidence():
    with pytest.raises(ValueError, match="no rows"):
        column_confidence("name", HEADER, [])


def test_on_b_the_full_ean_column_ranks_above_the_pack_ean_for_gtin(tmp_path):
    # D29, seed 13: EAN filled on 388 of 400 rows, 26 of them bad; EAN Karton on 127, all good.
    # Counted over filled cells only, the order would be the other way round.
    path = tmp_path / "b.xlsx"
    path.write_bytes(generate(SEED)["workbook"])
    store = Store(sqlite3.connect(":memory:"))
    store.open_batch("test")
    b = read_xlsx(path, store)
    assert column_confidence("gtin", "EAN", b) == 362 / 400
    assert column_confidence("gtin", "EAN Karton", b) == 127 / 400
