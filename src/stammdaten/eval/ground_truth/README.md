# Ground truth

Two hand-made ground truths live here: A's (WAGO, below) and Kaiser's (further down). B's ground truth comes from its generator and isn't committed (D27).

**Format check while typing:** `pytest tests/test_ground_truth_files.py -q` checks every CSV here against its Supplier's rules and names the line and rule of each problem. Run it every few rows, not only at the end. For Kaiser, a local-only test in the same file also checks that no picked row is one D35 rejects.

## Supplier A (WAGO)

`wago_v0926.csv` holds about 30 WAGO articles, typed by hand from V0926 as opened in Excel (#5, D16, D18). It is the anchor for the WAGO reader and for the 100 % identifier test, so no value in it may come from code that reads V0926, and no row or value from the agent.

`wago_v0926.source.toml` records which file the values were checked against: its file name and SHA-256, the same pin as `scripts/fetch_v0926.py`. If WAGO's file changes, the fetch script stops, and every row here is re-checked against the new file.

Only these individual values are committed. No price, no name, no other column, no note copied from the sheet (D9, D16).

### Columns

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

### How to fill it

- **Don't edit the CSV in Excel.** Excel turns a GTIN into `4.04545E+12` and rewrites the file in its own format. Use a text editor such as VS Code: UTF-8, comma-separated, one header row.
- **Read the weight from the formula bar, not the cell.** The cell display may already be rounded; the formula bar shows up to 15 significant digits. Round that value (D20). Float noise such as `4.0000000000000001E-3` lies beyond 15 digits, so Excel shows it as `0.004`.
- **Don't save V0926.** Saving it in Excel changes its SHA-256, and then it no longer matches the pin. Sorting or filtering to find rows is fine; close without saving.
- **Pick the rows in Excel**, not with a filter export, a formula column copied out, or a script.
- Fill in `checked_by` and `checked_on` in `wago_v0926.source.toml` when done.

### Choosing the rows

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

## Supplier C (Kaiser)

`kaiser_2026-07-01.csv` holds exactly 30 Kaiser articles, copied or typed by hand from Kaiser's price list as opened in Excel (#61, D16, D18, D35). As for A, no value in it may come from code that reads the file, and no row or value from the agent.

`kaiser_2026-07-01.source.toml` records the file the values were checked against, the same pin as `scripts/fetch_kaiser.py`. No price, no name, no other column (D9, D16).

### Columns

The rules are D35 in `docs/decisions.md`. The CSV's columns follow the sheet's order, so the five cells of a row can be copied in one go. The eval reads columns by name, so the order differs from A's on purpose.

| Column | What to write | Source column |
|---|---|---|
| `supplier_article_number` | Copied verbatim, spaces, dots and slashes included. | A `Artikelnummer` |
| `unit` | Copied verbatim: `ST`. | E `Einheit` |
| `gtin` | Copied verbatim, every digit. | M `EAN/GTIN` |
| `weight` | The cell as shown, rounded half up to 3 decimal places and written with exactly 3 and a decimal point, in the source's unit: `3.46` → `3.460`, `12` → `12.000`, `0.0045` → `0.005`. Empty if the cell is empty. | AB `Einzelgewicht` |
| `weight_unit` | Copied verbatim: `G` or `KG`. Empty if `weight` is empty. | AC `Einzelgewicht-Einheit` |
| `manufacturer_part_number` | Always empty (D35). | none |
| `manufacturer` | Always empty (D35). | none |

Every cell you copy is stored as text, so what Excel shows is exactly what the file holds: there is no formula bar to check and no float noise, unlike A's weights.

### How to fill it

1. **Open the file read-only:** *File → Open → Browse*, select the file, then the arrow next to *Open* → *Open Read-Only*. Filtering, sorting and hiding are then never saved, so the pin stays valid. Close without saving.
2. **Hide every column except A, E, M, AB and AC.** Ctrl-click the column headers B:D, F:L, N:AA and AD:BE, then right-click → *Hide*.
3. **Turn on filters:** *Data → Filter*. Use them to find rows for the criteria below.
4. **Copy only the visible cells.** Select the row's cells from A to AC (several rows at once is fine), then *Home → Find & Select → Go To Special… → Visible cells only → OK* (shortcut Alt+;), then Ctrl+C. Without that step Excel also copies the hidden columns. Check the first paste: it should hold exactly 5 values per row, separated by tabs.
5. **Paste into a new, untitled VS Code tab, not into the CSV.** Convert it there with *Find → Replace* and regex on (the `.*` button):
   - `\t` → `,`
   - `^(.+)$` → `$1,,` (adds the two empty columns)
6. **Pad the weights by hand** to exactly 3 decimals, and round any with more than 3 (half up).
7. **Move the lines into `kaiser_2026-07-01.csv`** below the header, then run `pytest tests/test_ground_truth_files.py -q`. Fix each line it names by looking at the row in Excel again.
8. When all 30 rows are in and the check passes, fill in `checked_by` and `checked_on` in `kaiser_2026-07-01.source.toml`.

Don't edit the CSV in Excel; it rewrites the file in its own format.

### Choosing the rows

Exactly 30 rows. The criteria name columns and conditions only; which rows meet them is for you to find. One row may meet several. Where a condition doesn't occur, skip it and say so in the PR.

1. **Spread over the sheet:** about 10 rows from the first 1,700, 10 from the middle and 10 from the last 1,700.
2. **Article-number shapes** (column A), at least one of each: digits with a dash only; with a space (*Text Filters → Contains…* `" "`); with a slash (`/`); with dots (`.`); starting with a letter.
3. **Weights in `KG`:** at least 3 (filter AC on `KG`; D35 counts 52).
4. **Empty weights:** at least 2 (filter AC on *(Blanks)*; D35 counts 36).
5. **Weights to pad:** at least one each with no decimal point (*Text Filters → Does Not Contain…* `.`; this also lists the empty cells, so skip those), one decimal (*Custom Filter… → equals* `*.?`) and two decimals (`*.??`).
   *Found for #61 (13.11.2026):* the file has no weight without a decimal point. 5,136 weights have two decimals, 1 has one (it is in the ground truth), 2 have a decimal comma (the `auf Anfrage` rows) and 36 are empty.
6. **Weights to round:** at least 2 with 4 or more decimals (*equals* `*.????*`), ideally one with a 5 in the fourth decimal (`*.???5*`), so that rounding half up is exercised.
   *Found for #61:* no weight in the file has more than two decimals, so this criterion was skipped. Kaiser's ground truth doesn't exercise rounding; A's does.
7. **GTIN prefixes:** the file covers several brands of the group, so GTINs start with different company prefixes. Sort on column M and pick rows from at least 3 different leading 7-digit groups.
8. **Avoid the 26 rows D35 rejects:**
   - **24 rows with a duplicated article number** (12 pairs on adjacent rows). Select column A, then *Home → Conditional Formatting → Highlight Cells Rules → Duplicate Values…*, and skip every highlighted row.
   - **2 rows priced `auf Anfrage`**, whose `Einheit` is `KAR`. Filter E: any row not `ST` is one of them.

   The local-only test catches a slip here too, but only after the row is typed.
