# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral Article Records and exports them as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read. The point is the discipline around reading files: the LLM proposes and a human or a rule confirms, uncertain values stop at review, every run can be traced and rolled back, and the result is measured, not asserted.

Updated at the end of each session (spec, "Working method").

## Start of every session

1. Read `docs/decisions.md` for D1–D20 and the rules. Open GitHub issues say what comes next; `docs/timelog.md` (local only) says how many hours are logged.
2. Read `CONTEXT.md` and use its terms: Supplier, Manufacturer, Article Record, Supplier Mapping, Mapping Proposal, Confidence, Mapping Confirmation, Value Review, Rejection, Batch.
3. The spec is `docs/spec.md`. If implementation shows it is wrong, amend the spec first, in its own commit.

## Current state

The box started on 19.10.2026. Plan session 1, the Ameise spike, is done (D19, issue #1 closed): no real import, so the Exporter is built against `docs/ameise-format.md`, and a real import stays item 3 on the weeks 3–4 list. Plan session 2 is done (20.10.2026). It covered #2, the repo skeleton (PR #20), with the data-file guard widened in PR #21 (D16 amendment). It also covered #3, Article Records with batch ID and provenance (PR #22). The record has 10 fields, because D8 was amended to add `weight_unit`. The store keeps one row per field and writes each field together with its provenance record, atomically. Batch state held in the database, not only in memory, is item 10 on the weeks 3–4 list, and a weight plausibility check is item 11 (from PR #24). Closing #3 also unblocked #8, which belongs to session 4. The plan is filed as GitHub issues #1–#19 (`ready-for-agent`, except #5, which is `human`); work the issues whose blockers are all closed.

**Plan session 3 is in progress** (21.10.2026, 1.5 of its 2 h logged). #4 is done (PR #23): `scripts/fetch_v0926.py` places V0926 in `input/` only if its file name and SHA-256 match the pin, which was anchored to the author's browser download. #5 is done (PR #24): 31 rows of A's ground truth, typed by the author, in `src/stammdaten/eval/ground_truth/wago_v0926.csv`, and D20, the normalisation rules for A. **Next: #6, the WAGO fixture, then #7, the WAGO reader**, both still in session 3. Only 0.5 h is left, so the session will slip; the cause is in the timelog. What #6 and #7 need from #5:

- **Fixture quirks beyond #6's list.** V0926 also has about 675 empty weights and 50 weights stored as text, none with a decimal separator, some implausible such as 150 and 375 kg (D20). Put both kinds in the fixture. Its weights must carry float noise: the ground truth can't cover noise, because Excel hides it (ground-truth README, criterion 3).
- **The fixture's identifiers come from the ground-truth CSV, not from V0926** (#6). D18 still holds: never change a ground-truth value to match reader output.
- **Rounding basis (D20).** A weight is rounded from the shortest decimal that reads back as the stored float (`repr`), not from `Decimal(float)`: 0.0045 must give `0.005`. Rounding is normalisation's job; the reader in #7 hands on each cell's value verbatim: a number cell as the float it is, not a string formatted from it, and a text cell as its text.

This machine has a JTL-Wawi 2.1.3 test instance (company database `eazybusiness`, synthetic data only). Its Windows services are set to start automatically (checked 19.10.2026): the two JTL.MessageBroker (EventBus) services, JTL-ServiceBridge, SQL Server (JTLWAWI) and its CEIP telemetry service. Set them to manual start. A reference copy of V0926 is kept outside the clone, at `C:\Users\Work\Documents\stammdaten-reference\` (README setup step 3); `python scripts/fetch_v0926.py --from <that path>\EURO-Preisliste-202620-V0926.xlsx` loads it if WAGO's download changes or disappears.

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
