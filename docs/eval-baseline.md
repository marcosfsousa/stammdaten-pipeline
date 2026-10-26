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

## Reproducing

With V0926 in `input/` (README, Setup), run `python -m stammdaten eval`. The results go to `out/eval/<timestamp>/results.json`, next to the run's database and CSV. The eval is manual and never runs in CI (D16).
