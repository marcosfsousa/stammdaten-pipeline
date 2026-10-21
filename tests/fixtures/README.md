# Test fixtures

## `wago_v0926_fixture.xlsx`

A hand-built workbook in the layout of WAGO's V0926 price list, for the reader tests (#6, D16). It tests the code against our model of WAGO; the eval on the full file tests that model against reality.

Built by `build_wago_fixture.py`, which writes the SpreadsheetML directly. After changing the generator, run `python tests/fixtures/build_wago_fixture.py` and commit both files; a test fails if their contents disagree. Never rebuild or edit the fixture to match reader output.

**Real:** the sheet names, headers (including the misspelt "Bezeichung"), column order and cell types of V0926, and the identifiers: `Artikelnummer` and `GTIN /EAN Nummer` for each row are read from A's ground truth (`src/stammdaten/eval/ground_truth/wago_v0926.csv`), one row per ground-truth row, in the same order.

**Synthetic, but reproducing WAGO's quirks:**

- GTIN, `Preiseinheit` and every code column stored as text; `Preiseinheit` is `"100"` or `"1"`.
- `#N/A` error cells in the English and French names; one row without a German name.
- Weights (`Artikelgewicht in kg`) as Excel stores them: mostly 17 significant digits, in E-notation (`6.0000000000000001E-3`) or plain (`0.10000000000000001`), each reading back as a clean float. Plus clean values, one of 1 kg or more, integer weights stored as text (`"1"`, `"150"`, `"375"`) and empty cells (no cell at all).
- The D20 rounding trap: `4.4999999999999997E-3` reads as 0.0045 and must round to `0.005`.
- `Währung` is `EUR` and `Mengeneinheit` is `Stck`, the only values V0926 has.

Names, prices, packaging units and the other columns are invented. Apart from the identifiers and the `Währung`, `Mengeneinheit` and `Preiseinheit` values above, no cell equals V0926's cell for the same article; a test checks every column when V0926 is in `input/`, and also checks the layout against it.
