# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral Article Records and exports them as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read. The point is the discipline around reading files: the LLM proposes and a human or a rule confirms, uncertain values stop at review, every run can be traced and rolled back, and the result is measured, not asserted.

Updated at the end of each session (spec, "Working method").

## Start of every session

1. Read `docs/decisions.md` for D1–D35 and the rules. Open GitHub issues say what comes next; `docs/timelog.md` (local only) says how many hours are logged.
2. Read `CONTEXT.md` and use its terms: Supplier, Manufacturer, Article Record, Supplier Mapping, Mapping Proposal, Confidence, Mapping Confirmation, Value Review, Rejection, Batch.
3. The spec is `docs/spec.md`. If implementation shows it is wrong, amend the spec first, in its own commit.

## Current state

The box started on 19.10.2026. Plan session 1, the Ameise spike, is done (D19, issue #1 closed): no real import, so the Exporter is built against `docs/ameise-format.md`, and a real import stays item 3 on the weeks 3–4 list. Plan session 2 is done (20.10.2026). It covered #2, the repo skeleton (PR #20), with the data-file guard widened in PR #21 (D16 amendment). It also covered #3, Article Records with batch ID and provenance (PR #22). The record has 10 fields, because D8 was amended to add `weight_unit`. The store keeps one row per field and writes each field together with its provenance record, atomically. Batch state held in the database, not only in memory, is item 10 on the weeks 3–4 list, and a weight plausibility check is item 11 (from PR #24). Closing #3 also unblocked #8, which belongs to session 4. The plan is filed as GitHub issues #1–#19 (`ready-for-agent`, except #5, which is `human`); work the issues whose blockers are all closed.

Plan session 3 is done (21.10.2026; hours and any slip in the timelog). #4 is done (PR #23): `scripts/fetch_v0926.py` places V0926 in `input/` only if its file name and SHA-256 match the pin. #5 is done (PR #24): 31 rows of A's ground truth, typed by the author, in `src/stammdaten/eval/ground_truth/wago_v0926.csv`, and D20, the normalisation rules for A. #6 is done (PR #26): `tests/fixtures/wago_v0926_fixture.xlsx`, built by `build_wago_fixture.py` next to it, in V0926's layout, with identifiers from the ground truth and every other value synthetic; two local-only tests compare it with V0926 when the file is in `input/`. #7 is done (PR #27): `read_xlsx` in `src/stammdaten/reader.py`, and D21. openpyxl is now a dependency.

Plan session 4 is done (22.10.2026). #8 is done (PR #29): the Supplier Mapping store in `src/stammdaten/mapping.py` (numbered versions, proposed → confirmed once by a named human, never edited), with `Store.confirmed_mapping()` as the rule 2 gate; A's mapping is `src/stammdaten/suppliers/wago_v0926.toml`, confirmed by the author, and D20 was amended so A's list price fills `net_purchase_price`. #9 is done (PR #30): `validate.py` (identifier and GTIN checks), `normalise.py` (weight, price, text) and `rows.py`, whose `process_rows(store, supplier, rows)` takes raw rows through the confirmed mapping, logs one `reject` stage event per failing field, upserts accepted rows and logs the counts as a `normalise` stage event. D22 says which fields are import-critical. 8 Kaiser and JUNG test literals, typed by the author, are in `tests/fixtures/identifier_literals.toml`.

Plan session 5 is done (26.10.2026), and with it the hour-10 checkpoint: WAGO → Ameise CSV runs end to end. #10 is done (PR #32): the Ameise Exporter in `src/stammdaten/ameise.py` (`export_ameise`, `check_ameise_file`), the golden file `tests/fixtures/ameise_golden.csv`, and D23 (the Exporter's rules: empty weight or price written with an `export_warning`, `Stck` → `Stk`, UTF-8 without BOM, no `Artikelnummer` column, `export_reject` events for currency, negative values, missing name, invalid GTIN). #11 is done (PR #33): `python -m stammdaten run` (`src/stammdaten/pipeline.py`, `__main__.py`) and D24. A run checks the pin, reads, uses the confirmed mapping, normalises, upserts, exports only the records it accepted, and validates the export, under one batch ID. The CSV gets its final name only after export validation passes. The pin comes from `src/stammdaten/eval/ground_truth/wago_v0926.source.toml`, and the reader hashes and parses the same bytes. `src/stammdaten/eval/metrics.py` has `identifier_exact_match`, and a local-only test holds A at 31/31 on V0926.

Plan session 6 is done (26.–27.10.2026). #12 is done (PR #35): D25 (the eval's rules), the metric functions in `src/stammdaten/eval/metrics.py` (`mapping_accuracy` with `assignments`, `field_accuracy_by_kind`, `review_share`, `corrected_by_band`), the harness in `src/stammdaten/eval/harness.py` and `python -m stammdaten eval`. An eval run uses a fresh store in `out/eval/<timestamp>/`, writes `results.json` with the commit, and exits 1 below 100 % identifier exact match, on a refused run or a missing input; it refuses a workdir that already holds a store. A's baseline is in `docs/eval-baseline.md` (commit 544eac8): every measurable metric at 100 %, mapping accuracy 100 % by construction, Value Review share and corrections per Confidence band not measured until #17 and #15. The first eval run found a typo in A's ground truth, which the author corrected.

The hour-10 review is done (27.10.2026, D26): the plan continues unchanged, with no cut; slip 0 at 10.0 h logged. The Groq model and its ID are chosen in #14, not before.

#13 is done (PR #38): D27 (what B plants and what its ground truth says) and `src/stammdaten/eval/generator_b.py`. `python -m stammdaten.eval.generator_b` writes into `input/supplier_b/`, from seed 13:
- `B-Preisliste-seed13.xlsx`: 400 rows, sheet `Preisliste`, header on row 1, 12 columns;
- `ground_truth.csv`: 366 rows, all 10 fields, written as the records hold values (361 until #17; the 5 rows held for Value Review are in it as a record holds them once the repair is accepted, D31);
- `expected_rejections.csv`: 34 rows (row, field, rule, kind; 39 until #17);
- `mess.json`: 22 kinds of mess (`MESS`), each with the rows whose cells show it.

None of it is committed. The workbook is stored uncompressed, so its SHA-256 depends only on seed and generator; the pin is `src/stammdaten/eval/ground_truth/supplier_b.source.toml`, and a test fails if the generator stops producing it. The link test checks `MESS` against `mess(kind, …)` tags written by hand at the test cases (`tests/mess_tags.py`).

Plan session 7 is done (27.–28.10.2026; hours and any slip in the timelog). #14 is done (PR #40): D28 (amended twice) and `src/stammdaten/llm.py`, the only module on the LLM side. `GroqLLM(store, api_key).complete_json(prompt_version=, messages=, schema=)` sends one request to the pinned `openai/gpt-oss-20b` (temperature 0, seed 14, `reasoning_effort` medium, strict JSON schema, 60 s, no retries) and returns the parsed object, or raises `LLMSchemaViolation`, `LLMEmpty` or `LLMHTTPError` with a code as `cause`. A missing key, prompt version or open batch, and an invalid schema, are refused before sending; once the request may have gone out, every way out logs exactly one `llm_call` stage event. `LLM` is the protocol pipeline tests fake. The tests replay real responses recorded by the author with `scripts/record_groq.py` into `tests/fixtures/groq/` (re-record steps in its README; a pin change fails a test until re-recorded). `schema_violation_400.modified.json` is a marked copy, not a real response. `jsonschema` is now a dependency. The key lives in a gitignored `.env` (also `.env.*`) that `.claude/settings.json` denies to the agent.

#15 is done (PR #48): D29 (amended once) and two modules.
- **`src/stammdaten/confidence.py`** is on the deterministic side. `column_confidence(target, header, rows)` is the share of the rows read whose cell passes the check `process_rows` applies to the target; an empty, error or absent cell fails. `TARGETS` holds the 10 fields plus `net_purchase_price.per`. For text fields, Confidence measures only how often the column is filled.
- **`src/stammdaten/propose.py`** is on the LLM side (`LLM_SIDE`).
  - `propose_mapping(store, llm, supplier, headers, rows)` returns the confirmed `SupplierMapping` with no call if one exists (rule 2). Otherwise it makes one call (prompt `column-mapping/1`, headers only) and returns one `MappingProposal(column, target, self_report, confidence)` per header in the source's order. `none` has no Confidence (`None`), and the self-report is logged and never used.
  - An answer that doesn't name every header exactly once is refused (`ProposalRefused`). Two columns may be proposed for one field. No `SupplierMapping` is saved.
  - `python -m stammdaten.propose` runs it on B's file under one batch and prints the proposals ranked by Confidence.
- **The key:** `load_key(env_file)` is in `llm.py`; `scripts/record_groq.py` imports it.

**The first real proposal for B** (28.10.2026, batch `20261028-125506-725a` in the author's `out/stammdaten.sqlite`): all 12 columns right. `Preismenge` → `net_purchase_price.per` (it was `none` in #14's recording), `EAN` → `gtin` at 90.5 % (362/400), `EAN Karton` and `Warengruppe` → `none`, self-report `low`. Every other column scored 95–100 %. 414 prompt and 614 completion tokens. That is one sample, not a measurement.

Plan session 8 is done (28.–29.10.2026; hours and any slip in the timelog). #16 is done (PR #49): D30 (amended twice) and `src/stammdaten/confirm.py`, on the deterministic side.
- **`python -m stammdaten confirm --supplier B --by <name>`** reads the Mapping Proposals of the Supplier's latest finished proposal batch (`logged_proposals`; `--proposals <batch>` names another) and makes no LLM call.
  - The prompts (`interact`, with `ask` and `say` injected) go line by line: the proposals ranked by Confidence (Enter accepts), a pick where two columns are left on one field, an entry for every field no column fills (`constant <value>` with `rule` or `lookup`, `same_as <field>`, `missing`), a summary, then only `y` confirms.
  - A Supplier that is already confirmed is refused before the first prompt (rule 7). The batch opens only after the `y`, so declining or ending the input writes nothing.
- **What a confirmation writes.** `build_mapping` turns the answers and entries into a `SupplierMapping`. `confirm` logs one `mapping_review` per proposal and one `mapping_field_set` per entry, stores the mapping as confirmed by `--by` at the store's clock, and logs `mapping_confirmation`. Everything is checked before anything is written.
- **`none` proposals:** their `mapping_review` carries Confidence `null`. #18 counts them outside the Confidence bands (D30), and `metrics.corrected_by_band` stays as it is.
- **`run --stored-mapping`** (`pipeline.run(mapping_file=None)`) takes the mapping confirmed in the store and refuses before reading if it is missing or unconfirmed. A's default command is unchanged. The run doesn't compare the headers it read with the mapping's headers; that is schema drift detection (weeks 3–4 item 2).
- `MappingProposal` and `NONE` moved into `mapping.py`, so `confirm.py` doesn't import the LLM side. `Store.batch_status` is new.
- **B end to end:** `tests/test_b_end_to_end.py` runs generate → `stammdaten.propose` (fake LLM) → `confirm` (scripted human) → `run --stored-mapping`. At #16 it gave exactly the 39 expected Rejections and 3,610/3,610 values against the generator's files, and a second round made no LLM call; #17 extended it (below).
- **On the author's real proposal** (batch `20261028-125506-725a`, on a scratch copy of `out/stammdaten.sqlite`): B was confirmed as version 1, and the run read 400, accepted 361, rejected 39, wrote 361, with the CSV's article numbers equal to the ground truth's. On 28.10.2026 the author confirmed B as version 1 in their own store (by `Marcos`) and ran it (batch `20261028-200627-3b31`, 361 records).
- A friendlier confirmation for owners who don't use a terminal is item 14 on the weeks 3–4 list.

#17 is done (PR #50): D31 (Value Review for repaired GTINs; amended once after review) and D27 amended.
- **The repair:** `repair_gtin` in `validate.py` pads a GTIN number cell back to 13 digits only if it holds a whole number of 12 digits or fewer and the padded value passes the check digit. A 13- or 14-digit number, a float (scientific notation) or a failing padding stays an `identifier.number_cell` Rejection. Part numbers are never repaired.
- **Held, not stored:** `process_rows` holds a row whose only problem is a repaired GTIN (`Result.held`, one `value_review_pending` event), so it isn't upserted and isn't exported. `normalise` and `run` count `held`; `run` prints the next command.
- **`python -m stammdaten review --supplier B --by <name>`** (`src/stammdaten/review.py`, deterministic) asks per held row of the Supplier's latest finished run: `a` accepts, `edit <GTIN>` takes another padding of the same digits (`value_review.is_padding`; never a typed identifier, rule 1), `r` rejects the row (`gtin.review_rejected`). Enter is no answer. Only `y` records; the batch opens after it. A later run of the Supplier that didn't finish is named (PR #50 review). A row that also fails another field is rejected for that field only, with no GTIN Rejection logged (D31 amendment; #18 counts it so).
- **Decisions** (`src/stammdaten/value_review.py`, table `value_reviews`) are stored once per supplier, article number, GTIN header and raw value, never edited, each with a `value_review` event. The next `run` applies them: no new item, GTIN kind `rule`. `FieldValue.raw` keeps the cell's number in the store and in provenance (new nullable `raw` column, added to an existing store on open).
- **B end to end** (`tests/test_b_end_to_end.py`): first run 400 read, 361 accepted, 34 rejected, 5 held (rows 7, 85, 132, 238, 302), 361 written; review accepts all 5; second run 366 accepted, 34 rejected, 0 held, 366 written, 3,660/3,660 values; a further round makes no LLM call and no review item and writes the same bytes. B's workbook and pin are unchanged.
- **A** on V0926 is unchanged: 30,907 read, 30,900 accepted, 7 rejected, 0 held.
- Confidence (D29) is unchanged: B's `EAN` stays at 362/400. GTINs stored as numbers, decided once per Supplier Mapping (JUNG), are item 15 on the weeks 3–4 list.

Plan session 9 (29.10.2026; hours and any slip in the timelog). #18 is done (PR #52): D32, the eval on A and B with the LLM step.
- **Two commands.** `python -m stammdaten.eval` (new `src/stammdaten/eval/__main__.py`, on the LLM side) hands the deterministic harness a proposer. `python -m stammdaten eval` runs the same eval with no LLM step.
- **Per Supplier, with the LLM step:** a proposal batch (pin, read, one call), then a scripted confirmation from the mapping file by `eval:<by>`, checked to give the file exactly before anything is written, then a run on the stored mapping. B's mapping truth is `src/stammdaten/suppliers/supplier_b.toml`, a copy of the author's confirmed version 1; a test holds its headers equal to the generator's.
- **Held rows,** with or without the LLM step: decided from the ground truth (`metrics.value_review_truth`: accept, another padding, or reject), recorded as `eval:<by>`, and the run repeated. Scored on the last run.
- **New metrics** in `metrics.py`: `corrections` (bands, with `none` apart), `rejection_match` (row, field, rule against `expected_rejections.csv`; reported, not gated), `value_review_truth`. `harness.mapping_reviews` counts only finished batches (D30). `results.json` records each call's model, prompt version, request ID and tokens.
- **The first real eval** (29.10.2026, commit `13a618e`, `out/eval/20261029-143402/`, results in `docs/eval-baseline.md`) passed: identifiers 31/31 and 366/366; B's mapping 12/12, Rejections 34/34, 5/400 rows held, all 5 repairs right; A's mapping **15/21**, with 5 of the 12 proposals in the top Confidence band wrong (both translated names → `name`, `Preiseinheit`, `VPE` → `unit`, the customs tariff number → `manufacturer_part_number`). For text fields Confidence measures only how often a column is filled (D29). One call per Supplier is one sample, not a measurement.

Plan session 10 (29.10.2026; hours in the timelog). #19 is the results report, `docs/results.md`. It covers what was built, A's and B's eval numbers against the baseline, the limits (only B's planted mess is measured, with dates, formulas, a header block and gram weights unplanted, D27; price measured on B only, D16), and the Definition of Done item by item. Every DoD requirement is met. The audit log is met in its thin D7 version, with no report an owner can read (weeks 3–4 item 6). Neither nice-to-have is done (real Wawi import, demo walkthrough).

The hour-20 review is done (01.–02.11.2026, held early at 15.5 h, sittings not timed; summary in the timelog). D33: no cut, no extension. Weeks 3–4 keep 20 plan hours (D2), and the box still ends at 40 logged hours or the calendar end date (D18). The order for weeks 3–4, which replaces the priority order of the "Plan" list:
1. The real Ameise import, with a 2-session box.
2. Kaiser as a third Supplier.
3. Repeated proposals by header order after a seed check, 5 per Supplier.
4. Schema drift detection.
5. The owner log report, with two provenance fixes.
6. A demo walkthrough.
- An update of the results report is reserved and taken last.
- Deferred past the box: rollback, JUNG, threshold calibration, and a prompt version with sample values.
- *Since 16.11.2026:* D36 replaces this order, the reservation and "no extension" (see "End of box" below).
- **D34** applies to every Supplier: a repeated header gets its column letter appended (`Palette Menge [Z]`), and the Exporter converts `g`/`kg` weights to kg and `ST` to `Stk`.
- **D35** holds Kaiser's rules. Manufacturer and manufacturer part number are missing; the 24 rows with a duplicated article number and the 2 `auf Anfrage` rows are Rejections. The forecast on the reference copy is 5,149 of 5,175 rows accepted.

Weeks 3–4, first sitting (10.11.2026; hours and slip in the timelog). #56 is done (PR #72): the real Ameise import of Supplier A.
- **The defect:** the Lieferadresse error from the spike came from the country stored by name as `Germany` (Wawi's country table has `DE` as `Deutschland`). The company and the default warehouse were both changed to `Deutschland`. The warehouse alone didn't fix it, and the company alone wasn't tested.
- **The setup:** Wawi also needs a category: `Import WAGO` is the default in the Ameise template `stammdaten-wago`. Ameise connects as the SQL login `ameise_test`, since the `sa` password is unknown.
- **The import:** 30,890 imported and 10 updated. Wawi holds 30,900 of A's articles, every field stored as written, except 676 empty weights stored as 0 and 21 names cut to 255 characters.
- **Where it's written up:** `docs/ameise-format.md` (*Wawi setup for the import*, source `[Import]`) and the D19/D23 amendments of 10.11.2026. D23's amendment lists what the import confirmed and broke: `Stk` was not Wawi's default unit, and the import created it.
- **Reading Wawi's database:** read-only queries work with `sqlcmd -S "localhost\JTLWAWI" -E -C -d eazybusiness`. sqlcmd cuts columns at 256 characters unless `-y 8000`, so compare text as hex. The agent's `sqlcmd` calls are blocked by the auto-mode classifier, so the author runs them with `!`.

Weeks 3–4, second sitting (11.11.2026). #57 is done (PR #74), so the import item is closed: #56 and #57 took 2.25 h of their 4.0 h box.
- **Long names (D23 amendment of 11.11.2026):** an `Artikelname` over 255 characters is written in full, and the row is exported. The Exporter logs one `export_warning` per such row (`name.cut_at_255`, with the length), and the `export` stage event counts them (`name_cut`). Length is counted in code points. `cName` is `nvarchar(255)`; how Ameise counts its 255 is UNCONFIRMED. The `Stk` premise is corrected in the same amendment, and the units rule is unchanged.
- **Tests:** golden row `100-6A` (256 characters, typed by hand). A local-only test anchors V0926's 21 names and 676 weights on Ameise's own warnings log.
- **Second import:** a byte-identical CSV, imported with *Nur importieren/aktualisieren, wenn … geändert* on `Nein`, gave 0 imported and 30,900 updated (`ameise_importvorgang`). Wawi still holds 30,900 articles. Written up in `docs/ameise-format.md` (*Import behaviour*). No open UNCONFIRMED mark was settled, because A has no empty price, no leading-zero GTIN, no other unit and no other currency.

Weeks 3–4, third sitting (11.11.2026). #58 is done (PR #76), in 0.5 h against its half session.
- **Repeated headers (D34, D21 amendment of 11.11.2026):** `read_xlsx` gives every occurrence of a repeated header its column letter (`Palette Menge [Z]`, `Palette Menge [BE]`). A header that appears once is unchanged.
- **The `read` event** holds the renamed headers and always has a `renamed` list (header, original, column), empty for A and B. Events logged before #58 have no `renamed` key; the log report (#67) reads a missing key as empty.
- **Refused:** a renamed header equal to another header, and a whitespace-only header that repeats. Renamed, it would pass the mapping's `_named` check (`  [B]`); this came from the PR #76 review. A single blank header is read and refused at confirmation, as before. A sheet with no header row is refused, and the message names the file and sheet.
- **Downstream:** proposals, confirmation, the run and the eval take headers as read, unchanged. No test yet takes a bracketed header through propose, confirm and the run; Kaiser's eval (#62) is the first.
- **Kaiser anchor:** the reference copy read with the new reader against the raw sheet XML: 57 headers, 5,175 rows, repeats at Z and BE, `renamed` equal. A and B read as before (968 tests with V0926 and B present).

Weeks 3–4, fourth sitting (11.11.2026). #59 is done (PR #78), in 0.5 h against its half session.
- **Weights (D34, D23 amendment of 11.11.2026):** the Exporter writes weights in kg through `WEIGHT_UNITS` in `ameise.py`, with `kg` × 1 and `g` × 0.001. The unit is matched case-insensitively, ASCII only, so the Kelvin sign + `g` is refused.
  - The conversion moves the decimal point, so it is exact and never rounded. A gram weight keeps normalisation's 3 decimals and is written with 6 (`12.500` g → `0,012500`), trailing zeros kept.
  - Any other spelling, or no unit under a weight, stays a `weight.unit` Rejection at export. Nothing new is logged per row.
  - Whether Wawi stores all 6 decimals is UNCONFIRMED (`docs/ameise-format.md`); Kaiser's import would be the first test.
- **Sales units:** `UNITS` gains `ST` → `Stk` and stays exact (`st` is written as it stands and counted). The record keeps the source's values.
- **Golden rows** typed by hand: `100-9A` (`g`), `100-9B` (`KG`, `ST`), `100-9C` (`G`); `100-9D` (`lb`) is rejected.
- **Anchors:**
  - A on V0926 writes a CSV byte-identical to the 11.11 import's.
  - Kaiser in a scratch store, under a mapping from D35's rules: 5,149 written, 0 Rejections at export, 36 empty-weight warnings, which is D35's expectation (D35 note). All written weights equal the raw sheet XML's.
  - 994 tests, with V0926 and B present.
- **Open for #62:** D35 doesn't rule which column fills Kaiser's `name`. The scratch anchor used `Pro Name`, which affects only `name.missing`.

Weeks 3–4, fifth sitting (11.11.2026). #70 is done (PR #81), in 0.5 h against its half session.
- **D16 amendment of 11.11.2026:** test-suite integrity is a requirement in its own right. Every test written is collected and run, and CI shows which tests it doesn't run.
- **The replaced test:** since #16, `test_confirm.py`'s `build_mapping` test was replaced by the later prompt test of the same name and never ran. It is now `test_build_mapping_keeps_same_as_and_missing`, and it passed as it stood (994 → 995 tests).
- **Safeguards:**
  - CI runs `ruff check src tests scripts` (F811 only, `ruff==0.12.0` pinned in the `dev` extra, `[tool.ruff.lint]` in `pyproject.toml`) before pytest. No F811 ignore exists. A throwaway branch showed the step failing CI with pytest skipped.
  - A fixture shared between test files lives in `tests/conftest.py` (`store` for now) and is never imported from another test file. `Ticker` stays importable from `test_store.py`.
  - pytest runs with `-rsx` (every skip and xfail reason printed, locally and in CI) and `xfail_strict = true`.
- **Tests that depend on where they run** (listed by name in the amendment): four need V0926 in `input/` (CI skips them), one needs a git checkout and git on PATH, and the two hook tests in `test_check_data_files.py` need git, `/bin/sh` and `python` on PATH. CI: 991 passed, 4 skipped.

Weeks 3–4, sixth sitting (11.11.2026). #71 is done (PR #83), in 0.5 h against its half session.
- **The defect:** the review command and the eval's two scripted steps already closed their batch as `failed`, but each one left behind the writes it had made before the failure.
  - A failed review left its earlier decisions stored. The next `run` applied them, `review` no longer offered them, and `record` refused them as already decided.
  - A confirmation that failed at its `mapping_confirmation` event left a **confirmed** mapping under the failed batch. `run --stored-mapping` and `propose_mapping` used it, and `refuse_if_confirmed` refused a new confirmation.
- **The fix (D30 and D31 amendments of 11.11.2026):**
  - `Store._atomic()` is now the public `Store.atomic()`. Its savepoints nest.
  - `review.record()` writes all its decisions and their events in one transaction.
  - `confirm()` writes the mapping, its confirmation and the `mapping_confirmation` event in one transaction. Its `mapping_review` and `mapping_field_set` events still stay in the `failed` batch, as D30 rules.
  - The catch clauses are unchanged. A `ValueError` refuses a step; any other exception, e.g. from sqlite, still stops the whole command (ruled by the author).
- **Tests:** each test makes a later write fail with a `ValueError`.
  - Review CLI: the command returns 1, the batch is `failed`, and no decision is stored.
  - Eval confirmation and decision steps: B is refused and stores nothing, and WAGO still runs and passes.
  - 8 tests, one per connection mode, for `record()` and `confirm()`.
  - Each test fails when its `failed` close is removed (checked by hand).
  - 1,006 tests pass with V0926 and B present.
- **Left as is:** `mapping.store_confirmed_file`, used by `run` with a mapping file, still saves and confirms in two writes. The worst a failure leaves is an unconfirmed version, which the next run confirms.

Weeks 3–4, seventh sitting (12.11.2026). #60 is done (PR #85), in 0.5 h against its half session.
- **`python scripts/fetch_kaiser.py`** (README setup step 5) downloads `PD_Excel_DE-Kaiser-Preisdaten_20260701.zip` from the URL in `docs/sources.md`. It uses two pins:
  - The ZIP's SHA-256 (`be22354f…`) pins the download. The ZIP is opened only after it matches.
  - Every `__MACOSX/` entry is skipped, and exactly one entry, `Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx`, is required. Its bytes are written to a name the script fixes.
  - The XLSX's SHA-256 (`719cad9a…`) is checked, and only then is the file placed in `input/`. The ZIP is not kept. On any mismatch nothing is placed.
- **`--from`** takes the ZIP or the XLSX, recognised by its pinned name.
  - Every argument is checked first: an unknown option, `--from` twice, an empty or missing path, or another name is refused (PR #85 review).
  - A matching XLSX already in `input/` is kept, and `--from` is not read. A mismatching one is moved aside to `….mismatch.xlsx`, as for V0926.
- **The run's pin** is `src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml`. `checked_by` and `checked_on` are empty until #61. Tests hold the XLSX pin equal in the script, the `.source.toml` and the Kaiser rows of `identifier_literals.toml` (typed in uppercase, compared in lowercase), and the URL equal to `docs/sources.md`.
- **Anchor:** the served ZIP (Last-Modified 03.08.2026) holds the XLSX and one `__MACOSX/._` entry. The XLSX inside it equals the reference copy D35 was set on.
- **Tests:** `tests/test_fetch_kaiser.py`, 36 tests with no network. 24 deliberate breaks, all caught. 1,042 tests pass with V0926, B and Kaiser present.
- **Left as is:** `fetch_v0926.py` has the same argument gaps (a chore if wanted). A second mismatching file overwrites `.mismatch.xlsx` in both scripts.

Weeks 3–4, eighth sitting (13.11.2026). #61 is done (PR #87), in 1.25 h against its 1 session.
- **Kaiser's ground truth:** `src/stammdaten/eval/ground_truth/kaiser_2026-07-01.csv`, exactly 30 rows that the author picked in Excel and copied from the pinned file under D35. `checked_by` and `checked_on` are now filled in its `.source.toml`.
  - Manufacturer and manufacturer part number are empty, the unit is `ST`, and the weight unit is `G` or `KG`. Weights have exactly 3 decimals in the source's unit.
  - The columns follow the sheet's order (A, E, M, AB, AC), so a row's visible cells copy in one go. The eval reads columns by name.
  - None of D35's 26 rejected rows is in it.
- **Lessons from A (#5) applied:** values were copied, not typed (every Kaiser cell needed is text). The menus are in English, since the author's Excel is English. A committed format check replaced the throwaway script, and row criteria use filters only. The README's Kaiser section has the copy steps and 8 criteria.
- **`tests/test_ground_truth_files.py`** checks every ground-truth CSV against its Supplier's rules (D20, D35) and names the line and rule of each problem. It computes the GTIN check digit itself, not through `validate.py`. A's CSV passed it unchanged.
  - The local-only test `test_kaiser_rows_avoid_the_rows_d35_rejects` checks only the choice of rows: each article number is on exactly one row of the file, and that row's `Preis` is a number. It never reports a value from the file.
  - D16's list of tests that depend on where they run now has five that CI skips (four for V0926, one for Kaiser).
- **What the file doesn't hold:** no weight without a decimal point, and none with more than 2 decimals. So Kaiser's ground truth doesn't exercise rounding half up; A's does.
- **First check on the 30 rows:** one `auf Anfrage` row, 26 unpadded weights and no final newline. The author fixed all of them.
- **Tests:** 1,081 pass locally with V0926, B and Kaiser present. CI: 1,076 passed, 5 skipped.
- **Review:** 3 nits left as is (a float article number would read as "not in the file"; the workbook is not closed; the pin is read at import).

Weeks 3–4, ninth sitting (13.11.2026). #62 is done (PR #89), in 1.5 h against its 1 session. Kaiser runs end to end and the eval scores it next to A and B.
- **The adapter (D28 amendment of 13.11.2026):**
  - **What went wrong:** Kaiser's first proposal (57 headers, batch `20261113-145853-c5cf`) was cut at exactly 2,048 completion tokens, which is taken to be Groq's default (UNCONFIRMED in its docs). It came back as a 200 whose JSON still fit the schema and was logged as `valid`. `propose` refused it because 3 headers were missing.
  - **The fix:** every call now sends `max_completion_tokens` 8,192 (`MAX_COMPLETION_TOKENS` in `llm.py`; the `empty` recording still asks for 16). A 200 with `finish_reason` `length` is refused as `LLMEmpty`, cause `length`, even when its JSON fits.
  - **Usage on failures:** every failed 200 logs the usage its response carried, and only Groq's error bodies log `null` (PR #89 review).
  - **Recordings:** all five were re-recorded by the author. Under the limit, the old schema-violation prompt was answered in the schema's shape on every try, so `VIOLATION_MESSAGES` now forbids that shape outright. The harness test reads the recording's request ID and usage instead of literals.
- **Kaiser's mapping:**
  - **The author's proposal** (batch `20261113-160008-d4bd`, 1,950 completion tokens) was all 57 right. The author confirmed it as version 1 with no correction (batch `20261113-160443-d321`).
  - **The run** `20261113-160628-729d` gave D35's forecast: 5,175 read, 5,149 accepted, 26 rejected (24 `identifier.duplicate`, 2 `price.unreadable`), 0 held, 0 rejected at export, 36 `weight.empty_becomes_zero` warnings.
  - **D35 note:** `name` is filled from `Pro Name`, and `Zusatz 1` and `Zusatz 2` feed no field (a mapping can't join columns). The Rejections are checked by count in a local-only test, and the eval reports them as not measured.
- **The eval:**
  - **Kaiser's entry:** `src/stammdaten/suppliers/kaiser_2026-07-01.toml` is the mapping truth, a copy of the author's version 1 with the headers copied by script. It is checked against the stored mapping, the proposal's `read` event and a fresh read. `harness.SUPPLIERS` now holds WAGO, B and Kaiser, with no `expected_rejections` for Kaiser.
  - **Tests:** 6 Kaiser tests in `test_eval_harness.py`, of which 3 are local-only. The forecast test takes `Palette Menge [Z]`/`[BE]` through propose, confirm and run, which closes the PR #76 follow-up. D16 now lists eight tests that CI skips.
- **The first real eval with Kaiser** (commit `2bc767f`, `out/eval/20261113-173224`, in `docs/eval-baseline.md`) passed:
  - Identifiers 31/31, 366/366 and 30/30.
  - Kaiser's mapping 57/57, identical to the author's proposal.
  - B unchanged.
  - A's mapping 14/21, against 15/21 on 29.10. Five wrong proposals repeat, one is now right, and two are newly wrong (`Listenpreis pro Preiseinheit` → `net_purchase_price.per`, `Kupfergewicht` → `weight`). These are two samples under different requests (the limit), not a trend.
- **Tests:** 1,099 pass locally with V0926, B and Kaiser present. CI: 1,091 passed, 8 skipped.
- **Line endings:** every text file is LF, and nothing normalises a CRLF on commit (no `.gitattributes` rule, `core.autocrlf` false). Python's `write_text` on Windows writes CRLF. In this shell `grep -c $'\r'` miscounts, so count `b"\r\n"` in bytes.

End of box (16.11.2026, D36). The box ended on its calendar end date, held outside the repository, with 23.0 h logged of 40 h. One extension runs until 40 logged hours in total or one week after that end date, whichever comes first, and there is no second one. Only the calendar end moves: D2's 40 h cap is unchanged. D36 replaces D33's order, its reservation for the results report and its "no extension". `docs/results.md` stays as written at plan session 10, with a pointer note at its top.

Extension, first sitting (16.11.2026). #66 is done (PR #94), in 0.5 h against its half session. Both provenance gaps the hour-20 review found are closed (D24 and D31 amendments of 16.11.2026).
- **Accepted keys:** a new table, `accepted_records` (batch, Supplier, supplier article number).
  - `Store.upsert` writes the key in the same savepoint as the record's fields, even when no field changed.
  - `Store.accepted_keys(batch_id, supplier)` returns the keys in order. A batch from before #66 returns `None` (not recorded): its `normalise` events count more accepted rows than are stored. A batch that accepted nothing returns `[]`.
  - The run exports from the stored list, not its own set. A store gains the table on open.
- **Price cells:** every accepted price's `raw` is a `PriceCells(price, per, per_column)` (`record.py`). It is stored as JSON `{"price", "per", "per_column"}`, so a number cell stays apart from a text cell.
  - `per` and `per_column` are both `null` when the mapping has no Preiseinheit column. The price cell's own column and row are its `source`.
  - Only `net_purchase_price` holds `PriceCells`. A repaired GTIN keeps its single cell (D31), and a field copied from the price with `same_as` takes no cells along.
- **The one-time rewrite (ruled):** a price stored before #66 has no `raw`, so the first run after #66 stores every price again, with the same value and its cells, under its own batch. On a scratch copy of the author's store, A's first run wrote 30,900 such `upsert` provenance records, and the second wrote none. The author's own `out/stammdaten.sqlite` has not run since #66, so its first run per Supplier will do this. **#67 must show such an update as cells recorded, not as a price change.**
- **Anchors:**
  - The eval with no LLM step, run before and after, gave byte-identical CSVs for A, B and Kaiser.
  - Stored keys equal the `normalise` counts (`sqlite3` CLI) and the CSVs' article numbers.
  - Every stored price has its cells. A sample of 50 per Supplier equals the raw sheet XML.
  - 1,130 tests pass locally with V0926, B and Kaiser present. CI: 1,122 passed, 8 skipped.
- **Review** (standard): sound. Two nits were left as is: `stage_events` has no index on `batch_id`, and a price set `same_as gtin` now fails with a `TypeError` message as well (it already failed on the type check).

Extension, second sitting (16.11.2026). #67 is done (PR #96), in 0.75 h against its 1 session. The log report exists (D37, D15 amendment of 16.11.2026).
- **`python -m stammdaten report --supplier <S> [--batch <id>] [--article <nr>] [--out <file>]`** (`src/stammdaten/report.py`, deterministic, read-only). It renders German Markdown from the log only. Without `--batch` it takes the Supplier's latest finished run, a batch with a `normalise` event for it, as `review` does. `--out` writes UTF-8 with LF.
  - **The run section:** who started it and when, the file and its SHA-256 against the pin, the mapping version and who confirmed it, the counts, and Rejections and export warnings by rule. The CSV is named only if the export check passed.
  - **The `Netto-EK` chain:** value, file, sheet, cell, the price and Preiseinheit cells, Field Kind, the run that wrote the value and what the write did (`new`, `changed`, `cells_recorded`, `rewritten`), and the mapping. A confirmed proposal adds the model, prompt, each column's Confidence (rounded down) and kept or corrected.
  - **Article status:** `exported`, `rejected_at_export`, `export_refused`, `not_exported`, `held`, `not_accepted`, or `not_recorded` (a run before #66).
- **Rebuilt as of the run:** `Store.field_write(..., as_of=batch)` takes the last provenance write by that run or one started before it, ordered by `started_at`, with rowid as the tiebreak (PR #96 review: `VACUUM` may renumber rowids). New `Store.batch`, and `stage_events(batch_id=, stage=)` filters.
- **Said as not logged:** the rule and code version behind a value, the CSV's cell text, which Rejection hit an article the run didn't accept (`reject` names the row), a pre-#66 run's accepted keys and cells, and a pre-#17 run's held count.
- **German terms** (D15 amendment): Lieferant, Lauf, (Lieferanten-)Zuordnung, Zuordnungsvorschlag, Konfidenz, Werteprüfung, abgelehnt. Dates show as `28.10.2026, 20:05 UTC`. Code, logs, CLI messages, rule and field names stay English.
- **Anchor:** a scratch copy of the author's store, with B article `22/2K` reported before and after one run on the new code. Every link equals the `sqlite3` CLI and the raw sheet XML. The anchor found 2 defects, both fixed: B's 28.10 run has no `held`, and Kaiser's `Preis` Confidence 0.99961 showed as 100,0 %.
- **Review** (standard): 1 blocking finding, a refused export check reported as a written CSV, and 2 non-blocking (rowid order, tracebacks). All fixed in 79b886a. Nit left as is: a price's `export_warning` isn't named in the chain.
- **Tests:** 44 in `tests/test_report.py`. 1,177 pass locally with V0926, B and Kaiser present.

**Next:** the extension (D36). Its scope is the demo walkthrough and its blocking chain, taken in this order:
- **#68 the demo walkthrough is next**, about 0.5 session. #66 and #67 are done. #68 keeps its closed links to #56 and #57. Its acceptance criteria:
  - it states the import outcome as recorded (#56, #57: `docs/ameise-format.md`, D19 and D23 amendments);
  - it never claims a run can be undone (rollback deferred, D33);
  - it calls the price the price from the price list, never what the buyer pays (D20, D35).
- **For the walkthrough's trail:** the author's `out/stammdaten.sqlite` has not run since #66. Its first run per Supplier rewrites every price once with its cells (`cells_recorded`), and only runs from then on give `exported` and the price cells in the report. Earlier runs report `not_recorded` and cells "nicht erfasst".
- **What's left:** 15.75 h of the 40 h cap (24.25 h logged), and the calendar end is one week after 16.11.2026.
- At the end, whatever runs is the demo.
- **Deferred, not dropped:** #63, #64, #65 and #69 carry the `deferred` label instead of `ready-for-agent`. Don't take them. Notes for #63 when it comes back:
  - Its "request bytes unchanged at seed 14" now includes `max_completion_tokens` 8,192.
  - Nothing has yet measured whether one request sent twice gives the same answer. A's two samples (29.10, 13.11) differed, but under different requests. How #63's pair of calls separates a seed effect from that variation is open.
- Done before the extension: #70, #71 and #58–#62 (D33 as amended on 11.11.2026).

No review fires in the extension: neither the hour-30 review nor the 2 h slip trigger applies (D36). The end-of-extension outcome replaces both, and the 40 h cap still binds.

**For reference:**
- **V0926 through the run:** 30,907 rows read, 30,900 accepted, 7 rejected (`name.missing`: empty `Bezeichung deutsch`), 30,900 written, 0 rejected at export, 676 `export_warning` events for an empty weight. None of the 7 rejected rows is in A's ground truth. One run takes about 75 s.
- **The log.** Stage events in run order: `hash_check` (file, SHA-256, expected, match; a second one with `match: false` if the bytes read differ from the pin), `read` (file, SHA-256, sheet, headers, rows), `mapping` (version, who confirmed it, when), `reject` (file, sheet, row, field, rule, column, raw value), `value_review_pending` (file, sheet, row, supplier, article number, header, column, raw value, proposed GTIN), `normalise` (rows, accepted, rejected, held), `export_reject`, `export_warning`, `export` (file, SHA-256, counts; it names the `.tmp` file), `export_check` (final file, problems), `run` (read, accepted, rejected, held, written, rejected at export). Outside a run, `llm_call` (model, prompt version, request SHA-256, outcome, status, cause, finish reason, request ID, token usage; never the key, prompt or response text), `mapping_proposal` (supplier, prompt version, column, field, Confidence, self-report) and `mapping_proposal_refused` (unknown columns counted, never named; missing and repeated headers by name). A confirmation logs `mapping_review` (supplier, proposal batch, prompt version, column, proposed and chosen field, Confidence, corrected), `mapping_field_set` (field, entry) and `mapping_confirmation` (version, who confirmed it, when, proposal batch). A Value Review logs one `value_review` per decision (supplier, article number, column header, raw value, proposed GTIN, decision, value, who decided, when, the run that held it). The log report, `python -m stammdaten report` (#67, D37), reads these.
- **Known limits.** The reader's (D21): a formula with no cached result reads as empty; one date or stray cell refuses the whole file. A renamed header names a position, so a column inserted before it renames it (D34; schema drift detection, #65). D27 keeps them: B plants no dates, formulas or header block, and no gram weights, and the results report names all four as unplanted. A run that accepts 0 rows writes a header-only CSV that replaces an earlier one (PR #33 review, left as is). Output piped on Windows (e.g. through `!`) shows `Währung` as `W�hrung`: the console encoding, not the data.

This machine has a JTL-Wawi 2.1.3 test instance (company database `eazybusiness`). It holds synthetic data and, since #56, the 30,900 articles of A's public price list; no client data. Its Windows services, found on automatic start, were set to manual start by the author on 10.11.2026 (not re-checked since): the two JTL.MessageBroker (EventBus) services, JTL-ServiceBridge, SQL Server (JTLWAWI) and its CEIP telemetry service. Start SQL Server (JTLWAWI) before opening Wawi or Ameise. A reference copy of V0926 is kept outside the clone, at `C:\Users\Work\Documents\stammdaten-reference\` (README setup step 3); `python scripts/fetch_v0926.py --from <that path>\EURO-Preisliste-202620-V0926.xlsx` loads it if WAGO's download changes or disappears. The same folder holds the JUNG and Kaiser files the test literals were typed from; their SHA-256 values are in `tests/fixtures/identifier_literals.toml`. `python scripts/fetch_kaiser.py --from <that path>\Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx` loads Kaiser's copy. The folder doesn't hold Kaiser's ZIP yet; README step 3 suggests keeping one.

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
| 2 Ameise validation depth | Settled: documented format (D19), then a real import of A on 10.11.2026 (#56, D19 and D23 amendments). |
| 3 Mapping proposals | Settled: LLM proposes every column, value-based check (D13). |
| 4 Confidence | Settled: value-based evidence (D12). |
| 5 Review step | Settled: CLI (D15). |
| 6, 7 Storage, models | Settled: SQLite, Groq behind a thin interface (D14); `openai/gpt-oss-20b` pinned, a larger model compared on the eval later (D28). |
| 8 Sample data | Settled: WAGO as A, synthetic B (D9); sources in `docs/sources.md`. |
| 9 PDF | Out of the 4-week box (D5). |
| 10, 11, 12 Matching, stale data, agent frameworks | Out of the 4-week box (D6). |
| 13, 14 Repo layout, language | Settled: `eval/` as its own module, English (D15). |

## Working rules

- **No client data, ever (D17).** Client work runs in a separate clone. Nothing from a client file — value, header, sheet or supplier name — enters code, tests, commits, issues or docs here.
- **Prospect and client name check.** Run `bash ../.config/name-check/check.sh` from the repo root; the script and its name list live outside the clone. Never read the list aloud, copy it, or put anything from it in the repo or on GitHub. Report the counts it prints. A source can be called clean only if the last line is `PASS`. On `FAIL`, name the source with hits and stop.
- **No manufacturer file, and no excerpt of one, is committed (D9, D16).** Fetched files go in `input/`, run output in `out/`; both are gitignored. Only the values D16 lists under "Committed data" are committed.
- **Tests (D16):** strict TDD on the critical path — a bug there could change a value in the Ameise CSV, a log record or an eval number. LLM output quality is measured in `eval/`, never tested.
- **Ground truth for A (D18):** the author types every value from V0926; the agent supplies an empty template and selection criteria, never a row or a value.
- **Branches and PRs:** no commits straight to `main`. Each piece of work gets a branch off `main` named `type/N-short-slug`, where type is `issue`, `fix` or `chore` and N is the issue number when there is one (e.g. `issue/2-repo-skeleton`). Docs that belong to the work, such as a decision amendment, go on the same branch as their own commit; a standalone doc edit gets its own `chore/` branch. The agent reviews the PR (`/review-pr`) and fixes findings with the owner's OK; the owner merges, with a merge commit. If anything about this is unclear, ask instead of assuming.
- **Timelog (D18):** one row per sitting in `docs/timelog.md`. Review at every 10 logged hours, or once slip reaches 2 h; neither applies in the extension (D36). Decisions from a review go into `docs/decisions.md`.

## MS-61 session log
When Marcos asks for the MS-61 comment, follow `docs/session-log.md`. Draft only; never post to Linear.
