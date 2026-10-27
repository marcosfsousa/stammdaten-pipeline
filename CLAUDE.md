# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral Article Records and exports them as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read. The point is the discipline around reading files: the LLM proposes and a human or a rule confirms, uncertain values stop at review, every run can be traced and rolled back, and the result is measured, not asserted.

Updated at the end of each session (spec, "Working method").

## Start of every session

1. Read `docs/decisions.md` for D1–D26 and the rules. Open GitHub issues say what comes next; `docs/timelog.md` (local only) says how many hours are logged.
2. Read `CONTEXT.md` and use its terms: Supplier, Manufacturer, Article Record, Supplier Mapping, Mapping Proposal, Confidence, Mapping Confirmation, Value Review, Rejection, Batch.
3. The spec is `docs/spec.md`. If implementation shows it is wrong, amend the spec first, in its own commit.

## Current state

The box started on 19.10.2026. Plan session 1, the Ameise spike, is done (D19, issue #1 closed): no real import, so the Exporter is built against `docs/ameise-format.md`, and a real import stays item 3 on the weeks 3–4 list. Plan session 2 is done (20.10.2026). It covered #2, the repo skeleton (PR #20), with the data-file guard widened in PR #21 (D16 amendment). It also covered #3, Article Records with batch ID and provenance (PR #22). The record has 10 fields, because D8 was amended to add `weight_unit`. The store keeps one row per field and writes each field together with its provenance record, atomically. Batch state held in the database, not only in memory, is item 10 on the weeks 3–4 list, and a weight plausibility check is item 11 (from PR #24). Closing #3 also unblocked #8, which belongs to session 4. The plan is filed as GitHub issues #1–#19 (`ready-for-agent`, except #5, which is `human`); work the issues whose blockers are all closed.

Plan session 3 is done (21.10.2026; hours and any slip in the timelog). #4 is done (PR #23): `scripts/fetch_v0926.py` places V0926 in `input/` only if its file name and SHA-256 match the pin. #5 is done (PR #24): 31 rows of A's ground truth, typed by the author, in `src/stammdaten/eval/ground_truth/wago_v0926.csv`, and D20, the normalisation rules for A. #6 is done (PR #26): `tests/fixtures/wago_v0926_fixture.xlsx`, built by `build_wago_fixture.py` next to it, in V0926's layout, with identifiers from the ground truth and every other value synthetic; two local-only tests compare it with V0926 when the file is in `input/`. #7 is done (PR #27): `read_xlsx` in `src/stammdaten/reader.py`, and D21. openpyxl is now a dependency.

Plan session 4 is done (22.10.2026). #8 is done (PR #29): the Supplier Mapping store in `src/stammdaten/mapping.py` (numbered versions, proposed → confirmed once by a named human, never edited), with `Store.confirmed_mapping()` as the rule 2 gate; A's mapping is `src/stammdaten/suppliers/wago_v0926.toml`, confirmed by the author, and D20 was amended so A's list price fills `net_purchase_price`. #9 is done (PR #30): `validate.py` (identifier and GTIN checks), `normalise.py` (weight, price, text) and `rows.py`, whose `process_rows(store, supplier, rows)` takes raw rows through the confirmed mapping, logs one `reject` stage event per failing field, upserts accepted rows and logs the counts as a `normalise` stage event. D22 says which fields are import-critical. 8 Kaiser and JUNG test literals, typed by the author, are in `tests/fixtures/identifier_literals.toml`.

Plan session 5 is done (26.10.2026), and with it the hour-10 checkpoint: WAGO → Ameise CSV runs end to end. #10 is done (PR #32): the Ameise Exporter in `src/stammdaten/ameise.py` (`export_ameise`, `check_ameise_file`), the golden file `tests/fixtures/ameise_golden.csv`, and D23 (the Exporter's rules: empty weight or price written with an `export_warning`, `Stck` → `Stk`, UTF-8 without BOM, no `Artikelnummer` column, `export_reject` events for currency, negative values, missing name, invalid GTIN). #11 is done (PR #33): `python -m stammdaten run` (`src/stammdaten/pipeline.py`, `__main__.py`) and D24. A run checks the pin, reads, uses the confirmed mapping, normalises, upserts, exports only the records it accepted, and validates the export, under one batch ID. The CSV gets its final name only after export validation passes. The pin comes from `src/stammdaten/eval/ground_truth/wago_v0926.source.toml`, and the reader hashes and parses the same bytes. `src/stammdaten/eval/metrics.py` has `identifier_exact_match`, and a local-only test holds A at 31/31 on V0926.

Plan session 6 is in progress (26.10.2026). #12 is done (PR #35): D25 (the eval's rules), the metric functions in `src/stammdaten/eval/metrics.py` (`mapping_accuracy` with `assignments`, `field_accuracy_by_kind`, `review_share`, `corrected_by_band`), the harness in `src/stammdaten/eval/harness.py` and `python -m stammdaten eval`. An eval run uses a fresh store in `out/eval/<timestamp>/`, writes `results.json` with the commit, and exits 1 below 100 % identifier exact match, on a refused run or a missing input; it refuses a workdir that already holds a store. A's baseline is in `docs/eval-baseline.md` (commit 544eac8): every measurable metric at 100 %, mapping accuracy 100 % by construction, Value Review share and corrections per Confidence band not measured until #17 and #15. The first eval run found a typo in A's ground truth, which the author corrected.

The hour-10 review is done (27.10.2026, D26): the plan continues unchanged, with no cut; slip 0 at 10.0 h logged. The Groq model and its ID are chosen in #14, not before.

**Next: #13 (generator B)**, the rest of plan session 6, unblocked. What it needs:

- **V0926 through the run:** 30,907 rows read, 30,900 accepted, 7 rejected (`name.missing`: empty `Bezeichung deutsch`), 30,900 written, 0 rejected at export, 676 `export_warning` events for an empty weight. None of the 7 rejected rows is in A's ground truth. One run takes about 75 s.
- **The log.** Stage events in run order: `hash_check` (file, SHA-256, expected, match; a second one with `match: false` if the bytes read differ from the pin), `read` (file, SHA-256, sheet, headers, rows), `mapping` (version, who confirmed it, when), `reject` (file, sheet, row, field, rule, column, raw value), `normalise` (rows, accepted, rejected), `export_reject`, `export_warning`, `export` (file, SHA-256, counts; it names the `.tmp` file), `export_check` (final file, problems), `run` (read, accepted, rejected, written, rejected at export). The weeks 3–4 log report (item 6) reads these.
- **The eval.** B joins `SUPPLIERS` in `harness.py` when it has an input, a pin, a confirmed mapping and a ground truth (#13 makes the file and ground truth; #16 the mapping; #18 the run). Field accuracy compares exact strings (D25), so B's ground truth must be written as the records hold values: weights with 3 decimals, prices as `str(Decimal)`.
- **For #13:** the 8 Kaiser and JUNG literals in `tests/fixtures/identifier_literals.toml` are the real values allowed in tests (D16). `validate.py` holds the identifier and GTIN checks that B's planted mess has to be linked to.
- **Known limits (D21).** A formula with no cached result reads as empty; one date or stray cell refuses the whole file. Both wait for Supplier B (#13): at its start, decide whether B plants no such cells or #13 widens the reader (D26). A run that accepts 0 rows writes a header-only CSV that replaces an earlier one (PR #33 review, left as is).

This machine has a JTL-Wawi 2.1.3 test instance (company database `eazybusiness`, synthetic data only). Its Windows services are set to start automatically (checked 19.10.2026): the two JTL.MessageBroker (EventBus) services, JTL-ServiceBridge, SQL Server (JTLWAWI) and its CEIP telemetry service. Set them to manual start. A reference copy of V0926 is kept outside the clone, at `C:\Users\Work\Documents\stammdaten-reference\` (README setup step 3); `python scripts/fetch_v0926.py --from <that path>\EURO-Preisliste-202620-V0926.xlsx` loads it if WAGO's download changes or disappears. The same folder holds the JUNG and Kaiser files the test literals were typed from; their SHA-256 values are in `tests/fixtures/identifier_literals.toml`.

## Hard rules

Copied from `docs/spec.md`; the spec is authoritative if the two ever differ.

1. **Identifiers are copied, never generated.** Article numbers, manufacturer part numbers and GTINs come verbatim from the source and are checked against format rules, including the GTIN check digit. If the model's output contains an identifier that isn't in the source, the row is rejected.
2. **Deterministic backbone.** Normalisation, validation, upsert and export are plain code. The LLM works only before the point where both paths converge.
3. **Missing stays missing.** A field the source doesn't contain is empty and flagged. It's never filled with a plausible guess.
4. **Row-level rejection.** An error in an import-critical field blocks the whole row, not the run.
5. **Every run has a batch ID.** All changes from a run can be undone together.
6. **The log is written by code.** Provenance is recorded deterministically at each stage, never summarised by a model.
7. **One mapping confirmation per supplier.** A human confirms how a supplier's columns map to the schema once. The confirmed mapping is stored and reused until the supplier's format changes.
8. **Per-field metadata from v1.** Every output value carries its source, its kind and a confidence. Kinds: read verbatim, derived by a rule, coded from a lookup, or interpreted by the model.

In the MVP, rules 5 and 6 are thin versions (D7).

## Open questions

Status of the spec's open questions [OQ1–14]:

| OQ | Status |
|---|---|
| 1 Article schema | Settled: ~8 fields (D8); Ameise field names and value rules in `docs/ameise-format.md` (D19), gaps marked UNCONFIRMED. |
| 2 Ameise validation depth | Settled: documented format, no real import (D19). A real import is item 3 on the weeks 3–4 list. |
| 3 Mapping proposals | Settled: LLM proposes every column, value-based check (D13). |
| 4 Confidence | Settled: value-based evidence (D12). |
| 5 Review step | Settled: CLI (D15). |
| 6, 7 Storage, models | Settled: SQLite, Groq behind a thin interface (D14). |
| 8 Sample data | Settled: WAGO as A, synthetic B (D9); sources in `docs/sources.md`. |
| 9 PDF | Out of the 4-week box (D5). |
| 10, 11, 12 Matching, stale data, agent frameworks | Out of the 4-week box (D6). |
| 13, 14 Repo layout, language | Settled: `eval/` as its own module, English (D15). |

## Working rules

- **No client data, ever (D17).** Client work runs in a separate clone. Nothing from a client file — value, header, sheet or supplier name — enters code, tests, commits, issues or docs here.
- **No manufacturer file, and no excerpt of one, is committed (D9, D16).** Fetched files go in `input/`, run output in `out/`; both are gitignored. Only the values D16 lists under "Committed data" are committed.
- **Tests (D16):** strict TDD on the critical path — a bug there could change a value in the Ameise CSV, a log record or an eval number. LLM output quality is measured in `eval/`, never tested.
- **Ground truth for A (D18):** the author types every value from V0926; the agent supplies an empty template and selection criteria, never a row or a value.
- **Branches and PRs:** no commits straight to `main`. Each piece of work gets a branch off `main` named `type/N-short-slug`, where type is `issue`, `fix` or `chore` and N is the issue number when there is one (e.g. `issue/2-repo-skeleton`). Docs that belong to the work, such as a decision amendment, go on the same branch as their own commit; a standalone doc edit gets its own `chore/` branch. The agent reviews the PR (`/review-pr`) and fixes findings with the owner's OK; the owner merges, with a merge commit. If anything about this is unclear, ask instead of assuming.
- **Timelog (D18):** one row per sitting in `docs/timelog.md`. Review at every 10 logged hours, or once slip reaches 2 h. Decisions from a review go into `docs/decisions.md`.
