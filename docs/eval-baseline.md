# Eval baseline

The floor the LLM step is measured against (spec "Evaluation", #12). Each baseline is one `python -m stammdaten eval` run on a committed tree. The rules for every number are D25 in `docs/decisions.md`.

## Supplier A: WAGO V0926, hand-coded mapping

Measured on 26.10.2026 by Marcos.

| | |
|---|---|
| Commit | `544eac8`, no uncommitted changes |
| Input | `EURO-Preisliste-202620-V0926.xlsx`, SHA-256 `14804f6afea07136f7160ea2e90aa2ccb078674cce12f707800b93bfb3822caf` (pin matched) |
| Mapping | `src/stammdaten/suppliers/wago_v0926.toml`, version 1, confirmed by Marcos on 2026-10-22 |
| Ground truth | `src/stammdaten/eval/ground_truth/wago_v0926.csv`, 31 rows |
| Batch | `20261026-204350-c1c8` |

**Rows:** read 30,907, accepted 30,900, rejected 7 (`name.missing`), written 30,900, rejected at export 0.

| Metric | Result | Note |
|---|---|---|
| Identifier exact match | **31/31 (100 %)** | Gate passed. Measured on the exported CSV. |
| Mapping accuracy per column | 21/21 (100 %) | By construction: for A the proposal and the confirmed mapping are the same file (D25). Means something only once the LLM proposes (#15). |
| Field accuracy, verbatim | 62/62 (100 %) | GTIN and unit |
| Field accuracy, derived by a rule | 89/89 (100 %) | Manufacturer part number (`same_as`), weight, weight unit |
| Field accuracy, coded from a lookup | 31/31 (100 %) | Manufacturer |
| Field accuracy, missing | 4/4 (100 %) | 2 rows with no weight, so weight and weight unit both missing |
| Ground-truth rows with no record | 0 | |
| Share of rows sent to Value Review | not measured | No Value Review until #17 |
| Mapping Proposals corrected per Confidence band | not measured | No Mapping Proposals until #15 |

**Not covered by A's ground truth (D16):** name and price. Price accuracy is measured on B only.

**Checks against a second source (global rule 1):** all 186 compared values were also pulled from the eval database with `sqlite3` and compared with the ground-truth CSV using `diff`: no differences. All 31 ground-truth identifier sets were found in the exported CSV with `grep`. The CSV holds 30,900 data rows by `wc -l`. The per-kind counts from `sqlite3` match the table above.

**Found by the first run:** a typo in the ground truth. The first run, on `89214a5`, scored 88/89 under "derived by a rule": `2001-1311/1000-410` was typed with weight 0.006. Cell P215 of V0926 holds `5.0000000000000001E-3` in the workbook XML, and the pipeline wrote 0.005. The author checked the value in Excel and corrected the ground truth (`544eac8`). The pipeline was right. No earlier check had compared a ground-truth weight with V0926: the tests read the ground truth only for identifiers, manufacturer and unit, and the fixture's weights are synthetic (D16).

## A and B with the LLM step (#18)

Measured on 29.10.2026 by Marcos with `python -m stammdaten.eval`, the rules of D25 and D32.

| | |
|---|---|
| Commit | `13a618e`, no uncommitted changes |
| Results | `out/eval/20261029-143402/results.json` (not committed) |
| Model | `openai/gpt-oss-20b`, prompt `column-mapping/1` (D28, D29) |
| A's call | batch `20261029-133402-c441`, request `req_01m63xwbaweyq8x2g4p7r90rbk`, 2,363 tokens, valid |
| B's call | batch `20261029-133536-0289`, request `req_01m63xz2f7ek1sb7605ee7ree4`, 1,093 tokens, valid |
| Mapping truth | A: `suppliers/wago_v0926.toml`; B: `suppliers/supplier_b.toml` (version 1 as confirmed by Marcos) |
| Confirmed by | `eval:Marcos`, the scripted human (D32) |

**Rows:**
- A: read 30,907, accepted 30,900, rejected 7, held 0, written 30,900, rejected at export 0. One run.
- B, run 1: read 400, accepted 361, rejected 34, held 5, written 361. The eval accepted all 5 repairs. Run 2: accepted 366, rejected 34, held 0, written 366, rejected at export 0.

| Metric | A (WAGO) | B | A's baseline |
|---|---|---|---|
| Identifier exact match | **31/31 (100 %)** | **366/366 (100 %)** | 31/31 |
| Mapping accuracy per column | **15/21 (71.4 %)** | 12/12 (100 %) | 21/21, by construction |
| Field accuracy, verbatim | 62/62 | 2,165/2,165 | 62/62 |
| Field accuracy, derived by a rule | 89/89 | 1,055/1,055 | 89/89 |
| Field accuracy, coded from a lookup | 31/31 | none in B | 31/31 |
| Field accuracy, missing | 4/4 | 74/74 | 4/4 |
| Ground-truth rows with no record | 0 | 0 | 0 |
| Rows sent to Value Review | 0/30,907 (0 %) | 5/400 (1.25 %) | not measured |
| Value Review items needing correction | none held | 0/5 | not measured |
| Expected Rejections | not measured (no file for A) | 34/34, 0 missing, 0 unexpected | not measured |
| Corrected, Confidence [0, 0.5) | 1/1 | 0/0 | not measured |
| Corrected, Confidence [0.5, 0.9) | 0/0 | 0/0 | not measured |
| Corrected, Confidence [0.9, 1.0] | **5/12 (41.7 %)** | 0/10 | not measured |
| Corrected, proposed as `none` | 0/8 | 0/2 | not measured |

Field accuracy doesn't measure the proposal: the scripted human corrects every wrong column before the run (D32), so the run uses the mapping truth, and A's field numbers equal its baseline.

**A's proposal: 6 columns wrong.** Every one is in the table above as a correction, and a wrong proposal never reached a record.

| Column | Proposed | Confidence | Right |
|---|---|---|---|
| Bezeichnung englisch | name | 99.7 % | none |
| Bezeichnung französisch | name | 99.7 % | none |
| Preiseinheit | unit | 100 % | net_purchase_price.per |
| Verpackungseinheit (VPE) | unit | 100.0 % (30,906/30,907) | none |
| Unterverpackungseinheit (UVPE) | unit | 19.5 % | none |
| Zolltarifnummer / Warennummer | manufacturer_part_number | 99.1 % | none |

**Finding: on A, Confidence doesn't separate right from wrong proposals.** 5 of the 12 proposals in the top band were wrong. For the text fields (name, unit) Confidence measures only how often the column is filled (D29), and a customs tariff number passes the identifier format check. Only `UVPE`, a column that is mostly empty, fell into the lowest band. On B every proposal was right, so B's bands say nothing either way. One call per Supplier is one sample, not a measurement of the model.

**Checks against a second source (global rule 1):**
- The `sqlite3` CLI on the eval database: the two `llm_call` events, the `mapping_review` counts per band, the stored decisions (5 accepted, by `eval:Marcos`), and all 8 batches finished.
- B's `reject` events in the final run, from `sqlite3`, with `diff` against `expected_rejections.csv`: identical, 34 lines.
- Identifiers read from both exported CSVs with `awk` (not Python's `csv` module): all 366 and 31 ground-truth triples found; the article numbers in each CSV are unique; `wc -l` gives 30,900 and 366 data rows.
- B's 3,294 stored values (366 rows × 9 fields), from `sqlite3`, with `diff` against the ground truth: identical.

## A, B and Kaiser with the LLM step (#62)

Measured on 13.11.2026 by Marcos with `python -m stammdaten.eval`, under the rules of D25, D32 and D35. Since the run of 29.10.2026, every call sends `max_completion_tokens` of 8,192, and a cut answer is refused (D28 amendment of 13.11.2026). So A's and B's requests are not the same bytes as on 29.10.

| | |
|---|---|
| Commit | `2bc767f`, no uncommitted changes |
| Results | `out/eval/20261113-173224/results.json` (not committed) |
| Model | `openai/gpt-oss-20b`, prompt `column-mapping/1` (D28, D29) |
| A's call | batch `20261113-163224-ce79`, request `req_01m7aw1pmce4ds157dppe9pbx3`, 2,042 tokens (1,540 completion), valid |
| B's call | batch `20261113-163400-31ba`, request `req_01m7aw4ggpehwsetabhq69y4mr`, 981 tokens (567 completion), valid |
| Kaiser's call | batch `20261113-163402-1f42`, request `req_01m7aw4m2ce7ksbq1qfbegrh28`, 2,727 tokens (1,951 completion), valid |
| Mapping truth | A: `suppliers/wago_v0926.toml`; B: `suppliers/supplier_b.toml`; Kaiser: `suppliers/kaiser_2026-07-01.toml` (version 1 as confirmed by Marcos on 13.11.2026) |
| Confirmed by | `eval:Work`, the scripted human (D32) |

**Rows:**
- A: read 30,907, accepted 30,900, rejected 7, held 0, written 30,900, rejected at export 0. One run.
- B, run 1: read 400, accepted 361, rejected 34, held 5, written 361. The eval accepted all 5 repairs. Run 2: accepted 366, rejected 34, held 0, written 366, rejected at export 0.
- Kaiser: read 5,175, accepted 5,149, rejected 26 (24 `identifier.duplicate`, 2 `price.unreadable`), held 0, written 5,149, rejected at export 0, 36 `weight.empty_becomes_zero` warnings. One run. This is D35's forecast, and the author's own run gave the same (D35 note of 13.11.2026).

| Metric | A (WAGO) | B | Kaiser | A on 29.10 |
|---|---|---|---|---|
| Identifier exact match | **31/31 (100 %)** | **366/366 (100 %)** | **30/30 (100 %)** | 31/31 |
| Mapping accuracy per column | **14/21 (66.7 %)** | 12/12 (100 %) | **57/57 (100 %)** | 15/21 |
| Field accuracy, verbatim | 62/62 | 2,165/2,165 | 86/86 | 62/62 |
| Field accuracy, derived by a rule | 89/89 | 1,055/1,055 | 26/26 | 89/89 |
| Field accuracy, coded from a lookup | 31/31 | none in B | none in Kaiser | 31/31 |
| Field accuracy, missing | 4/4 | 74/74 | 68/68 | 4/4 |
| Ground-truth rows with no record | 0 | 0 | 0 | 0 |
| Rows sent to Value Review | 0/30,907 (0 %) | 5/400 (1.25 %) | 0/5,175 (0 %) | 0/30,907 |
| Value Review items needing correction | none held | 0/5 | none held | none held |
| Expected Rejections | not measured (no file for A) | 34/34, 0 missing, 0 unexpected | not measured row by row; by count in a local-only test (D35 note) | not measured |
| Corrected, Confidence [0, 0.5) | 2/2 | 0/0 | 0/0 | 1/1 |
| Corrected, Confidence [0.5, 0.9) | 0/0 | 0/0 | 0/0 | 0/0 |
| Corrected, Confidence [0.9, 1.0] | **5/11 (45.5 %)** | 0/10 | 0/9 | 5/12 |
| Corrected, proposed as `none` | 0/8 | 0/2 | 0/48 | 0/8 |

As on 29.10, field accuracy doesn't measure the proposal: the scripted human corrects every wrong column before the run (D32).

**Kaiser's proposal: all 57 columns right.** These are the 9 columns that feed a field, each at 99.3–100 % Confidence, and 48 `none`. `Artikelnummer` scored 99.5 % because its 24 duplicate rows fail the check, and `Einzelgewicht` and its unit scored 99.3 % because of the 36 rows with no weight. Both `Palette Menge` columns, read as `Palette Menge [Z]` and `[BE]` (D34), were proposed as `none`. The author's own proposal earlier the same day (batch `20261113-160008-d4bd`) had the same 57 assignments, with 1,950 completion tokens. That is 98 under the 2,048 at which the first proposal was cut (D28 amendment). Kaiser's manufacturer and manufacturer part number are missing under D35, so its 68 missing values include 60 that D35 rules missing.

**A's proposal: 7 columns wrong, against 6 on 29.10.**

| Column | Proposed | Confidence | Right | On 29.10 |
|---|---|---|---|---|
| Bezeichnung englisch | name | 99.7 % | none | the same |
| Bezeichnung französisch | name | 99.7 % | none | the same |
| Listenpreis pro Preiseinheit | net_purchase_price.per | 90.4 % | net_purchase_price | right |
| Preiseinheit | unit | 100 % | net_purchase_price.per | the same |
| Verpackungseinheit (VPE) | unit | 100.0 % (30,906/30,907) | none | the same |
| Unterverpackungseinheit (UVPE) | unit | 19.5 % | none | the same |
| Kupfergewicht pro Artikel in kg | weight | 17.6 % | none | right |
| Zolltarifnummer / Warennummer | — | — | none | wrong (manufacturer_part_number) |

With the price column proposed as the price's quantity, no column was proposed as `net_purchase_price`. The confirmation corrected it, as it did every other wrong column.

**Finding: A's mapping accuracy moved between two samples, 15/21 and 14/21.** Five wrong columns repeat. One wrong column became right, and two right ones became wrong. The requests differ by the token limit, and Groq at temperature 0 is not known to be reproducible. So this is two samples, not a trend and not a measurement of the model. The seed check and the repeated proposals of D33 item 3 (#63, #64) are what measure this. The finding of 29.10 still holds: on A, the top Confidence band holds 5 wrong proposals of 11.

**Checks against a second source (global rule 1):**
- **The `sqlite3` CLI on the eval database:**
  - 11 batches, all finished.
  - All 3 `llm_call` events finished with `stop`.
  - The `mapping_review` events marked corrected are A's 7 above, with their Confidence, and none for B or Kaiser.
  - Kaiser's final run holds 24 `identifier.duplicate` and 2 `price.unreadable` `reject` events, and 36 `weight.empty_becomes_zero` `export_warning` events.
- **Kaiser's identifiers, read from `Kaiser_ameise.csv` with `awk`** (not Python's `csv` module): all 30 ground-truth triples (article number, GTIN, empty HAN) are found, each exactly once. No article number is in the CSV twice, and `wc -l` gives 5,149 data rows.

## Reproducing

With V0926 in `input/` (README, Setup), B generated (`python -m stammdaten.eval.generator_b`) and Kaiser fetched (`python scripts/fetch_kaiser.py`), run `python -m stammdaten.eval` for the eval with the LLM step (needs the Groq key), or `python -m stammdaten eval` for the one without it. The results go to `out/eval/<timestamp>/results.json`, next to the run's database and CSVs. A new call can propose differently, so a rerun with the LLM step is a new sample, not a reproduction. The eval is manual and never runs in CI (D16).
