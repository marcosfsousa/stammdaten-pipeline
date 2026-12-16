# Decisions

Format: date, decision, alternatives, reason. Settled in the scoping session of 07.10.2026 unless noted otherwise. Numbers in brackets refer to the spec's open questions.

## 07.10.2026: Scoping session 1

### Purpose and timebox

**D1. Purpose: a portfolio piece that could later become a client PoC.**
Alternatives: sales demo, learning project, groundwork for a pilot.
Reason: JTL is the first output format because it's worth learning, not because the project is tied to it. The format-neutral Article Record plus Exporters keeps other targets open.

**D2. Fixed appetite, not an estimate.**
Alternative: estimate the scope and add it up.
Reason: there are too many unknowns for a meaningful estimate, and solo projects grow without a fixed length.
- Capacity: 10 h/week, about 2 h/day.
- MVP: 2 weeks = 20 h.
- Hard cap: 4 weeks = 40 h. Weeks 3–4 are for polish and robustness only, not new features.
- *Amended 08.10.2026:* the plan is confirmed. See D18 and "Plan" below.

**D3. Definition of done.**
- Required: an end-to-end pipeline on at least one Supplier producing an Ameise CSV, eval numbers, a written results report, and a minimal audit log and review step.
- Nice-to-have: a real JTL-Wawi import, a demo walkthrough.
- *Note of 16.11.2026:* D36 makes the walkthrough the extension's goal; the DoD is unchanged.

### Scope

**D4. The Ameise validation spike [OQ2] is the first task. One 2 h session, hard stop.**
Alternative: a half-day spike.
Reason: half a day is 20 % of the MVP budget. If JTL-Wawi doesn't run with a test database by the end of the session, fall back to the documented format and record that. Proof via a real import moves to weeks 3–4.

**D5. PDF [OQ9] is out of the 4-week box.** It is the first candidate for a follow-up box.

**D6. Also out of the 4-week box:** matching without a shared identifier [OQ10], stale or discontinued data [OQ11], agent-framework adapters [OQ12], and a web-based review UI. Stages stay plain functions with logged inputs and outputs.

**D7. Hard rules in the MVP:**
- Fully: rules 1, 2, 3, 4, 7 and 8.
- Thin version of rule 5: a batch ID tags every write, but there is no rollback command yet.
- Thin version of rule 6: structured log records written by code, no report.
- Weeks 3–4: a rollback command, schema drift detection, and a log report an owner can read.

**D8. Article Record [OQ1] has about 8 fields:**
- supplier article number
- manufacturer part number (HAN)
- GTIN
- manufacturer
- name
- net purchase price + currency
- unit
- weight

Every field carries the rule-8 metadata. Not in the MVP: descriptions, categories, images, variants. Ameise column names are mapped after the spike.
- *Amended 20.10.2026 (#3):* weight is stored with a separate `weight_unit` field, so the record has 10 fields: price and currency are two, and weight and weight unit are two. Reason: fixing kg in the record would be a normalisation decision taken before the reader exists. Converting to the unit a target format needs is the Exporter's job.

### Data and evaluation

**D9. Two Suppliers in the MVP: real A and synthetic B [OQ8].**
Alternatives: one Supplier; three Suppliers.
Reason: B is the "unknown supplier" case that gives the LLM step meaning.
- **A = WAGO price list:** public XLSX, one header row, consistent part-number format. Hand-coded baseline and proof of the export path. About 30 hand-checked articles as ground truth.
- **B = synthetic, generated from a seed by a script, not by an LLM:** keeps the generator's habits out of the model under test. The ground truth is exact and free, and there is no copyright question. The planted mess is modelled on the real Kaiser and JUNG files: mixed part-number formats (dots, slashes, spaces), EANs stored as numbers, some in scientific notation, a few wrong check digits, decimal-comma prices, pack units, gaps. No EAN-8, because none of the real files contains one. GTINs come from the GS1 restricted-circulation prefix (2…).
- Caveat for the write-up: the eval measures only the mess that was planted.
- Manufacturer files are fetched by a script and stay out of the repo.
- *Amended 08.10.2026:* this holds for files, with no exception. No full manufacturer file, and no excerpt of one, is ever committed. Individual values are committed under D16: the WAGO fixture's identifiers, A's ground-truth fields taken from V0926, and the Kaiser and JUNG test literals.
  - *Amended 02.11.2026 (D35), ruled by the author:* Kaiser's ground-truth fields, taken from its price list, are committed on A's terms (D16): identifiers, manufacturer, unit and weight; no price and no name.

**D10. Human-in-the-loop sits at the Mapping Confirmation, once per Supplier.**
- Invalid leads to Rejection; uncertain leads to Value Review.
- In the MVP, Value Review exists only for identifiers repaired by a rule. It becomes important with PDF.

**D11. Repairing identifiers (applies rule 1):**
- Lost leading zeros in a GTIN may be restored as "derived by a rule". The raw value is kept in provenance and the row goes to Value Review. The check digit can't confirm the padding, because leading zeros never change it.
- A GTIN in scientific notation leads to Rejection.
- Part numbers are always taken verbatim, with no normalisation of separators. Format checks are per Supplier Mapping.

**D12. Confidence [OQ4] = value-based evidence.**
- The model's self-report is logged but not used.
- In the MVP, Confidence ranks proposals and doesn't gate anything, since rule 7 requires a confirmation for every new Supplier.
- Metric: share of Mapping Proposals corrected by the human, per Confidence band.
- Agreement across two runs is optional for weeks 3–4.

**D13. Mapping proposals [OQ3]: the LLM proposes every column, and a value-based check verifies it.**
Alternative: a synonym table first, with the LLM only for unknown columns.
Reason: a table built from A would solve A trivially and muddy the eval.

### Technology and repo

**D14. Stack [OQ6, OQ7]:** Python, SQLite, one hosted model via Groq behind a thin interface.
- Pinned model ID, temperature 0, JSON-schema output.
- Model ID and prompt version are logged per call.
- Side benefit: Groq serves open-weight models, so "same model, run locally" is a cheap privacy story later.

**D15. Repo [OQ13, OQ14]:**
- One package, with `eval/` as a first-class module next to the pipeline, not under `tests/`.
- Code, docs, logs and CLI in English. German only where JTL requires it and in source data.
  - *Amended 16.11.2026 (#67), ruled by the author:* the log report's text is German, because its reader is a German-speaking owner first. Only the text the report renders is German. Code, docs, logs, the CLI's help and messages, rule names and field names stay English. The report uses these German terms for the glossary's (`CONTEXT.md`): Lieferant (Supplier), Lauf (run, one Batch), Lieferanten-Zuordnung or Zuordnung (Supplier Mapping), Zuordnungsvorschlag (Mapping Proposal), Konfidenz (Confidence), Werteprüfung (Value Review), abgelehnt (Rejection). The glossary's "avoid Lieferant" holds for English text.
    - Alternative: English, as D15 says.
    - Reason: the owner the issue names reads German, and the export's own column names (`Netto-EK`) are already German.
- Review step: CLI [OQ5].

## 08.10.2026: Scoping session 2

### Testing and data

**D16. Test policy.**

**Boundary:** tests prove the code obeys the rules; `eval/` measures how good its output is. LLM output quality is never a test. Rule compliance is never left to the eval alone.

**Strict TDD on the critical path; everything else is written directly.**
Alternatives: TDD only on code that earns a test; TDD on everything.
Reason: whatever is critical to the pipeline gets stress-tested; the rest doesn't, to protect the timebox.
- *Failing test first:*
  - every data-path stage: reader → mapping → normalisation → validation → Rejection / Value Review routing → SQLite upsert → Exporter;
  - batch-ID tagging and provenance log records;
  - the Supplier Mapping store and its confirmed/unconfirmed state;
  - the Groq adapter;
  - the eval metric functions.
- *Written directly:* CLI prompts and layout, generator B, eval harness wiring, the fetch script, the report.
- *Tie-break for new code:* it is critical if a bug in it could change a value in the Ameise CSV, a log record or an eval number.

**What the tests cover:**
1. **Hard rules.** Each rule gets at least one test that fails when the rule is broken.
   - Rule 2 gets three tests:
     - an import check: the deterministic modules can't import the LLM client;
     - a run with a confirmed Supplier Mapping makes zero LLM calls;
     - an unconfirmed Mapping Proposal can't reach normalisation.
   - Rule 1: when the fake proposes an identifier not in the source, the row ends in Rejection.
2. **Validators and normalisers.** Table-driven tests with hand-written expected outputs.
   - Real Kaiser and JUNG values in the tables are limited to the identifier literals under "Committed data".
   - Every other raw value is synthetic but reproduces the real files' quirks, for the same reason as the WAGO fixture.

   Generator B keeps its own list of planted mess. A link test checks that every kind of mess B plants has at least one test case.
   - Alternative: one list shared by tests and generator.
   - Reason: a shared list lets a wrong entry confirm itself (global rule 1).
3. **GTIN properties.** Hypothesis, for the GTIN functions only. One property: padding with leading zeros never changes the check digit, which is D11's premise.
   - *Amended 27.10.2026 (#42), ruled by the author:* one exception, the Ameise Exporter. Its property: whatever the Exporter writes passes export validation. It was added by the PR #32 review fix (D23), whose defect's shape was "the Exporter writes a row its own export validation refuses". Three cases had that shape, and a fixed table covers only the cases someone thought of; the property covers the shape.
4. **Ameise Exporter.** One golden file, written by hand from the documented format or from the spike's accepted import. It is never regenerated from Exporter output, and there is no snapshot-update flag.
5. **Identifier exact match.** For A, a pytest on the ground truth holds it at 100 %. The eval run exits non-zero below 100 % for every Supplier.
6. **Groq adapter.** Tested against real responses recorded once in session 7: a valid response, a schema violation, a refusal or empty response, and an HTTP error. Re-recorded by hand when the pinned model ID changes.
7. **Bug fixes.** Every fix gets a regression test on the defect's shape (global rule 3).

*Amended 27.10.2026 (#42), ruled by the author:* **a standard for whether a new test earns its place.**
- A new test or parametrised case must cover an equivalence class, a boundary, a distinct behaviour or a known defect that the existing tests don't already cover.
- Several cases in one class are justified when they protect different failure consequences, contracts or execution paths.
- Before adding one, answer:
  1. Which failure or regression does it prevent?
  2. Which requirement, behaviour, class, boundary or known defect does it protect?
  3. Is that already covered?
  4. Does it add meaningful confidence?
  5. Is this the lowest test level that can catch it?
- Prefer parametrisation where inputs share one contract and one set of assertions.
- The test count is never a target in either direction.

**Mechanics:**
- pytest, plus Hypothesis as above (item 3, with its Exporter exception). No coverage target.
- Tests use no network; pipeline tests fake the LLM at the D14 interface.
- GitHub Actions runs pytest on every push. The eval stays manual.

*Amended 11.11.2026 (#70), from the test-suite review of 01.–02.11.2026, ruled by the author:* **test-suite integrity is a requirement in its own right.** Every test written is collected and run, and CI shows which tests it doesn't run.
- Reason: since #16, a Mapping Confirmation test was replaced by a later test of the same name in the same file, so it never ran, and nothing reported it.
- **Safeguards:**
  - **Redefined names fail CI.** CI runs Ruff F811, at a pinned version, over `src/`, `tests/` and `scripts/` before pytest. No F811 finding is ignored. A fixture shared between test files lives in `tests/conftest.py`, never imported from another test file, because an imported fixture is an F811 false positive.
  - **Skips and xfails are visible.** pytest prints the reason for every skipped and every xfailed test (`-rsx`), in CI and locally.
  - **xfail is strict.** An xfail test that passes fails the run.
- **Tests that depend on where they run.** CI skips the eight that need V0926 or Kaiser's file and runs the other three, which have a checkout, git, `/bin/sh` and `python` there. *(Kaiser's test added 13.11.2026, #61; three more the same day, #62.)*
  - Need V0926 in `input/`: `test_pipeline.py::test_identifier_exact_match_on_v0926_is_100_percent`, `test_pipeline.py::test_export_warnings_on_v0926_match_what_the_real_import_reported`, `test_wago_fixture.py::test_layout_matches_v0926`, `test_wago_fixture.py::test_no_value_but_identifiers_copied_from_v0926`.
  - Need Kaiser's file in `input/`: `test_ground_truth_files.py::test_kaiser_rows_avoid_the_rows_d35_rejects` (each ground-truth row is on exactly one row of the file, priced with a number), `test_eval_harness.py::test_kaiser_s_truth_file_holds_the_headers_as_read`, and `test_eval_harness.py::test_kaiser_reproduces_d35_s_forecast` with and without the LLM step (two tests, one per parameter).
  - Needs a git checkout and git on PATH: `test_generator_b.py::test_the_output_is_never_committed` (`git check-ignore`).
  - Need git, `/bin/sh` and `python` on PATH: `test_check_data_files.py::test_hook_rejects_blocked_file`, `test_check_data_files.py::test_hook_allows_fixture_and_json` (a real commit in a temporary repository runs `.githooks/pre-commit`).

**Committed data:**
- **No full manufacturer file, and no excerpt of one** (D9).
- **The WAGO fixture is a hand-built XLSX in WAGO's layout:** the same headers (including "Bezeichung"), column order and cell types. Its identifiers are real. Every other value is synthetic but reproduces WAGO's quirks: a Preiseinheit of 100, float noise in the weights, dashes in every part number.
- **The fixture tests the code against our model of WAGO.** The local eval run on the full file tests that model against reality, so the eval on A is never cut.
- **Ground truth for A:** identifiers, manufacturer, unit and weight. No price, no name.
  - The values are checked by hand against the full V0926 file and are never produced by the reader under test. The hand-check is defined in D18.
  - Price accuracy is measured on B only, and the results report says so.
- **Ground truth for Kaiser** (*added 02.11.2026, D35, ruled by the author*): the same fields as A's, on the same terms: identifiers, manufacturer, unit and weight; no price and no name. The values are typed by hand under D18's hand-check and never produced by the reader under test. Price accuracy stays measured on B only.
- **Test literals:** 6–8 Kaiser and JUNG identifiers, each carrying its source file name and version.
- Alternative: a ~30-row excerpt of the WAGO file.
  - Reason: the history survives a switch to public, so an excerpt would be published then. Prices are the commercially sensitive part of a price list and the part that drifts.

**Drift:**
- The fetch script pins V0926's file name and SHA-256. On a mismatch it stops and asks for the ground truth to be re-checked.
- The setup steps say to keep a copy of V0926 outside the clone; the pinned SHA-256 identifies it.

**Guard against committed data files:**
- **Gitignored directories:** `input/` (fetched public files, generator B output) and `out/` (database, logs, exports).
- **The check:** `scripts/check_data_files.py` blocks `.xlsx .xls .xlsm .csv .tsv .zip .xml .db .sqlite` outside `tests/fixtures/` and `eval/ground_truth/`.
  - `.json` and `.toml` are allowed.
  - `.xml` is blocked because a full catalogue can come as XML.
  - *Amended 20.10.2026:* the ground-truth directory is `src/stammdaten/eval/ground_truth/`. D15 puts `eval` inside the one package, and the package uses a `src/` layout, so a root-level `eval/ground_truth/` would sit outside it.
  - *Amended 20.10.2026:* `.xlsb .ods .gz .tar .7z` are blocked as well. The PR #20 review found they passed the check; binary Excel, OpenDocument sheets and compressed CSV are realistic price-list formats, and `.gz` also covers `x.csv.gz`.
- **It runs in two places:**
  - as a pre-commit hook in `.githooks/`, enabled with `git config core.hooksPath .githooks` in the setup steps;
  - as a step in the CI job.
- **Bypass guard:** the committed `.claude/settings.json` denies force-push and `git commit --no-verify` / `-n`, so the guard travels with the hook. Combined short flags such as `-an` get past the patterns; CI catches those. Deny rules tied to this machine's paths stay in `settings.local.json` and are never committed.
- **Before the repo goes public:** a README checklist line says to run the check over the whole history. Not built now.
- Built in session 2, as part of the skeleton.

**Time:**
- Test-first costs are absorbed into the sessions, with no separate allocation.
- The week-1 checkpoint is the tripwire. If WAGO → Ameise doesn't run end to end by hour 10, the cut order applies then.
  - *Amended 08.10.2026 (D18):* "with baseline numbers" was dropped from the tripwire, because the eval harness and baseline moved to session 6. The baseline still exists before the LLM step in session 7, as the spec requires.

**D17. This repository never receives client data.**
Client work runs in a separate clone of this repository; the client's files and everything a run produces stay there, and code flows only from here to the clone, never back. Committed data (fixtures, ground truth, test literals, recorded LLM requests and responses) holds only values taken from publicly downloadable manufacturer files, or synthetic values. A fix for a defect seen in client data comes back as the defect's shape and is reproduced here with synthetic values and invented names: no value, column header, sheet name or supplier name from a client file, in code, tests, commit messages, issues or docs.

### Timebox

**D18. The plan is confirmed, and the clock runs on logged hours.**

**Clock:**
- The scoping sessions don't count. The box starts with session 1, the spike.
- Weeks are counted in plan sessions (5 per week), not calendar dates. A missed day must not raise a false alarm.
- **Plan hours:** each plan session counts as 2 h for slip, whatever it actually took.
- **End date:** a calendar end date for the box is held outside the repository. Whichever comes first, 40 logged hours or that date, triggers the end-of-box decision.

**Timelog:**
- `docs/timelog.md`, gitignored. It's internal scaffolding and stays out of the repo in case the repo goes public.
- One row per **sitting**: date, hours, plan session(s) worked on, what got done, what slipped. A plan session is a unit of content, and a sitting is a block of time actually worked. Several sittings per day are fine.
- Review summaries are appended to the same file: what went fine, and what slipped against plan.
- The file exists only on this machine.
- Decisions taken in a review, such as applying the cut order or changing the plan, go into `docs/decisions.md` as dated entries. The timelog holds the evidence, and `decisions.md` holds what was decided.

**Review triggers:**
- Every 10 logged hours: hours 10, 20, 30 and 40. The first is D16's tripwire.
- Early trigger: a review fires at the next sitting once cumulative slip reaches 2 h, which is one plan session. Slip = logged hours minus 2 h per plan session finished so far.
- Alternative: an extra trigger when one session runs past 150 %. Reason not to: one long session is usually absorbed by a short next one, so it would be noise.

**Ordering changes against the draft:**
- **Ground truth for A and the WAGO fixture move from session 5 to session 3**, ahead of the reader. Reader TDD and the 100 % pytest need the real rows, so they can't wait.
  - Alternative: a stand-in fixture first.
  - Reason not to: the reader tests would be written twice.
- **The session-3 hand-check:** Marcos copies or types each ground-truth value from V0926 as opened in Excel, and writes normalised fields as the rules say they should come out. The agent provides an empty template and may name sheets, columns and criteria for choosing rows, but never supplies a row or a value. Rows are picked in Excel, not by script.
  - Reason: global rule 1. A value the agent supplies and the author then accepts is still the agent's extraction, not an anchor. Code reading V0926 with the reader's library also shares the reader's failure modes, such as how float noise in weights is read.
  - *Amended 08.10.2026:* this replaces the definition committed in 89c307f, in which the author "reads each value and confirms or types it" and the agent "may describe the file's structure". "Confirm" was dropped because no value comes from the agent. Picking rows was added as a manual step, and the agent's part is now limited to an empty template and naming sheets, columns and criteria for choosing rows. The reason gained its second sentence.
- **The provenance writer moves to session 2 and the Supplier Mapping store to session 4.** Both are TDD-critical under D16, so building them in sessions 8–9 would mean tests written after the code. A's hand-coded mapping is stored as a confirmed mapping, with the author recorded as the confirming human.
- **The eval harness and baseline move to session 6**, so session 5 isn't planned to slip.

**If the DoD isn't met at hour 20:**
1. The cut order applies first.
2. Whatever DoD still misses is finished in weeks 3–4, ahead of the polish list.
3. The box ends at 40 logged hours or at the calendar end date, whichever comes first. If the DoD still isn't met then, the results report says what's missing, and the box isn't extended.

- Alternatives: never spend weeks 3–4 on MVP work; finish the MVP whatever it takes.
- Reason: the DoD is the portfolio piece's required core. A report that names its gaps at the cap is honest, and an extended box isn't a box.
- *Amended 16.11.2026:* the box was extended once at its end date, and its review triggers don't apply in the extension; see D36.

## 19.10.2026: Plan session 1

**D19. Spike outcome [OQ2, rest of OQ1]: no real import; the Exporter is built against the documented format plus what the spike observed.**
JTL-Wawi 2.1.3 ran with a test company database, and Ameise read a synthetic four-row CSV with the import type *Artikel > Artikelstammdaten*. No row was imported: each run logged `0 Artikel importiert!`, and a read-only query found 0 articles in the database. The last run logged `Das übergebene Land der Lieferadresse ist ungültig.` once per row; its cause wasn't found inside the 2 h. The column mapping, value rules and file settings are in `docs/ameise-format.md`, each with its source, and the golden file is written from that file.
Alternative: go past the hard stop to find the address error.
Reason: D4 sets the hard stop, and the fallback is what D4 prescribes. A real import stays item 3 on the weeks 3–4 list.
- Finding for hard rule 3: Ameise converts an empty `Artikelgewicht` to 0, with a warning only. A missing weight can't reach Wawi as an empty cell. How the Exporter handles it is decided in session 5.
- Finding for the Exporter: Ameise's default encoding is `windows-1252`. The import template has to be switched to UTF-8, or the Exporter writes windows-1252.
- *Amended 10.11.2026 (#56): the real import was done.* The address error came back with the pipeline's CSV, on all 10 rows of the first import. Its cause was the country stored by name as `Germany`, while Wawi's country table holds `DE` as `Deutschland`: the test company's, possibly together with the default warehouse's. Changing the warehouse's alone did not remove it; changing the company's as well did, and the company's alone was not tested. With a default category set in the template, which Wawi requires, the first 10 rows imported and then the full file of Supplier A: 30,890 imported, 10 updated, every field stored as written except 676 empty weights stored as 0 and 21 names cut to 255 characters. What was changed in Wawi, and the import's details, are in `docs/ameise-format.md` (*Wawi setup for the import*, source [Import]). What it confirmed and broke of D23 is under D23.

## 21.10.2026: Plan session 3

**D20. Normalisation rules for Supplier A (WAGO), set before the ground truth is typed (#5).**
The ground truth records fields "as the rules say they should come out" (D18), so the rules come first; the WAGO reader and Supplier Mapping (#7, #8) implement these, not the other way round.
- **Manufacturer part number:** the Artikelnummer, verbatim. The file has no separate column, and WAGO is both Supplier and Manufacturer. Kind: derived by a rule.
  - Alternative: leave it empty and flagged (hard rule 3).
  - Reason: for a manufacturer's own price list the article number *is* the manufacturer part number; leaving it empty would send every row to Value Review for a value the source does state.
- **Manufacturer:** `WAGO GmbH`, a constant from the Supplier Mapping, since no column carries it. Kind: coded from a lookup. Ameise only assigns manufacturers that already exist in Wawi, so this exact name has to exist there before an import (`docs/ameise-format.md`).
- **Unit:** `Mengeneinheit`, verbatim. In V0926 it is `Stck` on every row.
  - For the Exporter (session 5): Wawi's default unit is `Stk` (*the real import showed otherwise; see D23's amendment of 10.11.2026*), and Ameise adds a unit it doesn't know (`docs/ameise-format.md`), so exporting `Stck` as it stands would create a second unit in Wawi. Whether `Stck` maps to `Stk` is decided with the Exporter; the record keeps `Stck`. *Added 21.10.2026 from #5.*
- **Weight:** `Artikelgewicht in kg`, rounded half up to 3 decimal places and written with exactly 3 (`4.0000000000000001E-3` → `0.004`). Weight unit `kg`, derived by a rule from the column header. An empty cell stays empty (hard rule 3).
  - What is rounded is the shortest decimal that reads back as the stored float (Python's `repr`), not the float's exact binary value. Excel shows the same decimal whenever it needs no more than 15 significant digits, as a weight with a few decimals does. The difference decides rows on a rounding edge: 0.0045 is stored as 0.004499999…, so rounding the exact value gives `0.004`, and rounding the shortest decimal gives `0.005`. The ground truth was typed from what Excel shows, so the reader rounds the shortest decimal. *Added 21.10.2026 from the PR #24 review.*
  - Alternative: the shortest decimal that reads back as the same float.
  - Reason: 3 decimals (1 g) is enough for shipping weights, and a fixed precision makes the ground truth unambiguous to type by hand.
  - A weight stored as text is parsed and rounded the same way (`"1"` → `1.000`); a text cell with no number in it counts as empty.
  - Checked by the author in Excel on V0926, column P, before typing: 30,181 weights are numbers, the smallest above zero is 0.001, so no non-zero weight rounds to `0.000` (which Ameise would read as no weight, D19). 50 are text: each converts to a number in Excel, none contains a point or a comma, and the smallest is 1, so that check is not a misread of a decimal point (German Excel reads `0.5` as 5). Text values seen while typing the ground truth include `1`, `150` and `375`. The other cells, about 675, are empty.
  - *Corrected 21.10.2026:* the first version said the 50 text weights were each `1`. That came from looking at a few cells; two ground-truth rows then turned up text weights of 150 and 375. The sentence now rests on counts, not on cells seen by eye.
- **Net purchase price:** `Listenpreis pro Preiseinheit`, together with `Preiseinheit`. Currency: `Währung`. *Added 22.10.2026 from #8.*
  - This is a known gap. The Article Record's `net_purchase_price` is what the buyer pays the Supplier, exported as Ameise `Netto-EK` (`docs/ameise-format.md`). V0926 carries only WAGO's list price, before any customer discount. So for A, the record and the Ameise CSV hold the list price under that name.
  - Alternative: leave the price empty and flagged (hard rule 3).
  - Reason: the list price is the only price in the source. An empty price would leave A's export path without a price, and price accuracy is measured on B only (D16). The results report names the gap.

**D21. The reader (#7): one generic XLSX reader, stage-level provenance.**
- **`read_xlsx`, not a WAGO reader.** Nothing in reading a sheet is WAGO-specific, so Supplier B's Excel file reuses it. It reads the first worksheet and records its name rather than requiring `0926`, since the next price list will carry another. Row 1 is the header.
- **Verbatim cells.** Text as its text, a number as the number openpyxl reads (a float, or an int when the stored text has no point or exponent), an error cell as its code with its cell type, so `#N/A` can't pass for text. An empty cell is absent from the row. Normalisation handles int and float alike (D20).
- **Source location:** file name, sheet, column letter, row number. The letter, not the header: it names exactly one cell even if a header repeats or is renamed; the header is the cell's key in the raw row.
- **Reader provenance is a stage event, not a field write.** The `provenance` table holds one record per field write on one article, and the reader runs before the Supplier Mapping says which column is the article number. A new `stage_events` table (batch ID, time, stage, JSON payload) records per read: file name, SHA-256, sheet, headers and rows read — the spec's "input files with hash" and "rows read".
  - Alternative: reuse `provenance` with placeholder article number and field.
  - Reason: placeholders blur what a provenance row means; stage events also fit the later per-run counts (rejected, inserted, updated).
- **Known limits** *(added 21.10.2026 from the PR #27 review)*:
  - *A formula with no cached result reads as empty.* The reader takes cached values (`data_only`), so a formula cell saved without its result, as some non-Excel tools do, is indistinguishable from an empty cell and stays missing without a flag. Excel always stores the result, and V0926 has no formulas. Detecting it would mean a second pass over every file; revisit if a Supplier's file carries formulas.
  - *One bad cell refuses the whole file.* A value under no header, or a cell type other than text, number or error (a date, a boolean), stops the read with the cell's location. That keeps a converted value from passing as verbatim, but a price list with a date column such as "gültig ab" could not be read at all, which sits uneasily with hard rule 4. Decided when generator B (#13) shows what B's file holds.
- *Amended 11.11.2026 (D34, #58):* a header that appears more than once no longer refuses the read. Every occurrence gets its column letter appended (`Palette Menge [Z]`, `Palette Menge [BE]`), and a header that appears once is unchanged. A renamed header equal to another header in the row still refuses the read, and so does a blank header (whitespace only) that repeats: renamed, it would look named to the mapping's check (`  [B]`), so a column with no visible name could be mapped (PR #76 review). A single blank header is read as before and refused at confirmation. The `read` event's headers are the renamed ones, and its `renamed` list gives each rename with its original header and column letter (empty when nothing was renamed). A sheet with no header in row 1 is refused, naming the file and sheet. The letter-based source location above is unchanged.

## 22.10.2026: Plan session 4

**D22. Rejection and missing values in normalisation (#9).**
Hard rule 4 says an error in an import-critical field blocks the row; this says which fields those are, and what counts as an error. Every Rejection is logged as a stage event with the file, row, field and failing rule, one per failing field, and the run goes on with the next row.
- **Import-critical, so the row is rejected:**
  - the supplier article number is missing or invalid: it is the store key and Ameise's `Artikelnummer (Lieferant)`;
  - the manufacturer part number or GTIN is present but invalid; a GTIN is invalid unless it is text of 8, 12, 13 or 14 digits with a correct check digit;
  - the name is missing: Ameise does not import a row without `Artikelname` (`docs/ameise-format.md`). An error cell such as `#N/A` counts as missing. In V0926 this rejects the 7 rows with an empty `Bezeichung deutsch`, none of them in A's ground truth; V0926's 180 `#N/A` cells are in the English and French names, which A's mapping does not use (counted in the workbook's XML, 22.10.2026);
  - the price or its Preiseinheit is present but can't be read as a number, or the Preiseinheit is not a whole number above zero.
  - *Amended 22.10.2026:* a price whose Preiseinheit is missing is rejected as well (`price.per_missing`). Reading it as per 1 would be a guess about the unit.
- **Not import-critical, so missing stays empty and flagged (hard rule 3):** GTIN, manufacturer part number, price, currency, unit, weight. A missing value has confidence 0.
- **An error cell counts as missing**, never as text, in every field.
  - *Amended 22.10.2026 (PR #30 review):* so does a text cell holding only whitespace, in every field. The first version rejected it in a GTIN (`identifier.blank`) or a price (`price.unreadable`) but treated it as missing in the name and the other text fields, so a Supplier writing `" "` for "no EAN" would have lost every such row for a field that is not import-critical. A blank supplier article number or name still rejects the row, as missing.
- **An identifier in a number cell is rejected** (`identifier.number_cell`), whatever its digits. Turning a number back into text is a conversion, not a copy (hard rule 1), and can't tell a lost leading zero. Restoring a GTIN's leading zeros is #17's job, with Value Review (D11).
  - Alternative: write the number's digits as text.
  - Reason: JUNG stores its EANs as numbers (`docs/sources.md`), so this is real; deciding the repair belongs with the review step that has to confirm it.
- **The price is divided by its Preiseinheit and kept exact.** A division that doesn't end in a finite decimal rejects the row (`price.inexact`); there is no rounding rule. V0926's Preiseinheit is 1 or 100, so A is never affected.
  - Alternative: round to a fixed number of decimals.
  - Reason: Ameise's decimal precision for `Netto-EK` is not known, and a rounding rule set now would be a guess. Generator B (#13) shows whether one is needed.
- **The same supplier article number twice in one file rejects every occurrence** (`identifier.duplicate`). Otherwise the later row would silently overwrite the earlier one in the same batch, and the code would be choosing which one is right.
- **Test literals (D16):** 8 real Kaiser and JUNG identifiers in `tests/fixtures/identifier_literals.toml`: 6 part numbers and 2 GTINs, each with its source file, version, SHA-256, cell and stored cell type. They were typed by the author in Excel and checked against the cells in each workbook's XML, a different mechanism from both Excel and the reader (global rule 1).

## 26.10.2026: Plan session 5

**D23. The Ameise Exporter (#10): what an Article Record becomes in the CSV.**
The Exporter translates stored Article Records into the file `docs/ameise-format.md` describes; it never changes a record. Settled with the author before the golden file was written.
- **File:** UTF-8 without a BOM, `;` as delimiter, a header row, CRLF line endings. A value is quoted with `"` only when it holds a `;`, a `"` or a line break, and a `"` inside it is doubled. The import template has to be switched from its default `windows-1252` to UTF-8 (D19).
  - Alternative: windows-1252, which needs no template change.
  - Reason: UTF-8 is what the spike saw read correctly, umlauts included, and windows-1252 can't hold every character a product name may contain. Whether the spike's file had a BOM isn't recorded, so that Ameise reads UTF-8 without one is UNCONFIRMED.
- **Columns, in this order:** `Artikelnummer (Lieferant)`, `HAN`, `GTIN`, `Hersteller`, `Artikelname`, `Netto-EK`, `Verkaufseinheit`, `Artikelgewicht`. The headers are the Wawi field names, so Ameise pre-maps them. Records are written in order of supplier article number.
- **No `Artikelnummer` column.** The template matches existing articles on `Lieferanten-Artikelnummer` against its default supplier, and a new article gets Wawi's next number.
  - Alternative: fill `Artikelnummer` from the supplier article number, the key the spike used.
  - Reason: Wawi's Artikelnummer is the retailer's own number, not the pipeline's to set, and two Suppliers can use the same article number. Neither way is proven, since no row was imported (D19).
- **Numbers:** price and weight are written in plain fixed-point notation with a decimal comma and no thousands separator, never rounded: `5E-7` → `0,0000005`, `1E+16` → `10000000000000000`, a weight of `0.004` → `0,004`.
- **A missing weight is written as an empty cell, and the row is still exported.** Ameise turns the empty cell into 0 (D19), so the Exporter logs a stage event for each such row that says so (`weight.empty_becomes_zero`). The value stays missing in the Article Record and in the log; the CSV can't carry "missing".
  - Alternative: hold the row back from the export.
  - Reason: weight is not import-critical (D22), and holding rows back would drop about 676 of V0926's articles over it.
  - A weight in any unit other than `kg` is a Rejection at export (`weight.unit`). That `Artikelgewicht` is in kg is UNCONFIRMED (`docs/ameise-format.md`), and no conversion is defined yet (*superseded: `g` is converted, see the amendment of 11.11.2026, D34*).
- **A missing price is handled the same way** (`price.empty_may_become_zero`). Whether Ameise turns an empty `Netto-EK` into 0 is UNCONFIRMED, and the event's rule name says so (*settled: it does, see the amendment of 16.12.2026*).
- **Units go through an explicit table in the Exporter:** `Stck` → `Stk`, Wawi's default unit (*not so: the import created `Stk`; see the amendment of 11.11.2026*). The record keeps `Stck` (D20). A unit not in the table is written as it stands and counted in the export's stage event; Ameise adds a unit it doesn't know.
  - Reason: exporting `Stck` as it stands would create a second unit beside `Stk` in Wawi. Translating into the target's vocabulary is the Exporter's job (D8 amendment).
- **Currency:** Ameise has no currency field, so the Exporter is told the currency its prices must be in (EUR for A). A record whose price has a missing or different currency is a Rejection at export (`currency.mismatch`). A record with no price is exported whatever its currency.
  - Reason: a foreign price would otherwise reach Wawi as a euro price, with no trace in the file.
- **A negative price is a Rejection at export** (`price.negative`). Normalisation lets it pass (D22), but as a purchase price it has no meaning. `-0` is written as `0`. Whether a price of 0 should be held back too is open.
  - *Amended 26.10.2026 (PR #32 review):* a negative weight is a Rejection at export too (`weight.negative`). `normalise_weight` lets a sign through, and the first version wrote `-1,000`, which export validation then refused, so one such row failed the whole file instead of being rejected on its own (hard rule 4).
  - *Amended 26.10.2026, same review:* the defect's shape is "the Exporter writes a row its own export validation refuses", and two more cases had it. The store keeps whatever record it is given, so the Exporter also rejects a missing or whitespace-only name (`name.missing`) and an invalid GTIN (the D22 rules, `gtin.*`), both of which `process_rows` already rejects. A property test checks that whatever the Exporter writes passes export validation.
- **A Rejection at export** is logged as an `export_reject` stage event, one per failing field, with the supplier article number and the field's source. The record stays in the store; only the file leaves it out.
  - *Amended 26.10.2026 (PR #32 review):* the first version used `reject`, the stage name of normalisation's Rejections, so the log couldn't tell which stage had rejected a row. #11 counts them separately.
- **The `export` stage event** records the file, its SHA-256, the rows written and rejected, the rows written with an empty weight or price, and the units written as they stand.
- **Export validation** reads the written file back with its own checks, not the Exporter's formatting code (global rule 1): encoding and no BOM, the header, CRLF, the field count of each row, a non-empty `Artikelnummer (Lieferant)` and `Artikelname`, numbers as digits with an optional decimal comma, GTIN digits, length and check digit, no supplier article number twice.
- **Golden file:** `tests/fixtures/ameise_golden.csv`, written by hand by the agent from this decision and `docs/ameise-format.md`, with the author's go-ahead (26.10.2026). It is never regenerated from Exporter output (D16).
- *Amended 10.11.2026 (#56): what the real import of Supplier A's CSV showed* (D19 amendment; details in `docs/ameise-format.md`, source [Import]). For the code side, #57.
  - **Confirmed:**
    - UTF-8 without a BOM is read correctly; umlauts, `²`, `®` and non-breaking spaces are stored as written.
    - No `Artikelnummer` column, with the template matching on `Artikelnummer (Lieferant)`: new articles got Wawi's next number, and a second import of 10 rows updated them instead of creating new ones.
    - An empty weight is stored as 0, with a warning (676 rows, exactly the rows the Exporter logged as `weight.empty_becomes_zero`).
    - `Artikelnummer (Lieferant)`, `HAN`, `GTIN`, `Hersteller`, `Netto-EK` (on the supplier link) and `Verkaufseinheit` are stored as written; a written weight is stored as its number.
    - The supplier link's currency is `EUR` with a supplier in EUR. Copying from the supplier is the likely reading, not tested with another currency.
  - **Broken:** the units rule's premise that `Stk` is "Wawi's default unit". The test Wawi had no unit; the first imported row created `Stk`. The rule still holds for its own reason, one unit and not two, since every article is linked to the one `Stk`.
  - **Not tested, because A has no such value:** an empty price, a GTIN with a leading zero, a unit other than `Stk`, another currency (*all but the currency tested with B, see the amendment of 16.12.2026*).
  - **New, open for #57:** Wawi cuts an `Artikelname` longer than 255 characters to its first 255, with a warning only, and imports the row (21 of A's rows; a space at the end of the cut is dropped too). The stored name then differs from the Article Record, as an empty weight does. How the Exporter treats it is not decided here.
  - **New, outside the CSV:** an import needs a category (none is refused) and takes the VAT rate from the template's defaults; both are template settings, not Exporter columns.
- *Amended 11.11.2026 (#57), ruled by the author: the code side of the import.*
  - **Units:** the premise is corrected, the rule stays. `Stk` is not a unit Wawi starts with; Ameise creates it from the first row that names it, and every later article is linked to that one unit. The table still maps `Stck` → `Stk` so that Wawi holds one unit, not two. No code change.
  - **A name over 255 characters is written in full, and the row is exported.** The Exporter logs one `export_warning` per such row (`name.cut_at_255`, with the supplier article number and the name's length), and the `export` stage event counts them (`name_cut`). The Article Record and the log keep the full name; Wawi stores its first 255 characters, as for an empty weight it stores 0.
    - Alternative: a Rejection at export (`name.too_long`). Wawi would never hold a name that differs from the record, but rows that import would be held back: 21 of A's articles, over a field whose import-critical rule (D22) is about a missing name, not a long one.
    - Alternative: the Exporter cuts the name itself. The CSV would equal what Wawi stores, but the Exporter would copy a Wawi rule seen in one import (the dropped trailing space included), and the file would no longer carry the record's value.
    - Reason: the same as for the empty weight. The row imports, and the difference is logged per row where an owner can find it.
    - Length is counted in Python characters (code points). The name is stored in `tArtikelBeschreibung.cName`, an `nvarchar(255)` column (read from Wawi's schema on 11.11.2026), which counts UTF-16 code units. Whether Ameise counts its 255 in code points or in UTF-16 code units before it cuts is UNCONFIRMED; the two differ only for characters outside the Basic Multilingual Plane, such as an emoji. A local-only test anchors the Exporter's count on V0926 against the import's 21.
    - Export validation is unchanged: a long name is a valid cell in the file.
- *Amended 11.11.2026 (D34, #59): the weight and sales unit tables.* This replaces "a weight in any unit other than `kg` is a Rejection at export … no conversion is defined yet" above.
  - **Weights are written in kg through a table:** `kg` × 1, `g` × 0.001. The unit is matched case-insensitively (`KG`, `G`), ASCII only, so a look-alike such as the Kelvin sign before `g` is not `kg`. Any other spelling, a blank one or a missing unit under a weight stays a Rejection at export (`weight.unit`).
  - **The conversion is exact and never rounded.** The Exporter moves the decimal point rather than multiplying, so the digits stay as the record holds them, beyond Decimal's 28-digit default precision too. Normalisation keeps 3 decimals in the source's unit (D20, D35), so a gram weight is written with 6: `12.500` g → `0,012500`. Trailing zeros are not dropped (ruled by the author).
  - **The sales unit table gains `ST` → `Stk`.** It stays exact: `st` is not in it, so it is written as it stands and counted.
  - The record keeps the source's values (`G`, `ST`); only the file holds kg and `Stk`. Nothing new is logged per row, as for `Stck` → `Stk` (ruled by the author).
  - That `Artikelgewicht` is in kg stays UNCONFIRMED (`docs/ameise-format.md`).
  - **Golden rows** typed by hand: `100-9A` (`g`, moved from the rejected records), `100-9B` (`KG` and `ST`), `100-9C` (`G`). `100-9D` (`lb`) keeps a `weight.unit` Rejection in the golden set.
  - **Measured on Kaiser** (11.11.2026, the reference copy in a scratch store, with the reader, `process_rows` and Exporter, under a mapping built from D35's rules): 5,149 written, 0 Rejections at export, 36 `weight.empty_becomes_zero` warnings, export validation clean. That is D35's expectation. All 5,149 written weights (5,063 `G`, 50 `KG`, 36 empty) equal the raw sheet XML's values, rounded and converted by separate code.
  - A on V0926 is unchanged: a run writes a CSV with the same SHA-256 as the one imported on 11.11.2026.
- *Amended 16.12.2026: what the import of Supplier B's CSV showed* (details in `docs/ameise-format.md`, marked *(B)*). B's 366 rows were imported into the test Wawi with a supplier, a category and a template of their own: 366 imported, 0 errors, and every exported field stored as written except the empty cells below. It tested what A's file could not (the amendment of 10.11.2026, *Not tested*). No rule changes.
  - **Confirmed:**
    - An empty price is stored as 0, with a warning, on exactly the 8 rows the Exporter logged as `price.empty_may_become_zero`. The rule name's "may" is now settled for this Wawi; the rule is unchanged, for the reason the empty weight is written empty (hard rule 3 in the file, the difference logged per row).
    - A GTIN with a leading zero is stored with it (5 of 5).
    - A unit not in the Exporter's table is created in Wawi as it stands (`St.`, `m`, `Pkg`, `VE`). So `St.` and `Stk` are now two units in the test Wawi. That is the case the units table exists for (`Stck` → `Stk`), and the Exporter counts such units (`units_as_they_stand`) without mapping them. Whether `St.` belongs in the table is a question for a real Supplier, not for B's planted variants.
  - **New:** an empty `Hersteller` imports the article with no Manufacturer and no message in either log (6 rows). Hard rule 3 holds there: the field stays empty.
  - **Still not tested:** another currency.

**D24. The end-to-end run (#11): what one run exports, and where its pin lives.**
Ruled by the author on 26.10.2026, before the run was built.
- **A run exports only the records it accepted.** `export_ameise` takes the accepted supplier article numbers, so for every run, accepted = written + rejected at export, and the CSV holds the articles of the file that was read.
  - Alternative: export every current record of the Supplier, which is what the Exporter did in #10.
  - Reason: the store outlives a run. Exporting all of it would put articles from earlier runs that aren't in this file into the CSV, and "written" would stop reconciling with "accepted". `upsert` leaves unchanged fields on their old batch ID, so the batch can't say which records a run touched; the run's own list of accepted records can.
  - *Amended 16.11.2026 (#66), ruled by the author:* the run's accepted supplier article numbers are stored in a table, `accepted_records` (batch, Supplier, article number), so the list outlives the CSV. `upsert` writes the key in the same transaction as the record's fields, even when no field changed, which is the case the batch ID alone can't show. The export takes the stored list (`Store.accepted_keys`), not the run's own set. An existing store gains the table on open. A batch from before #66 reads as not recorded (`None`), not as empty: its `normalise` events count accepted rows that aren't stored.
    - Alternative: the list inside the `normalise` stage event.
    - Reason: for A that is one payload of about 300 KB, and every `stage_events()` call reads every payload.
    - Alternative: store the list but export from the run's own set.
    - Reason: then the CSV would no longer depend on the stored list, so a gap in it could go unnoticed.
- **The run reads its pin from the ground truth's `source.toml`** (`src/stammdaten/eval/ground_truth/wago_v0926.source.toml`): file name and SHA-256. The run checks both before reading and stops on a mismatch. A test asserts that the pin in `scripts/fetch_v0926.py` is the same, so the two copies can't drift apart.
  - Alternative: a `[source]` table in the Supplier Mapping file.
  - Reason: the ground truth is what was checked against that exact file (D16 "Drift"). The mapping is about columns, and putting a file's identity into it would mix the two.
  - *Amended 26.10.2026 (PR #33 review):* the check before reading and the reader opened the file separately, so a file that changed between the two passed the pin and was read anyway, and the log showed `match: true` beside a different `read` hash. The reader now hashes and parses the same bytes, from one read, and the run compares that hash with the pin after reading too. A mismatch there logs a second `hash_check` event with `match: false` and fails the batch.
- **A run is one batch.** The hash check, `read`, `mapping`, `reject`, `normalise`, `export_reject`, `export_warning` and `export` events all carry its batch ID, and a closing `run` event holds the rows read, accepted, rejected, written and rejected at export, counted from that batch's own stage events. Any failure closes the batch as `failed`.
- **The file is written under a temporary name and given its final name only once export validation finds no problem.** A file that export validation refuses never sits where an import would pick it up, and an earlier file under the final name stays as it was. The `export` event therefore names the temporary file; the `export_check` and `run` events name the final one.
- **Zero LLM calls (rule 2)** is tested as no network: the deterministic modules import no network or LLM module, and a whole run passes with sockets disabled. No LLM client exists yet (#14), so the run doesn't log a call count; a hard-coded 0 would be a claim, not a measurement.

## 26.10.2026: Plan session 6

**D25. The eval (#12): what each metric compares, and when the eval fails.**
Ruled by the author on 26.10.2026, before the metric functions were written. Every point here can change an eval number, so the metric functions are critical code (D16 tie-break).
- **Identifier exact match is measured on the exported CSV**, read back with Python's `csv` module, not the Exporter's code. The CSV is what reaches Ameise.
- **Field accuracy is measured on the Article Records in the store.** Only the records carry a Field Kind, and the ground truth is written in Article Record terms (`Stck`, D20), while the CSV holds `Stk` (D23).
- **Every field is compared as an exact string**, identifiers and the rest alike: the ground-truth value against `str()` of the record's value, with no trimming or numeric comparison. A stored weight is a Decimal rounded to 3 places (D20), so it reads `0.007` or `1.000`, as the ground truth is typed. An empty ground-truth value matches a missing record value and nothing else.
  - Alternative: compare decimal fields numerically.
  - Reason: one comparison rule, and the strictest one. A weight that loses its third decimal place is a defect the eval should see.
- **Field accuracy is grouped by the Field Kind of the output value**, because the ground truth carries no kinds. Only the fields the ground truth holds are compared. The supplier article number is the key that pairs a ground-truth row with its record, so it is not counted as a field.
  - A ground-truth row with no record counts once, on its own line ("no output"), and is credited to no kind.
  - A missing record value counts on its own line ("missing"), not under its kind. A missing value carries `verbatim` with confidence 0 (`rows.py`), which would put an empty weight under verbatim when a present weight is derived by a rule.
- **The share of rows sent to Value Review has rows read as its denominator.** Until Value Review exists (#17), the eval reports it as "not measured", not 0 %. A 0 would claim a measurement that never happened.
- **Confidence bands** for the share of Mapping Proposals the human corrected (D12) are `[0, 0.5)`, `[0.5, 0.9)` and `[0.9, 1.0]`, as defaults of a parameter. An empty band has no rate. For A the eval reports the metric as "not measured" until Mapping Proposals exist (#15).
- **Mapping accuracy per column** compares, for every header in the Supplier's file, the field the proposal assigns it to, or no field, with the confirmed mapping's assignment. `same_as` and `constant` fields have no column and are not counted.
  - A price's quantity column (`per`, e.g. Preiseinheit) is an assignment of its own: a proposal that gets it wrong misses that header, because the price would come out wrong.
  - For A the proposal is the hand-coded mapping and the truth is the confirmed mapping, the same file, so A's baseline is 100 % by construction. The baseline record says so; the number means something only once the LLM proposes (#15).
- **Every eval run uses a fresh store** in `out/eval/<timestamp>/`, holding the database, the CSV and a results file.
  - Reason: the store keeps the last value written across batches (D24), so values left there by an earlier run could enter the score.
- **The eval exits non-zero** when identifier exact match is below 100 % for any Supplier (D16 item 5), when a Supplier's run is refused, or when a Supplier's input file is missing.
  - Reason: skipping a Supplier with no input would let the 100 % gate pass on nothing.
- **The eval stays manual** (D16). CI runs the tests of the metric functions and of the exit code on the WAGO fixture, never the eval on V0926.

## 27.10.2026: Hour-10 review

**D26. The plan continues unchanged after the hour-10 review.**
Ruled by the author on 27.10.2026. The evidence is in the timelog's review summary.
- **No cut.** 10.0 h logged, 5 plan sessions finished and session 6 in progress, so slip is 0. The tripwire (D16) passed: WAGO → Ameise CSV ran end to end at 9.25 h. The cut order stays as it is for the hour-20 review.
- **The Groq model and its ID are chosen in session 7 (#14), not now.** A project API key exists. The choice is made with the issue's full context.
- **What B does with the reader's known limits (D21)** is decided at the start of #13. B either plants no date or formula-without-cached-result cells, or #13 widens the reader.
- **The timelog stays as it is:** one row per sitting, with its start time and its breaks.
  - Alternative: record start, end and every break for each sitting.
  - Reason: the current rows already carry the hours that slip is computed from.

## 27.10.2026: Plan session 6

**D27. Supplier B (#13): what the generator plants, and what its ground truth says.**
Ruled by the author on 27.10.2026, before the generator was written.
- **No date and no formula cells in B, and no header block above row 1.** The reader stays as it is (D21, D26). Kaiser and JUNG need no dates. Gira was the file with dates, and it isn't a model for B. JUNG's 4-row header block is left out as well. The results report names all three as mess B does not plant.
  - Alternative: widen the reader in #13.
  - Reason: it is a change on the critical path for a quirk the models for B don't have, inside a session with 1.25 h left.
- **The ground truth holds only the rows that should reach the export.** A second file, `expected_rejections.csv`, lists each row the rules should reject, with the field and rule. Under D11 and D22 the following are Rejections:
  - an EAN in a number cell, including a number cell in scientific notation;
  - scientific notation as text;
  - a wrong check digit;
  - a decimal-comma price as text;
  - a missing name.

  D22 is not changed.
  - Alternative: one ground truth with every row.
  - Reason: identifier exact match counts a ground-truth row with no output as a miss (D25), so rows the rules reject on purpose would fail the eval's 100 % gate. Scoring the expected Rejections is #18's job.
  - Alternative: accept decimal-comma prices through a decimal separator in the Supplier Mapping.
  - Reason not to: it changes `normalise.py`, a critical-path module, and B can carry the case as a Rejection until a Supplier needs it.
- **GTIN prefixes:** 20–29 on most rows, as D9 says. Some EANs stored as numbers get the prefix 02, which is also GS1 restricted circulation. As a number, such an EAN loses its leading zero. That is the case #17 repairs, and a prefix 2… alone could never produce it. Until #17, those rows are expected Rejections like any other EAN in a number cell.
  - *Amended 29.10.2026 (#17, D31), ruled by the author:* `gtin.number_cell_lost_zero` now goes to Value Review, not Rejection. Its 5 rows leave `expected_rejections.csv` (39 → 34 rows) and join `ground_truth.csv` with the GTIN padded to 13 digits (361 → 366 rows), as a record holds it once a human has accepted the repair. The workbook and its pin are unchanged. `gtin.number_cell` and `gtin.scientific_number` stay Rejections.
- **Prices in the ground truth are the true price per unit, in its shortest plain form.** The generator computes it from its own integer cents, not by repeating the normaliser's `Decimal` division. Where the pipeline writes the same value in another form (`12.50` for `12.5`), the eval reports a price miss. That is a finding about the normaliser, and only identifiers gate the eval (D25).
- **Weights are in kg only, in one column.** Kaiser keeps gram weights with a separate unit column, but the Exporter rejects any unit other than kg (D23), so gram weights would remove whole rows over a conversion nobody has defined. The results report names gram weights as unplanted.
- **The output is reproducible byte for byte.** The workbook is written as raw SpreadsheetML (as the WAGO fixture is), stored without compression and with fixed timestamps, so its SHA-256 depends only on the seed and the generator. The seed and that SHA-256 are committed as B's pin (D24); the workbook and both ground-truth files stay in `input/`.

## 27.10.2026: Plan session 7

**D28. The Groq adapter (#14): model, client, call parameters and recordings.**
Ruled by the author on 27.10.2026, before the adapter was written.
- **Model: `openai/gpt-oss-20b`, pinned by that ID.** Groq's structured-outputs docs (read 27.10.2026) list it for strict JSON-schema output. A larger model (e.g. `openai/gpt-oss-120b`) is compared on the eval once B's proposals can be measured; changing the pin means re-recording.
  - Alternative: start with `openai/gpt-oss-120b`.
  - Reason: start small and let the eval decide whether a larger model earns its cost.
- **Client: the standard library's `urllib`, not the `groq` SDK.** The adapter takes a transport (request in; status, headers, body bytes out), so tests replay recorded HTTP responses byte for byte and no dependency is added.
  - Alternative: the `groq` SDK.
  - Reason: tests would mock the SDK's internals instead of the responses Groq sent.
- **Every call:** the pinned model, temperature 0, a fixed seed, `reasoning_effort` pinned to `medium` (gpt-oss is a reasoning model; `medium` is Groq's default, pinned so a change is a decision), `response_format` of type `json_schema` with `strict: true`, a timeout, and since 13.11.2026 a completion-token limit (amendment below). **No retries:** one call is one log event, and a failure is reported, not repeated.
- **The response is validated locally against the same schema** (`jsonschema`, a new dependency), even under strict mode. The adapter never passes on an object that doesn't match its schema.
- **Four outcomes, each its own result:** a valid object; a schema violation (Groq's HTTP 400 "Generated JSON does not match the expected schema", or JSON that fails local validation); a refusal or empty response, with Groq's `finish_reason` kept so the cause can be read; any other HTTP error, with its status.
  - *Amended 27.10.2026, ruled by the author:* the recordings showed Groq's real behaviour, which the docs don't describe. In best-effort mode Groq passed a response that broke the schema through as a 200. A generation cut off by the token limit came back as a 400 with code `json_validate_failed` and an empty `failed_generation`, the same code the docs give for a schema violation. The outcomes are therefore:
    - **valid:** 200, and the content passes the local schema check;
    - **schema violation:** 200 with content that fails the local check, or 400 `json_validate_failed` with a non-empty `failed_generation`;
    - **empty or cut off:** 400 `json_validate_failed` with an empty `failed_generation`, or 200 with empty content;
    - **HTTP error:** any other status.

    The error code and `finish_reason` are logged as the cause.
  - The 400 with a non-empty `failed_generation` has no real recording. It is tested with a copy of `empty.json` whose `failed_generation` is filled in, marked as modified in its file name and in the fixture README.
    - Alternative: treat it as a plain HTTP error until Groq sends one.
    - Reason: a variant of a real response is better than an untested branch, and all four cases D16 names have real recordings.
  - *Amended 27.10.2026 after the PR #40 review, ruled by the author:*
    - **Once the request may have gone out, every way out of a call logs exactly one event.** An exception the outcomes above don't name (a body cut off mid-read, a non-string `content`, anything else) is logged as an HTTP error with the exception's type name as cause, then raised as one. The review found calls that were sent and left no event.
    - **An invalid schema is refused before sending,** like a missing prompt version: it is the caller's mistake, and no call is made.
    - A non-string `content` is a malformed response; a `usage` that isn't an object is logged as empty and doesn't make a valid answer invalid.
    - A 400 `json_validate_failed` with no `failed_generation` key at all counts as empty, as an empty one does.
  - *Amended 13.11.2026 (#62), ruled by the author:* Kaiser's first proposal (57 headers, batch `20261113-145853-c5cf`) came back as a 200 with `finish_reason` `length` after exactly 2,048 completion tokens. The cut answer still parsed and passed the schema, so it was logged as valid; the proposal's own check refused it, because it left out the last 3 headers. No call had sent a token limit, so 2,048 is taken to be Groq's default for the model, inferred from the exact count and not confirmed in Groq's docs. Two rules follow:
    - **A 200 whose `finish_reason` is `length` is empty or cut off,** whatever its content, and is refused with cause `length`. An answer the limit cut is never passed on, even when its JSON fits the schema.
    - **Every call sends `max_completion_tokens` of 8,192**, pinned in `llm.py` like the other call parameters. Reasoning tokens count against it: the `valid` recording spent 943 of its 1,080 on reasoning for 12 headers. The empty-response recording still asks for 16. The recordings that send no limit are made again, so each holds the request the adapter sends today.
    - **A failed 200 logs the tokens it spent** (added after the PR #89 review, ruled by the author): an empty, cut, non-JSON or schema-breaking answer, or a malformed choice, keeps the response's usage in its `llm_call` event, as a valid answer does. Only Groq's error bodies, which carry none, log `usage: null`. A cut answer's token count is what any later decision on the limit needs.
    - Alternative: `reasoning_effort` `low`, so fewer tokens go to reasoning.
    - Reason against: it changes how the model reasons for A and B, whose answers were nowhere near the limit.
- **Every call is logged, failures included,** as one `llm_call` stage event: model ID, prompt version, outcome, HTTP status, finish reason, token usage and the request's SHA-256. The API key and the prompt and response text are never logged. A call outside an open batch is refused, so no call goes unlogged.
- **The key is read from `GROQ_API_KEY`;** a gitignored `.env` at the repo root holds it locally and is filled in by hand. The committed `.claude/settings.json` denies the agent reading, editing or writing `.env` files, through its file tools and through the common shell readers (`grep` taken out by the author after the PR #40 review: its pattern blocked any command with `.env` anywhere after it); the patterns don't cover every command (a script can still read the file, which is how the recording script gets the key).
- **Recordings:** one real response each, recorded by `scripts/record_groq.py` into `tests/fixtures/groq/`: valid; schema violation (best-effort mode, `strict: false`, with a prompt that pulls against the schema); refusal or empty (a very small `max_completion_tokens`); HTTP error (a deliberately invalid key, giving 401). The prompts use only synthetic values (D17); a recording keeps status, a few response headers and the body, never request headers. A test fails when a recording names a model other than the pin, so a pin change forces a re-recording. The re-recording steps are in `tests/fixtures/groq/README.md`.
- **Rule 2's import check:** the LLM side of the package is a named set of modules (`llm.py` for now). No other module imports a network module or `stammdaten.llm`, directly or through another package module.

## 28.10.2026: Plan session 7

**D29. Mapping Proposals and their Confidence (#15).**
Ruled by the author on 28.10.2026, before the code.
- **A Mapping Proposal is one source column and what the model assigns it to:** an Article Record field, `net_purchase_price.per` (the price's quantity column, an assignment of its own as in D25), or `none`. It carries the model's self-report (`high`, `medium` or `low`) and a Confidence. The prompt is version `column-mapping/1` and sends the headers only, as in the #14 recording.
  - Alternative: headers plus a few sample values per column.
  - Reason: checking the values is Confidence's job. A prompt version with samples can be compared on the eval later.
- **Confidence is the share of the rows read whose cell in that column passes the checks `process_rows` applies to the proposed field.** An empty, error or absent cell fails.
  - Identifiers: `check_identifier`, `check_gtin` for the GTIN.
  - Price: a readable number (`normalise_price` per one unit). Its quantity column: a positive whole number, the check `normalise_price` applies to it.
  - Weight: `normalise_weight` gives a value.
  - Text fields (manufacturer, name, currency, unit): `normalise_text` gives a value. For them Confidence measures only how often the column is filled.
  - The Exporter's rules (D23) are not counted.
  - Reason: counting empty cells as failures is what separates B's `EAN` from `EAN Karton` for `gtin` (seed 13, counted with the reader and `check_gtin`). `EAN` is filled on 388 of 400 rows, 26 of them bad GTINs: 362/400. `EAN Karton` is filled on 127, all passing: 127/400. A share of filled cells would rank them the other way round (362/388 against 127/127).
- **A `none` proposal has no Confidence:** there is no field rule to check it against. It is logged as not measured. #15's first acceptance criterion reads "every column of B assigned to a field".
- **The self-report is logged and never used.** Confidence is computed by deterministic code (`confidence.py`), which doesn't import the LLM side; changing the self-report can't change it.
- **The model's answer must name every source header exactly once, byte for byte.** An answer that names a column not in the source, leaves a header out or names one twice is refused as a whole, logged, and gives no proposals. Headers are never matched loosely.
  - Reason: a column name that isn't in the source is the column-mapping form of an identifier that isn't in the source (rule 1). A partial answer would leave a column with no proposal.
- **Two columns may be proposed for the same field** (e.g. both EANs as `gtin`). Confidence ranks them; the human picks one in #16.
- **Fields no column fills** (e.g. B's `weight_unit` = `kg`, given only by the header) are left out of #15. #16's confirmation sets constants and copies.
- **#15 saves no Supplier Mapping.** Proposals are returned and logged, one `mapping_proposal` stage event per column (column, field, Confidence, self-report, prompt version). Turning them and the human's corrections into a confirmed mapping is #16.
- **Rule 2:** for a Supplier with a confirmed Supplier Mapping, proposing returns that mapping and makes no LLM call.
- **Rule 1 tests:**
  - an answer naming a column not in the source is refused (above);
  - a fake that maps `supplier_article_number` to B's `Preis`: the model can choose a wrong column, but it can't put an identifier into a record.
  - Reason: in a column-mapping design the model's answer holds column names, never identifier values, so #15's "the fake proposes an identifier that isn't in the source" is read as these two cases.
  - *Amended 28.10.2026, ruled by the author:* the first draft said the `Preis` case gives Confidence 0 and rejects every row. On B (seed 13) it doesn't. `Preis` holds 386 number cells, 8 empty cells and 6 text prices with a decimal comma (`price.decimal_comma` in `mess.json`, the same 6 rows), and a text cell passes the identifier check. So the test asserts:
    - Confidence 6/400;
    - a mapping built from that proposal rejects 394 rows in `process_rows` (386 `identifier.number_cell`, 8 `identifier.missing`);
    - each of the 6 accepted rows has an article number equal to its source cell.

    Rule 1 is about copying, not plausibility. Confidence puts the wrong column in the lowest band, where the human sees it in #16.
- *Amended 28.10.2026 after the PR #48 review, ruled by the author:* **Confidence also applies the two rules of `process_rows` that look beyond the single cell.** The review found that Confidence checked each cell on its own. So a column that repeats a few values on every row scored top-band Confidence as the store key, while `process_rows` would reject every row as `identifier.duplicate` (D22). On B (seed 13) these columns scored as follows as `supplier_article_number`, before and after the fix:

  | Column | Distinct values | Before | After |
  |---|---|---|---|
  | `Währung` | 1 | 100 % | 0 |
  | `ME` | 5 | 100 % | 0 |
  | `Warengruppe` | 40 | 100 % | 0 |
  | `Hersteller` | 3 | 98.5 % | 0 |

  - **Store key:** a text cell whose value appears more than once in the column fails, as `process_rows` counts it. Other identifiers have no such rule.
  - **Weight unit:** a row passes only where a column proposed for `weight` holds a weight the weight check accepts, because `process_rows` empties the unit wherever the weight is missing. With no column proposed for `weight`, no row passes. With several, any of them counts, and the human picks one in #16.
  - The price's quantity column stays the one recorded deviation (the price per one unit, above).
  - `Art.-Nr.` (99.0 %), the `Preis` case (6/400) and every Confidence of the first real proposal for B are unchanged: B plants no duplicate article numbers.
- **The key:** `load_key()` moves from `scripts/record_groq.py` into `llm.py` (`GROQ_API_KEY`, then the gitignored `.env`), and the script imports it.
- **Entry point:** `python -m stammdaten.propose`, on the LLM side, prints the proposals ranked by Confidence. `__main__.py` stays deterministic.

## 28.10.2026: Plan session 8

**D30. Mapping Confirmation in the CLI (#16).**
Ruled by the author on 28.10.2026, before the code.
- **The confirmation reads the logged Mapping Proposals and makes no LLM call.** `python -m stammdaten confirm --supplier B --by <name>` takes the `mapping_proposal` events of the Supplier's latest finished proposal batch (`--proposals <batch>` names another). It is on the deterministic side and never imports `llm.py`; the rule 2 import test covers it. Proposing and confirming are two commands: `python -m stammdaten.propose`, then `confirm`.
  - Alternative: confirm inside `stammdaten.propose`, straight after the call.
  - Reason: the human step stays off the LLM side, and a confirmation the human abandons doesn't cost a second call.
- **The interaction is line by line, with injectable input and output**, so tests drive it with scripted answers.
  1. A table of the proposals ranked by Confidence: column, proposed field, Confidence (`-` for `none`), self-report.
  2. One prompt per proposal in that order. Enter accepts; otherwise the human types a target from `TARGETS` (`net_purchase_price.per` included) or `none`. Any other answer is asked again.
  3. Where two columns are left on one field, the human picks one; the other becomes `none`.
  4. Every field no column fills is set by the human: a constant with its kind, `same_as <field>` or `missing`. An entry `SupplierMapping` refuses (a constant for an identifier or a number) is asked again, not a crash.
  5. A summary of the whole mapping, then `Confirm as <by>? [y/N]`. Only `y` stores it, `save_mapping` and `confirm_mapping` in one batch; any other answer stores nothing.
  - `--by` is required, with no default: the confirmation needs a named human (rule 7).
  - A friendlier interface for owners who don't use a terminal is item 14 on the weeks 3–4 list.
- **Corrections are logged per proposal.** One `mapping_review` stage event per proposal: supplier, proposal batch, prompt version, column, proposed field, Confidence, chosen field, `corrected`. A column that loses a pick between two columns for one field counts as corrected. A field set with no column logs one `mapping_field_set` event (field, entry); it corrects no proposal. A `mapping_confirmation` event (supplier, version, who confirmed it, when, proposal batch) closes the confirmation; *added 28.10.2026, ruled by the author*.
  - *Added 28.10.2026 after the PR #49 review, ruled by the author:* a confirmation that fails after its logging began leaves its `mapping_review` and `mapping_field_set` events in a `failed` batch. The eval (#18) counts them only from finished batches, so no correction is counted twice.
  - *Amended 11.11.2026 (#71), ruled by the author:* the mapping, its confirmation and the `mapping_confirmation` event are written together, or not at all. Before #71 each committed on its own, so a confirmation that failed at its last event left a **confirmed** mapping under a `failed` batch, which `run --stored-mapping` would use and `refuse_if_confirmed` would let stand. The `mapping_review` and `mapping_field_set` events stay in the `failed` batch, as above.
    - Alternative: the whole confirmation in one transaction. Reason against: it would erase the events this decision keeps.
- **`none` proposals stay out of the corrections per Confidence band.** Their `mapping_review` event carries Confidence `null`, and the eval reports how many of them were corrected as a separate count, not measured per band, as D29 treats their Confidence. `metrics.corrected_by_band` stays as it is; #18 applies the rule.
- **A run can take a mapping already confirmed in the store.** `--mapping` becomes optional: without it, the run stores no mapping file, and `process_rows`' existing gate (`store.confirmed_mapping`) refuses a Supplier with no confirmed mapping. A keeps its mapping file; B runs with `--pin supplier_b.source.toml` and no mapping file.
  - *Amended 28.10.2026, ruled by the author:* every `run` option defaults to A, `--mapping` included, so "without it" can't be said on the command line. A run takes the stored mapping with `--stored-mapping`, which excludes `--mapping`; A's default command is unchanged. Without a mapping file the run refuses before reading if the Supplier's latest mapping is missing or unconfirmed, as it does for an unconfirmed mapping file.
  - Alternative: `confirm` writes a mapping file for `run`. Reason against: a second copy of the confirmation. Whether #18 needs a file for its fresh eval store is decided there.
  - The run does not compare the headers it read with the mapping's headers. That check belongs to schema drift detection (weeks 3–4 item 2).
- **A second run makes zero LLM calls:** `run` takes no LLM, and `propose_mapping` returns the confirmed mapping without a call. The B end-to-end test asserts both with a fake LLM that counts calls.

## 29.10.2026: Plan session 8

**D31. Value Review for repaired GTINs (#17; applies D10, D11).**
Ruled by the author on 29.10.2026, before the code.
- **Only a GTIN number cell holding a whole number of 12 digits or fewer is repaired,** and only when the number padded with leading zeros to 13 digits passes the check digit. The repair is that padded text, kind `rule`. Every other GTIN number cell stays a Rejection (`identifier.number_cell`, D22): a whole number of 13 or 14 digits, one that fails the check digit once padded, zero, a negative number, and any number the reader gives as a float. A float means the stored value had a decimal point or an exponent, as scientific notation does, and its digits may already be lost (D11).
  - Checked 29.10.2026 on B (seed 13) against the sheet's XML, a different mechanism from the reader: the 5 `gtin.number_cell_lost_zero` cells are stored as 12 bare digits and read as whole numbers; the 4 `gtin.scientific_number` cells are stored as `2.65871E+12` and the like, and read as floats; the 8 `gtin.number_cell` cells are 13-digit whole numbers.
  - Alternative: every whole-number GTIN cell goes to Value Review, 13 and 14 digits included.
  - Reason: the issue and D27 scope #17 to lost leading zeros. The narrow rule is not fully consistent: a 13-digit number is the same conversion with nothing to pad, and could itself be a GTIN-14 that lost a zero. JUNG stores every EAN as a 13-digit number, so under either rule its rows end in Rejection or in one review item each. The fix for that is a decision per Supplier Mapping, confirmed once; it is item 15 on the weeks 3–4 list.
- **The check digit can't confirm the padding** (leading zeros never change it, D16 item 3), so a repaired row is **held for Value Review**: it is not upserted and does not reach the export. One `value_review_pending` stage event per held row names file, sheet, row, supplier article number, column, the raw value and the proposed value. The `normalise` event counts `held` beside `accepted` and `rejected`, and the `run` event and the run's result carry it.
  - *Added 29.10.2026 after the PR #50 review, ruled by the author:* a row whose GTIN is repairable but which fails another field is rejected for that field only. Its GTIN is neither held nor logged as a Rejection, where before #17 it was logged as `gtin identifier.number_cell` as well. Per-field Rejection counts for such rows therefore differ from those before #17; #18 counts them this way. Generator B keeps its reviewed rows apart from its rejected ones (its placement list `APART`, kept by #17), so B's numbers are not affected.
  - *Added 29.10.2026 after the PR #50 review, ruled by the author:* `review` names every run of the Supplier after the reviewed one that didn't finish, so a human whose latest run failed knows the items come from an earlier run. A run counts once it has logged `normalise`; a run refused before that (e.g. at the pin) names no Supplier and is not named.
- **A human decides each item:** `python -m stammdaten review --supplier <S> --by <name>`, on the deterministic side. It reads the pending items of the Supplier's latest finished run batch that have no decision yet, and asks per item with injectable input and output, as `confirm` does (D30): accept, `edit <value>` or reject. A summary, then only `y` writes; the batch opens after the `y`. `--by` is required.
  - **Edit only picks another padding.** An edited value must pass `check_gtin`, and its digits with leading zeros removed must equal the source number's digits (a GTIN-12, 13 or 14 of the same number). Any other value is asked again. The human never types an identifier that is not in the source (rule 1), so the kind stays `rule`.
    - Alternative: any GTIN the human types, with a new field kind.
    - Reason: rule 1, and the spec's four kinds.
  - **Reject means the GTIN is present but invalid,** so the row is rejected (D22, hard rule 4), as a `reject` event with rule `gtin.review_rejected`.
    - Alternative: keep the row with the GTIN empty.
    - Reason: the source holds a value; calling it missing would hide that.
- **A decision is stored once and reused,** as a Supplier Mapping is (rule 7). It is keyed on supplier, supplier article number, column and raw value, written once and never edited, with the decision, the final value, who decided, when, and the batch; each logs a `value_review` stage event. The next `run` applies a stored decision without a new item: accepted or edited gives the record, rejected gives the Rejection. A changed cell in a new file has a new key and is asked again.
  - *Amended 11.11.2026 (#71), ruled by the author:* one review's decisions and their `value_review` events are written together, or not at all. Before #71 each decision committed on its own, so a review that failed partway left the decisions before the failure stored, and the next `run` applied them, whatever their batch's status.
  - Alternative: `review` upserts the records and writes the export itself.
  - Reason: only `run` writes Article Records and the CSV, and the record write sits in a run batch that can be rolled back (rule 5). The cost is a second run after the review.
- **The raw value is kept with the value** (rule 8): `FieldValue` gets an optional `raw`, written into the provenance record and into a nullable `raw` column of `article_fields`, added to an existing store when it is missing. It is set only on repaired values, so no other stored state changes. A repaired value a human accepted or edited has Confidence 1.0.
  - *Amended 16.11.2026 (#66), ruled by the author:* `raw` also holds the cells behind a price, which replaces "only on repaired values". A price's `raw` is `PriceCells`: the price cell, the Preiseinheit cell and the Preiseinheit's column letter, stored as JSON `{"price", "per", "per_column"}`, so a number cell stays apart from a text cell. `per` and `per_column` are both `null` when the mapping has no Preiseinheit column (the price is per one unit). An accepted price under a Preiseinheit column always has that cell, since an empty one is a `price.per_missing` Rejection. The price cell's own column and row are the price's source. Only `net_purchase_price` holds `PriceCells`; a field copied from it with `same_as` doesn't.
    - Alternative: the two cell values only, with the Preiseinheit's column worked out from the mapping and the `read` event.
    - Reason: the `read` event lists headers without their letters, except renamed ones (D34), so the letter would rest on the header's position.
    - **The first run after #66 rewrites every price once.** A price stored before #66 has no `raw`, so the run stores the same value again with its cells, under its own batch. On a scratch copy of the author's store, A's first run wrote 30,900 `upsert` provenance records, all for `net_purchase_price` with the value unchanged, and the second run wrote none. Nothing is backfilled, because the cells were never stored. The log report (#67) shows such an update as cells recorded, not as a price change.
      - Alternative: leave `raw` out of the comparison.
      - Reason: old prices would then never gain their cells.
- **Confidence (D29) is unchanged:** a lost-zero cell still fails `check_gtin` there, so Confidence counts only cells accepted without review. B's `EAN` stays at 362/400.
- **B's expected outcome changes with it** (D27, amended): 34 Rejections, 366 ground-truth rows. Scoring held rows and Value Review decisions in the eval is #18's job.

## 29.10.2026: Plan session 9

**D32. The eval on A and B with the LLM step (#18; applies D25, D30, D31).**
Ruled by the author on 29.10.2026, before the code.
- **The LLM call stays outside the harness.** A new entry point, `python -m stammdaten.eval`, joins the LLM side: it builds `GroqLLM` and hands the harness a proposer. `harness.py` stays deterministic, as the rule 2 import test already requires.
  - `python -m stammdaten eval` stays and makes no LLM call: every Supplier runs with its mapping file, mapping accuracy is reported as by construction, and the corrections per Confidence band as not measured. It is the offline baseline, and what the gate tests run.
  - Alternative: one eval command on the LLM side. Reason against: `__main__.py` stays deterministic (D29).
- **B's mapping truth is a committed file,** `src/stammdaten/suppliers/supplier_b.toml`, written from the author's confirmed version 1 in their store and checked against it field by field before it is committed. A's truth stays `wago_v0926.toml`. This settles the question D30 left to #18.
- **Corrections are counted from a scripted confirmation in the fresh store.** After the proposal, the eval calls `confirm()` with an answer for every proposed column and an entry for every field no column fills, all taken from the truth file: a human who knows the right mapping. This logs real `mapping_review` events, so D30's rules apply as written: only events from finished batches count, and `none` proposals are a separate count, outside the Confidence bands. The eval confirms as `eval:<by>`, so its log never reads like a human's confirmation.
  - The mapping that confirmation stores must have the truth file's headers and field entries. If it doesn't, that Supplier's eval run is refused, and the eval fails (D25).
  - Alternative: compute "corrected" as proposal ≠ truth, with no confirmation. Reason against: it bypasses the events D30 ruled on.
- **A is proposed by the LLM as well.** Its mapping accuracy then compares a real proposal with the hand-coded mapping, against A's baseline (`docs/eval-baseline.md`). If time runs short, cut item 3 ("LLM proposals for A") still applies.
- **Held rows: up to two runs per Supplier.**
  - Run 1 gives the share of rows sent to Value Review: rows held ÷ rows read (D25). It is now measured for every Supplier, so A reports its share as a number, not as "not measured".
  - The eval decides each held item from the ground truth and records it through the Value Review store (`eval:<by>`):
    - accept, if the ground truth's GTIN for that row is the proposed value;
    - `edit`, if it is another padding of the same digits;
    - reject, if the row is not in the ground truth.
    - *Amended 29.10.2026 after the PR #52 review, ruled by the author:* reject also when the ground truth holds the row with an empty GTIN, or with a GTIN that is not a padding of the cell's number. No edit can reach such a value, since an edit never types one (rule 1), so the identifier gate then misses that row.
  - The share of items whose proposal needed correcting (edit or reject) is reported.
  - A second run applies the decisions. It happens only when run 1 held rows. Identifier exact match, field accuracy and Rejections are scored on the last run.
  - Alternative: one run, scored on the ground truth without the held rows. Reason against: it shrinks the 100 % gate.
- **Expected Rejections are scored but don't gate.** The `reject` events of the scored run are compared with `expected_rejections.csv` by row, field and rule: matched, missing and unexpected. Only identifiers gate (D25), and a Rejection of a ground-truth row already fails that gate. A has no file of expected Rejections; its result says "not measured".
- **The model and the prompt version are recorded with the numbers,** per Supplier, in `results.json` and the summary: the model, request ID and token usage from the proposal batch's `llm_call` event, and the prompt version from its `mapping_proposal` events. Without an LLM step, the result says so.
- **A refused proposal, a failed LLM call, or a missing input fails the eval** (D25). B is read from `input/supplier_b/`. If it is missing, the message names the generator command (`python -m stammdaten.eval.generator_b`).
  - *Added 29.10.2026 after the PR #52 review, ruled by the author:* so does an input file the eval can't use, such as an empty ground truth, a CSV without a column it needs, or a malformed mapping or pin file. It refuses that Supplier only: the other Suppliers still run and `results.json` is still written. Before the fix it stopped the whole eval with a traceback.

## 02.11.2026: Hour-20 review

**D33. The hour-20 review, held early: weeks 3–4 reordered toward what the portfolio piece can claim.**
Ruled by the author on 02.11.2026. The evidence is in the timelog's hour-20 review summary: the sizing of 01.11.2026, the assumptions a real import would test, the provenance chain behind one exported price, and the reading of Kaiser's file.

- **Held at 15.5 logged hours, not at 20.** All 10 plan sessions are done, and every required item of the Definition of Done is met (`docs/results.md`). By D18's formula, slip is −4.5 h. For weeks 3–4 it is counted from 0: logged hours since 02.11.2026 minus the plan hours of the D33 issues finished, at 2 h per session of each issue's figure. The early review still fires at 2 h (D18). Each issue's figure is the single one in its header: #56 and #57 count 2 sessions together once both are closed, #61 counts 1, and every other issue keeps its own. The review's sittings are not timed, as the hour-10 review's were not. This review replaces the one at 20 logged hours; the next is due at 30 (D18).
  - Alternative: wait for hour 20.
  - Reason against: no open issue is left to reach it with, and weeks 3–4 would run unplanned.
- **No cut, no extension.** Weeks 3–4 keep 20 plan hours (D2), and the order below fits in them. The box still ends at 40 logged hours or the calendar end date, whichever comes first (D18). The 4.5 h the MVP left unused are not added to the plan.

**Order for weeks 3–4.** Plan sessions of 2 h, taken from the top. This replaces the priority order of the list under "Plan"; items keep their numbers for reference.

**Reserved, whatever the order reaches:** updating the results report (item 7), 0.5 session, taken last. The order stops, and the reservation is taken, when the next item's plan hours plus 1 h no longer fit before the box ends (D18), at the 40th logged hour or the calendar end date, whichever comes first.

1. **Real Ameise import (item 3).** The Wawi side first: the Lieferadresse defect (`docs/ameise-format.md`), with *Firma (Steuer)* and the default warehouse as the first candidates. Then the code side, 0.25–1 session depending on which D23 assumption fails. Time box: 2 sessions in total. If no row imports by then, the item closes, the results report keeps "documented format", and the reason is recorded here.
2. **Third Supplier: Kaiser (first half of item 4), 3–3.5 sessions.**
   - The reader and Exporter rules of D34, 1.
   - The rest, 2–2.5:
     - a fetch script for the ZIP: the ZIP's SHA-256 pins the download, the XLSX's SHA-256 pins the run (D24);
     - the rules of D35, and about 30 ground-truth rows typed by the author under D18's hand-check, avoiding the rows D35 rejects;
     - a mapping truth file and a `SUPPLIERS` entry;
     - a real Mapping Proposal on 57 columns, and the eval on it.
3. **Repeated proposals per Supplier (first half of item 5), 1.** First, one pair of calls at seeds 14 and 15 on A's headers, made through the adapter in a scratch store (both logged, D28), checks whether the seed changes anything at temperature 0. If it does, the item comes back for a ruling before any code. If it doesn't, the variation is the header order: 5 proposals per Supplier (A, B and Kaiser), each with the headers in a logged seeded shuffle, at temperature 0 and seed 14 (D14, D28 unchanged). Only the order in the prompt changes. Proposals are still returned and logged in the source's order (D29), which `confirm` checks against the read (D30). Mapping accuracy is stated as a range across orders. Confidence by agreement, the rest of item 5, follows only if hours remain.
   - Alternative: sample above temperature 0.
   - Reason against: it amends D14 and D28 for the eval only, and the range would describe a setting the pipeline doesn't run.
4. **Schema drift detection (item 2), 0.5.**
5. **Log report an owner can read (item 6), 1.5.** It includes two provenance fixes found in review:
   - each run's accepted supplier article numbers are persisted (D24 relies on that list but never stores it);
   - the raw price and Preiseinheit cells are recorded with the price.

   The report's language is decided at the start of the item; German would amend D15.
6. **Demo walkthrough (D3 nice-to-have), 0.5.**

Total: 9–9.5 sessions (18–19 plan hours) with item 1 at its full box, the reservation included.

**Deferred past the box, and named as such in the results report:**
- **Rollback command (item 1).** It needs item 10 first (batch state in the database); about 1.5 sessions plus item 10. Until then rule 5 stays thin (D7), and neither the report nor the demo claims that a run can be undone.
- **JUNG as a Supplier.** It needs a header-row setting on the Supplier Mapping, item 15, and rules for a gross price and for weights given only per pack.
- **Threshold calibration (second half of item 4).** Confidence gates nothing (D12); calibrating its thresholds waits for item 5 in full.
- **A prompt version with sample values (the alternative in D29).** New feature work under D2. A candidate only if item 3 shows that A's mapping accuracy is stable and hours remain.
- Items 8–15 keep their places at the end of the list.
- Reason: the items kept change what the results report and the demo can state: a real import, real mess beyond B's, a measured range, a trail an owner can follow. The deferred items matter for a client pilot but change neither.

**Rulings for Kaiser:** D34 (reading and exporting real files) and D35 (Kaiser's rules).

- *Amended 11.11.2026, ruled by the author:* **#70 and #71 are taken next, before the rest of item 2, and issues are no longer taken lowest issue number first.**
  - **Order:** #70, then #71, then #60 onward as filed. The D33 items keep their order (#60–#68), and #69 stays reserved.
  - **The rule dropped:** "lowest unblocked issue first", stated in CLAUDE.md since 02.11.2026. Issue numbers record when an issue was filed, not when it is taken. The order is the one written here and in CLAUDE.md's "Next".
  - **What #70 and #71 are:** test-suite integrity (#70) and regression tests for rule 5's `failed` close (#71). Both came from the test-suite review of 01.–02.11.2026 and were filed outside this list, to be taken after #68. Each is about 0.5 session.
  - **Why first:**
    - #62 relies on the Mapping Confirmation test that has not run since #16. D35 rules Kaiser's manufacturer and manufacturer part number as missing, which is the `missing` path that test covers.
    - #60, #62, #63, #64, #65 and #66 all add tests. With #70 first, those tests get the shared `store` fixture, the F811 gate in CI and D16's list of tests that need a particular environment.
    - #71 guards the eval's shared store before #62 adds a third Supplier and #64 adds 5 proposal batches per Supplier.
    - Taken after #68, they would be the first work cut if hours ran out.
  - **Hours:** both count in this review's slip at their own figure, 0.5 session (1.0 h) each, like a D33 issue. The total becomes 10–10.5 sessions (20–21 plan hours), up to 1 h over the 20 plan hours. The finished items have covered that so far: 3.25 h logged against 6.0 plan hours for #56–#59, so slip is −2.75 h. If hours still run out, the reservation rule above stops the order, as before, and the cut falls on the end of the list.
  - Alternative: #70 first, and #71 just before #62.
  - Reason against: #71 is as cheap, and it protects the eval code that #62 and #64 extend.
- *Amended 16.11.2026:* the order, the reservation and "no extension" are replaced by D36, and neither the hour-30 review nor the 2 h early review applies in the extension. #63, #64, #65 and #69 are deferred, not dropped.

**Also:** `docs/sources.md` line 49 is corrected on a `chore/` branch. The weight unit is in column AC (`Einzelgewicht-Einheit`), holding `G`, `KG` or empty (36 rows, which have no weight); column G is Preisgruppe.

**D34. Reading and exporting real files: repeated headers and unit tables.**
Ruled by the author on 02.11.2026, before the code. Both rules apply to every Supplier. They amend D21 and D23; the amendment markers are added to both on the issue's branch when the code lands.

- **Duplicate headers.** Every occurrence of a header that appears more than once gets its column letter appended: `Palette Menge [Z]`, `Palette Menge [BE]`. A header that appears once is unchanged. A renamed header equal to another header in the row refuses the read. The read event's headers hold the renamed headers, and a `renamed` list gives each with its original header and column letter. Proposals, Supplier Mappings and the eval use the headers as read, so D29's "every header exactly once, byte for byte" applies to them.
  - Alternative: identify columns by letter throughout.
  - Reason against: it changes A's and B's mapping files, D25, D29 and the harness, for a case only repeated headers need.
  - Alternative: rename only the second occurrence.
  - Reason against: renaming every occurrence shows in the mapping that the header was repeated, and no occurrence keeps the bare name as if it were the only one.
  - A renamed header names a position. A column inserted before it renames it, and a mapping that uses it reads empty cells until schema drift detection (item 2) exists. Kaiser is pinned, so this can't happen inside the box.
  - Rule 1: the reader renames by a fixed, logged rule before the model sees any header. The model's answer is checked against the headers as read, so a column it makes up is still refused (D29).
- **Unit tables in the Exporter.**
  - Weight is converted to kg through a table, case-insensitive: `kg` × 1, `g` × 0.001, exact and never rounded (D23). An unknown spelling stays a `weight.unit` Rejection at export.
  - The sales unit table gains `ST` → `Stk`.
  - The record keeps the source's values (D8 amendment, D20). The new conversions get golden rows written by hand (D16 item 4).

**D35. Supplier C (Kaiser): rules set before the ground truth is typed.**
Ruled by the author on 02.11.2026, as D20 was for A. The rules were set on the reference copy `Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx` (SHA-256 in `tests/fixtures/identifier_literals.toml`): one sheet, headers on row 1, 57 columns, 5,175 rows, every EAN stored as text. The fetch script checks that the ZIP named in `docs/sources.md` holds the same bytes.

- **Manufacturer: missing.** No column names a manufacturer, and the file covers several group brands. One constant would be wrong on some rows, and a brand read from the EAN prefix would be a guess. The field is missing (hard rule 3), and `Hersteller` stays empty in the CSV (not import-critical, D22).
  - Alternative: a lookup by GS1 company prefix, each prefix confirmed once from a second source (coded from a lookup).
  - Reason against, for now: it is a new mapping shape. Candidate after the box.
- **Manufacturer part number: missing.** For A the article number is the HAN because WAGO is both Supplier and Manufacturer (D20). With the manufacturer unknown per row, that reasoning doesn't hold for Kaiser.
  - Alternative: `same_as` the supplier article number.
  - Reason against: it would state a manufacturer's number for a manufacturer the record doesn't know.
- **Price.** `Preis` per `Preismengeneinheit` (text, `100` on 4,642 rows, `1` on 533) fills `net_purchase_price` and is written to `Netto-EK`, the gap D20 names for A. The file doesn't say whether it is a list price. `MTZ-Zuschlag` holds a code (`01`, `02` or empty), not an amount, and nothing is added to the price. The results report and the demo call it the price from the price list, with no metal surcharge added, and never what the buyer pays. A keeps "list price", which its header states.
- **`auf Anfrage`.** The 2 rows stay Rejections as `price.unreadable` (D22), and the results report names them.
  - Alternative: a per-mapping list of no-price markers, read as missing.
  - Reason against: 2 rows.
- **Duplicate article numbers.** 12 article numbers each appear twice, on adjacent rows, 24 rows in all (e.g. `1068-26` on rows 598 and 599). Within a pair every value is equal. Up to 8 columns store the same number once as text and once as a number: `Preisgruppe` and quantity columns. D22 applies: all 24 rows are rejected (`identifier.duplicate`). The ground truth avoids them, and the results report names them.
  - Alternative: keep one row of each pair, since the values are equal.
  - Reason against: it changes D22 on the critical path for 12 articles, and "equal" would need a rule across cell types that the code doesn't have.
- **Units.** `Einheit` is `ST` on 5,173 rows (exported as `Stk`, D34) and `KAR` on the 2 `auf Anfrage` rows, which are rejected for the price. The weight's unit is column AC, `G` (5,087) or `KG` (52), converted by D34's table. Every row with a weight has a unit (5,139); the 36 rows without a unit have no weight.
- **Weight.** `Einzelgewicht` as read, rounded half up to 3 decimal places in the source's unit and written with exactly 3, as for A (D20): `3.46` → `3.460`. Unit from column AC, verbatim (`G`, `KG`). The 2 weights with a decimal comma read as missing; both are on the `auf Anfrage` rows.
- **Committed ground truth.** Kaiser's ground truth holds the fields D16 allows for A: supplier article number, manufacturer part number, GTIN, manufacturer, unit, weight and weight unit. Manufacturer and manufacturer part number are empty columns (above). There is no price and no name (D16 and D9 amended). Price accuracy stays measured on B only. Kaiser's price rule is checked by the forecast's counts and the run's Rejections, not by field accuracy.
- **Expected under these rules:** 5,175 rows read, 26 Rejections (24 `identifier.duplicate`, 2 `price.unreadable`), 5,149 rows accepted, none held. Forecast on 02.11.2026 on the reference copy, in a scratch store, with the pipeline's reader (D34's rename patched in), `process_rows` and Exporter, under a mapping built from these rules.
  - **Covered:** every check `process_rows` applies (D22).
    - The supplier article number is text, not blank and not repeated. Numbers with a space (50 accepted, e.g. `B 107.00.03`) or a slash (97, e.g. `801/2G`) pass, verbatim (D11).
    - The GTIN check digit passes on every row.
    - The name is filled on every row.
    - The price is read with `Preismengeneinheit` from text (`"100"`, `"1"`), so no `price.per_*` Rejection. There is no `price.inexact`: every price divides by 100 or 1, with at most 4 decimals after division.
    - The weight.
  - **Covered at export:** of the Exporter's checks, only `weight.unit` rejects anything today, on the 5,113 accepted rows with a weight in `G` or `KG`. The currency (EUR on every row), negative-value, name and GTIN checks reject none. Export validation finds no problem in the 36 rows written.
  - **Not covered:** D34's weight table, which doesn't exist yet. With it the expectation is 0 Rejections at export and 36 `export_warning` events for the rows without a weight, and that is not yet measured. Also not covered: what Ameise does with the file.
    - *Measured 11.11.2026 (#59):* with the table, 0 Rejections at export and 36 warnings, as expected (D23 amendment of that date).
- *Note of 13.11.2026 (#62), ruled by the author:*
  - **`name` is filled from `Pro Name`.** `Zusatz 1` and `Zusatz 2` feed no field, since a mapping can't join columns. That was the column #59's scratch anchor used. The author confirmed Kaiser's mapping as version 1 on that basis (batch `20261113-160443-d321`), from a proposal that needed no correction (batch `20261113-160008-d4bd`). The mapping truth file `src/stammdaten/suppliers/kaiser_2026-07-01.toml` is a copy of it.
  - **The 26 Rejections are checked by count, not row by row.** Kaiser has no `expected_rejections` file, so the eval reports them as not measured. A local-only test holds the run at 24 `identifier.duplicate` and 2 `price.unreadable`, with 36 `weight.empty_becomes_zero` warnings.
    - Alternative: commit Kaiser's 26 rejected rows as row number, field and rule.
    - Reason against: it adds a committed file derived from the manufacturer's file, for counts a test already holds.
  - **Measured:** the author's run on the pinned file (batch `20261113-160628-729d`) read 5,175, accepted 5,149, rejected 26 (24 and 2, as above), held 0, wrote 5,149, rejected 0 at export, with 36 warnings and a clean export check. That is the forecast.

## 16.11.2026: End of box

**D36. End of box: one extension, scoped to the demo walkthrough.**
Ruled by the author on 16.11.2026, outside the repository. It is the end-of-box decision D18 calls for.

- **The box ended on its calendar end date, held outside the repository, with 23.0 h logged of 40 h.** There were no logged hours between the hour-20 review (02.11.2026) and 10.11.2026.
- **One extension.** It ends at 40 logged hours in total (17.0 h left) or one week after that end date, whichever comes first. There is no second extension. At the end, whatever runs is the demo.
  - The answer to D18's "an extended box isn't a box": only the calendar end moves. D2's 40 h cap is unchanged, so no hours are added, and the scope narrows to the walkthrough and its chain.
- **Scope:** #68, the demo walkthrough, and its blocking chain #66 → #67 → #68. D3 lists the walkthrough as nice-to-have. For the extension it is the goal. D3's Definition of Done is unchanged. #68 keeps its closed blocking links to #56 and #57, which record where its import outcome comes from.
- **Out of scope, to a backlog after the extension:** #63, #64, #65 and #69. They are deferred, not dropped. They stay open, labelled `deferred` instead of `ready-for-agent`.
- **Replaces in D33:** the order for weeks 3–4, the reservation for the results report, and "no extension".
- **Reviews in the extension:** neither the hour-30 review nor the 2 h slip trigger applies (D18, D33). The end-of-extension outcome replaces both, and the 40 h cap still binds.
- **Results report:** `docs/results.md` stays as written at plan session 10, with a dated note at its top that points to this decision, the import write-up and the demo. Updating it (#69) is deferred.

## 16.11.2026: Extension

**D37. The log report (#67).**
Ruled by the author on 16.11.2026: German text (D15 amendment), `Netto-EK` only, the chain rebuilt from provenance, and the mapping link back to the proposal.

- **`python -m stammdaten report --supplier <S> [--batch <id>] [--article <number>] [--out <file>]`** (`src/stammdaten/report.py`, deterministic side). It prints the report as Markdown, or writes it to `--out` as UTF-8 with LF.
  - A run is a batch that logged a `normalise` event for the Supplier, as for Value Review (D31). Without `--batch` the report takes the Supplier's latest finished run. A failed run is reported as far as it logged. A run refused before `normalise` (e.g. at the pin) has no Supplier in its log and is not reportable.
  - **Read-only.** The report opens no batch and writes no row. Opening the store adds missing tables, as every command does. A missing store is refused and not created.
  - **Dates** are shown as `28.10.2026, 20:05 UTC` (the store holds UTC), and a mapping file's date as `22.10.2026`.
  - **Built from the log only** (rule 6): stage events, provenance, the stored mapping versions and the batches table. Nothing is read from the source file or the CSV.
- **The run section:** who started it, when, status; file, sheet, rows and SHA-256 with the pin result; the mapping version and who confirmed it; the `run` event's counts; Rejections, export Rejections and export warnings counted by field and rule. The CSV's path and SHA-256 are shown only if the export check passed; otherwise the report says the file was not written, since an earlier run's CSV may sit at that path.
- **A log the report can't read** (a logged mapping version that isn't stored, an event that lacks a key) refuses the report with exit 1 and names the error, with no traceback (PR #96 review).
- **The Netto-EK chain, for one article:**
  - **Rebuilt as of the run, not from the current row.** `Store.field_write` takes the last provenance record of the field written by the run or a batch started before it. So a later run that changes the price doesn't rewrite an earlier run's chain. Batches are ordered by `started_at` (UTC), and within one second by rowid, which `VACUUM` may renumber (PR #96 review). This holds while one store writes at a time (weeks 3–4 item 10).
    - Alternative: read the current `article_fields` row.
    - Reason against: it is silently wrong for every run but the latest that touched the field, e.g. for any older run once the first run after #66 has rewritten the prices.
  - **What it states:** whether the run took the article; the value; file, sheet and cell; the SHA-256 of the file the writing run read; the price and Preiseinheit cells, each as number or text cell (#66); the Field Kind; the run that wrote the value and what that write did. A write is `new`, `changed` (with the value before), `cells_recorded` (the one-time rewrite after #66: cells added, value unchanged, never shown as a price change) or `rewritten` (value unchanged, source or kind changed). A value left unchanged names the run that wrote it, and the report says the run asked about accepted it without changing it.
  - **Whether the run took the article:** exported; accepted but rejected at export (with the rules); accepted, but the export check refused the CSV, so it was deleted and not written (the check logs before it refuses, PR #96 review); accepted but not exported, because the run didn't get that far; held for Value Review (no chain); not accepted (no chain). An article with no price in the store as of the run is refused.
  - **The mapping link:** the writing run's mapping version, who confirmed it and when, and the columns that fill the price and Preiseinheit. If a Mapping Confirmation stored the version, the report goes back to the proposal: the proposal batch, the model (from its one `llm_call`), the prompt version, and for each of the two columns the proposed field, its Confidence and whether the human kept or corrected it. Only a `mapping_confirmation` in a finished batch counts, and only the `mapping_review` events of that batch, since a failed confirmation leaves its reviews in its own batch (D30). A version stored from a mapping file has no proposal, and the report says so.
    - Alternative: the version and who confirmed it, only.
    - Reason against: the proposal is where the LLM proposed and the human confirmed. That is the claim the trail exists to show, and it is all logged already.
  - **Confidence** is shown rounded down to one decimal, so 100 % means every cell passed (Kaiser's `Preis`, 2 of 5,175 failing, is 99,9 %). The report says what Confidence is and that the model's self-report is not part of it.
- **What the report says it can't state:**
  - which rule computed the value, and at which code version: rules carry no ID, and runs record no commit;
  - how the value is written in the CSV (decimal comma), which the Exporter decides;
  - for an article the run did not accept, which Rejection hit it, because `reject` events name the row, not the article number;
  - for a run from before #66, whether it accepted the article (`accepted_keys` is `None`) and the price's cells;
  - for a run from before #17, how many rows were held.
- **Scope:** `Netto-EK` only, as the issue asks. The chain's code takes the field as a constant, so another field can follow.
  - Alternative: all 8 exported columns.
  - Reason against: the issue asks for the price, and the price is the only field with cells (#66).
- **Found on the author's store** (scratch copy): the `run` event of B's run of 28.10.2026 has no `held`, so the report shows held rows as not logged for it. Every other payload key the report reads is in every event of that store, which holds no `export_reject` and no `value_review_pending` event.

## Open: next session

Next work: see open GitHub issues.

### Plan (confirmed 08.10.2026, D18)

Plan sessions of 2 h each. Actual hours go into `docs/timelog.md`.

*Filed 09.10.2026:* the plan from here on is tracked as GitHub issues #1–#19, with blocking edges as “blocked by” links; each issue names its plan session. The issues lead, and this section is not updated further. The weeks 3–4 list stays unfiled until the hour-20 review. Decisions D1–D18 and the rules remain authoritative in this file; a new decision is recorded here, not in an issue.

**Week 1, 10 h**

| Session | Content |
|---|---|
| 1 | Ameise spike (D4), outcome recorded |
| 2 | Repo skeleton + data-file guard (check script, hook, CI per D16); Article Record + rule-8 metadata; SQLite; batch ID; provenance record type and writer |
| 3 | Fetch script with SHA-256 pin; hand-check ~30 ground-truth rows against V0926; build the WAGO fixture; WAGO reader |
| 4 | Supplier Mapping store with confirmed state, A's hand-coded mapping stored as confirmed; normalisation (price unit, weight); identifier validation; Rejection |
| 5 | Ameise Exporter, golden file, export validation; 100 % identifier pytest for A |

**Checkpoint, hour 10:** WAGO → Ameise CSV runs end to end.

**Week 2, 10 h**

| Session | Content |
|---|---|
| 6 | Eval metric functions + harness, baseline numbers for A; generator B |
| 7 | Groq adapter with recorded responses (D16); Mapping Proposals + Confidence |
| 8 | CLI Mapping Confirmation flow; Value Review for repaired GTINs |
| 9 | Eval run on A and B; slack |
| 10 | Results report |

**Cut order if the MVP falls behind** (drop from the top):
1. Validator test cases fall back to a list shared with generator B, except GTIN check-digit and leading-zero cases, which stay hand-written from the real identifier literals (D16)
2. Value Review → weeks 3–4
3. LLM proposals for A (measure only B)
4. Fewer ground-truth articles for A

**Weeks 3–4, max. 20 h**, taken in priority order until the hours run out:
1. Rollback command
2. Schema drift detection
3. Real Ameise import, if the spike failed
4. Third Supplier + threshold calibration
5. Confidence via agreement across two runs
6. Log report an owner can read
7. Update the results report
8. Eval in CI with a hosted LLM or LangSmith (tool chosen if the item is reached)
9. Data-file guard on merges: the pre-commit hook runs only on `git commit`, so a clean `git merge` or a `git cherry-pick` of a commit carrying a blocked file gets past it, and CI is the only net (D16, D17: cherry-pick is the obvious route back from the client clone). A `pre-merge-commit` hook covers merges; cherry-pick has no hook point. *Added 20.10.2026 from the PR #20 review; it ranks last and doesn't take precedence over any item above or over the week 1–2 plan.*
10. Batch state held in the database, not only in memory: the one-open-batch guard lives in the `Store` instance, so two stores on the same file can each open a batch, and a run that crashes leaves its batch `status='open'` for good. The rollback command (item 1) needs a batch's status to be trustworthy (D7). *Added 20.10.2026 from the PR #22 review; it ranks last.*
11. Plausibility check on weights: V0926 holds text weights of 150 and 375 kg for WAGO parts, possibly in a different unit. Hard rule 3 and D20 pass them through as they stand, and the ground truth for A records them that way. A check would send implausible weights to Value Review instead of correcting them. *Added 21.10.2026 from the PR #24 review; it ranks last.*
12. Coverage report with branch coverage, used to find untested paths, never as a target. Adopting it amends D16's "No coverage target". *Added 27.10.2026 from #42; it ranks last.*
13. Mutation testing on validation, normalisation and the Ameise Exporter. It needs Linux CI or WSL. A surviving mutant is investigated, never an automatic reason to delete a test. *Added 27.10.2026 from #42; it ranks last.*
14. A friendlier Mapping Confirmation for owners who don't use a terminal: the MVP's is a line-by-line CLI (D30). *Added 28.10.2026 from #16; it ranks last.*
15. GTINs stored as numbers, decided once per Supplier Mapping: the Mapping Confirmation would say that a column's whole numbers are GTINs of a stated length, written as text and padded where shorter, so a Supplier like JUNG, which stores every EAN as a 13-digit number, needs neither a Rejection nor a Value Review item per row. Under D31 a 13- or 14-digit number cell is rejected and only lost leading zeros go to Value Review. *Added 29.10.2026 from #17; it ranks last.*
