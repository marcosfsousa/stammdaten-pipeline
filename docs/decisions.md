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
- *The week-by-week plan is still a draft. See "Open" below.*

**D3. Definition of done.**
- Required: an end-to-end pipeline on at least one Supplier producing an Ameise CSV, eval numbers, a written results report, and a minimal audit log and review step.
- Nice-to-have: a real JTL-Wawi import, a demo walkthrough.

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

### Data and evaluation

**D9. Two Suppliers in the MVP: real A and synthetic B [OQ8].**
Alternatives: one Supplier; three Suppliers.
Reason: B is the "unknown supplier" case that gives the LLM step meaning.
- **A = WAGO price list:** public XLSX, one header row, consistent part-number format. Hand-coded baseline and proof of the export path. About 30 hand-checked articles as ground truth.
- **B = synthetic, generated from a seed by a script, not by an LLM:** keeps the generator's habits out of the model under test. The ground truth is exact and free, and there is no copyright question. The planted mess is modelled on the real Kaiser and JUNG files: mixed part-number formats (dots, slashes, spaces), EANs stored as numbers, some in scientific notation, a few wrong check digits, decimal-comma prices, pack units, gaps. No EAN-8, because none of the real files contains one. GTINs come from the GS1 restricted-circulation prefix (2…).
- Caveat for the write-up: the eval measures only the mess that was planted.
- Manufacturer files are fetched by a script and stay out of the repo.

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
- Review step: CLI [OQ5].

## Open: next session

1. **Test policy:** define what earns a test. This has to be settled before the first pipeline code (session 2 in the draft plan).
2. **Confirm the week-by-week plan** below. This is the actual timebox outcome.

### Draft plan (not confirmed)

Sessions of 2 h each.

**Week 1, 10 h**

| Session | Content |
|---|---|
| 1 | Ameise spike (D4), outcome recorded |
| 2 | Repo skeleton, Article Record + metadata, SQLite, batch ID |
| 3–4 | WAGO reader, hand-coded mapping, normalisation (price unit, weight), identifier validation, Rejection, Ameise Exporter + export validation |
| 5 | Ground truth A (~30 articles), eval harness, baseline numbers |

Checkpoint at the end of week 1: WAGO → Ameise CSV runs end to end, and the baseline numbers exist.

**Week 2, 10 h**

| Session | Content |
|---|---|
| 6 | Generator for synthetic B |
| 7 | Groq Mapping Proposals + Confidence |
| 8 | CLI Mapping Confirmation, stored Supplier Mapping, Value Review for repaired GTINs |
| 9 | Structured provenance log, eval run on A and B |
| 10 | Results report |

**Cut order if the MVP falls behind** (drop from the top):
1. Value Review → weeks 3–4
2. LLM proposals for A (measure only B)
3. Fewer ground-truth articles for A

**Weeks 3–4, max. 20 h**, taken in priority order until the hours run out:
1. Rollback command
2. Schema drift detection
3. Real Ameise import, if the spike failed
4. Third Supplier + threshold calibration
5. Confidence via agreement across two runs
6. Log report an owner can read
7. Update the results report
