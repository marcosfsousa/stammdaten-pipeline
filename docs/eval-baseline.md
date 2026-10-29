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

## Reproducing

With V0926 in `input/` (README, Setup) and B generated (`python -m stammdaten.eval.generator_b`), run `python -m stammdaten.eval` for the eval with the LLM step (needs the Groq key), or `python -m stammdaten eval` for the one without it. The results go to `out/eval/<timestamp>/results.json`, next to the run's database and CSVs. A new call can propose differently, so a rerun with the LLM step is a new sample, not a reproduction. The eval is manual and never runs in CI (D16).
