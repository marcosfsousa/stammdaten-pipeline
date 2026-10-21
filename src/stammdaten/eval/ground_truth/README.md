# Ground truth for Supplier A (WAGO)

`wago_v0926.csv` holds about 30 WAGO articles, typed by hand from V0926 as opened in Excel (#5, D16, D18). It is the anchor for the WAGO reader and for the 100 % identifier test, so no value in it may come from code that reads V0926, and no row or value from the agent.

`wago_v0926.source.toml` records which file the values were checked against: its file name and SHA-256, the same pin as `scripts/fetch_v0926.py`. If WAGO's file changes, the fetch script stops, and every row here is re-checked against the new file.

Only these individual values are committed. No price, no name, no other column, no note copied from the sheet (D9, D16).

## Columns

One row per article. The rules are D20 in `docs/decisions.md`.

| Column | What to write | Source column in V0926 |
|---|---|---|
| `supplier_article_number` | Copied verbatim, dash included. | `Artikelnummer` |
| `manufacturer_part_number` | The same value as `supplier_article_number`. | `Artikelnummer` |
| `gtin` | Copied verbatim, all 13 digits. | `GTIN /EAN Nummer` |
| `manufacturer` | Always `WAGO GmbH`. | none |
| `unit` | Copied verbatim. | `Mengeneinheit` |
| `weight` | The value the formula bar shows, rounded half up to 3 decimal places, written with exactly 3 and a decimal point: `0.004`, `1.250`. A weight stored as text is treated the same (`1` → `1.000`). Empty if the cell is empty. | `Artikelgewicht in kg` |
| `weight_unit` | Always `kg`; empty if `weight` is empty. | the column header |

## How to fill it

- **Don't edit the CSV in Excel.** Excel turns a GTIN into `4.04545E+12` and rewrites the file in its own format. Use a text editor such as VS Code: UTF-8, comma-separated, one header row.
- **Read the weight from the formula bar, not the cell.** The cell display may already be rounded; the formula bar shows up to 15 significant digits. Round that value (D20). Float noise such as `4.0000000000000001E-3` lies beyond 15 digits, so Excel shows it as `0.004`.
- **Don't save V0926.** Saving it in Excel changes its SHA-256, and then it no longer matches the pin. Sorting or filtering to find rows is fine; close without saving.
- **Pick the rows in Excel**, not with a filter export, a formula column copied out, or a script.
- Fill in `checked_by` and `checked_on` in `wago_v0926.source.toml` when done.

## Choosing the rows

Aim for variety, so the rows exercise what the reader can get wrong. The criteria below name columns and conditions only; which rows meet them is for you to find. Where a condition doesn't occur in the file, skip it and say so in the PR.

1. **Spread over the sheet:** about a third from the first thousand rows, a third from the middle, a third from the last thousand.
2. **Part-number shapes:** different lengths before and after the dash. Any shape that stands out (letters, a slash, more than one dash, a leading zero) at least once.
3. **Weight with float noise:** not checkable in Excel, which shows at most 15 significant digits, so the noise never appears. Skipped for #5. The WAGO fixture (#6) carries float noise in its weights by design (D16), so the reader's tests cover it.
4. **Clean weights:** at least 3 rows where the stored weight has 3 decimals or fewer.
5. **Weight edges:** the smallest non-zero weight you can find; a weight of 1 kg or more; at least 2 empty weights.
6. **Rounding edges:** at least 2 rows whose weight has a 5 in the fourth decimal place, so that rounding half up is exercised.
7. **Units:** every distinct value of `Mengeneinheit` at least once. The filter drop-down on that column lists them.
8. **GTIN prefixes:** if any GTIN starts with something other than the prefix most rows share, at least one of those.
9. **Weight stored as text:** at least 2 rows whose weight cell is left-aligned with Excel's green triangle (number stored as text).
