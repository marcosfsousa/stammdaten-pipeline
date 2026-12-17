# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral Article Records and exports them as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read. The point is the discipline around reading files: the LLM proposes and a human or a rule confirms, uncertain values stop at review, every run can be traced and rolled back, and the result is measured, not asserted.

## Start of every session

1. Read `docs/decisions.md` for D1–D37 and the rules. Open GitHub issues say what comes next.
2. Read `CONTEXT.md` and use its terms: Supplier, Manufacturer, Article Record, Supplier Mapping, Mapping Proposal, Confidence, Mapping Confirmation, Value Review, Rejection, Batch.
3. The spec is `docs/spec.md`. If implementation shows it is wrong, amend the spec first, in its own commit.

## Where things are

- **Deterministic side:** `reader.py` (`read_xlsx`; repeated headers get their column letter, D34), `mapping.py` (Supplier Mappings, numbered versions, confirmed once, never edited; `Store.confirmed_mapping()` is the rule 2 gate), `validate.py` (identifier and GTIN checks, `repair_gtin`), `normalise.py`, `rows.py` (`process_rows`), `record.py`, `store.py` and `provenance.py` (SQLite, one row per field with its provenance; `Store.atomic()`), `confidence.py` (D29), `confirm.py` (D30), `value_review.py` and `review.py` (D31), `ameise.py` (the Exporter, D23, D34), `pipeline.py` (`run`, D24), `report.py` (the German log report, D37).
- **LLM side** (`llm.py`, `propose.py`, `eval/__main__.py`; held by `tests/test_rule2_imports.py`): `llm.py` is the only module that talks to the model (D28: pinned `openai/gpt-oss-20b`, temperature 0, seed 14, `max_completion_tokens` 8,192, strict JSON schema, no retries), and `propose.py` makes Mapping Proposals (D29). Tests replay recorded responses from `tests/fixtures/groq/`. The key lives in a gitignored `.env` that `.claude/settings.json` denies to the agent.
- **Eval:** `src/stammdaten/eval/` (`metrics.py`, `harness.py`, `generator_b.py`, ground truth and pins in `ground_truth/`); rules in D25 and D32, baselines in `docs/eval-baseline.md`.
- **Suppliers:** A is WAGO V0926 (`scripts/fetch_v0926.py`), B is synthetic (`python -m stammdaten.eval.generator_b`, seed 13, D27), Kaiser (`scripts/fetch_kaiser.py`, D35). Mappings in `src/stammdaten/suppliers/`.
- **Commands:** `python -m stammdaten run | eval | confirm | review | report`, `python -m stammdaten.propose`, `python -m stammdaten.eval` (with the LLM step). The walkthrough is `docs/demo.md`.
- **CI:** the data-file guard, `ruff check src tests scripts` (F811 only), then pytest with `-rsx` and `xfail_strict`. Tests that need V0926 or Kaiser in `input/` are skipped in CI (listed in D16).
- **Line endings:** every text file is LF, enforced on commit by `.gitattributes` (`* text=auto eol=lf`): a CRLF, such as Python's `write_text` writes on Windows, is stored as LF. A fixture that must stay CRLF needs its own `-text` line below that rule, as `tests/fixtures/ameise_golden.csv` has. In Git Bash `grep -c $'\r'` miscounts, so count `b"\r\n"` in bytes.

**For reference:**
- **V0926 through the run:** 30,907 rows read, 30,900 accepted, 7 rejected (`name.missing`: empty `Bezeichung deutsch`), 30,900 written, 0 rejected at export, 676 `export_warning` events for an empty weight. None of the 7 rejected rows is in A's ground truth. One run takes about 75 s.
- **The log.** Stage events in run order: `hash_check` (file, SHA-256, expected, match; a second one with `match: false` if the bytes read differ from the pin), `read` (file, SHA-256, sheet, headers, rows), `mapping` (version, who confirmed it, when), `reject` (file, sheet, row, field, rule, column, raw value), `value_review_pending` (file, sheet, row, supplier, article number, header, column, raw value, proposed GTIN), `normalise` (rows, accepted, rejected, held), `export_reject`, `export_warning`, `export` (file, SHA-256, counts; it names the `.tmp` file), `export_check` (final file, problems), `run` (read, accepted, rejected, held, written, rejected at export). Outside a run, `llm_call` (model, prompt version, request SHA-256, outcome, status, cause, finish reason, request ID, token usage; never the key, prompt or response text), `mapping_proposal` (supplier, prompt version, column, field, Confidence, self-report) and `mapping_proposal_refused` (unknown columns counted, never named; missing and repeated headers by name). A confirmation logs `mapping_review` (supplier, proposal batch, prompt version, column, proposed and chosen field, Confidence, corrected), `mapping_field_set` (field, entry) and `mapping_confirmation` (version, who confirmed it, when, proposal batch). A Value Review logs one `value_review` per decision (supplier, article number, column header, raw value, proposed GTIN, decision, value, who decided, when, the run that held it). The log report, `python -m stammdaten report` (#67, D37), reads these.
- **Known limits.** The reader's (D21): a formula with no cached result reads as empty; one date or stray cell refuses the whole file. A renamed header names a position, so a column inserted before it renames it (D34; schema drift detection, #65). D27 keeps them: B plants no dates, formulas or header block, and no gram weights, and the results report names all four as unplanted. A run that accepts 0 rows writes a header-only CSV that replaces an earlier one (PR #33 review, left as is). Output piped on Windows (e.g. through `!`) shows `Währung` as `W�hrung`: the console encoding, not the data.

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
- **No manufacturer file, and no excerpt of one, is committed (D9, D16).** Fetched files go in `input/`, run output in `out/`; both are gitignored. Only the values D16 lists under "Committed data" are committed.
- **Tests (D16):** strict TDD on the critical path — a bug there could change a value in the Ameise CSV, a log record or an eval number. LLM output quality is measured in `eval/`, never tested.
- **Ground truth for A (D18):** the author types every value from V0926; the agent supplies an empty template and selection criteria, never a row or a value.
- **Branches and PRs:** no commits straight to `main`. Each piece of work gets a branch off `main` named `type/N-short-slug`, where type is `issue`, `fix` or `chore` and N is the issue number when there is one (e.g. `issue/2-repo-skeleton`). Docs that belong to the work, such as a decision amendment, go on the same branch as their own commit; a standalone doc edit gets its own `chore/` branch. The agent reviews the PR (`/review-pr`) and fixes findings with the owner's OK; the owner merges, with a merge commit. If anything about this is unclear, ask instead of assuming.
