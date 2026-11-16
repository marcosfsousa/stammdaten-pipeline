# Results report

> *Note of 16.11.2026:* this report stays as written at plan session 10 and is not updated in the extension; the update (#69) is deferred (D36 in [`decisions.md`](decisions.md)). The real import of Supplier A is written up in [`ameise-format.md`](ameise-format.md) (*Wawi setup for the import*, *Import behaviour*) and in the D19 and D23 amendments of 10.11.2026. The demo walkthrough, the extension's goal (#68), is [`demo.md`](demo.md). What is deferred past the box is listed in D33 and D36. Where this report and those differ, they are the later record.

The written results report that the Definition of Done requires (D3). It covers what was built, the eval numbers for Suppliers A and B against the baseline, what the numbers don't show, and which parts of the Definition of Done are met. Written on 29.10.2026, plan session 10 (#19).

The full eval tables, with batch IDs, request IDs and the checks run against a second source, are in [`eval-baseline.md`](eval-baseline.md). The rules behind every number are D25 and D32 in [`decisions.md`](decisions.md).

## What was built

A pipeline that reads a Supplier's Excel price list, maps its columns to a 10-field Article Record (D8), validates and normalises each value, holds uncertain values for a human, and exports the accepted records as a CSV for JTL-Ameise. Every step writes its own log records to SQLite.

| Step | Command | Side |
|---|---|---|
| Propose a Supplier Mapping (one LLM call, headers only) | `python -m stammdaten.propose` | LLM |
| Confirm it, once per Supplier, by a named human | `python -m stammdaten confirm` | deterministic |
| Run: pin check, read, normalise, reject, hold, upsert, export, export check | `python -m stammdaten run` | deterministic |
| Decide held values (repaired GTINs) | `python -m stammdaten review` | deterministic |
| Eval on A and B, with or without the LLM step | `python -m stammdaten.eval`, `python -m stammdaten eval` | both |

**How the hard rules hold in the code:**

1. **Identifiers are copied, never generated.** Article numbers, manufacturer part numbers and GTINs are read from their cells and checked, including the GTIN check digit. An identifier in a number cell is rejected, because a number cell can't be trusted to hold all of its digits. The one repair is a GTIN that lost its leading zeros as a number. It is padded back only if the padded value passes the check digit, and a human decides it (D31).
2. **Deterministic backbone.** The LLM proposes a mapping and nothing else. One module (`llm.py`) talks to the model. Within the package, only the proposal command and the eval with the LLM step may import it, and a test fails if any other package module reaches it, directly or through another module. Outside the package, `scripts/record_groq.py` imports it to record test responses. The run makes no LLM call; a test runs it with sockets disabled. No value in a record carries the kind "interpreted by the model": in the eval database, every provenance record is `verbatim`, `rule` or `lookup`.
3. **Missing stays missing.** An empty cell stays empty in the record and is counted as missing by the eval. The Exporter writes an empty weight or price with a warning event (D23).
4. **Row-level rejection.** An invalid import-critical field rejects its row, with one event per failing field (D22). The run goes on.
5. **Every run has a batch ID.** It tags every write. *Thin version (D7): there is no rollback command.*
6. **The log is written by code.** Stage events and per-field provenance are written by the stage that did the work. *Thin version (D7): there is no report an owner can read.*
7. **One Mapping Confirmation per Supplier.** A confirmed mapping is stored once and reused. A second confirmation is refused.
8. **Per-field metadata.** Every value is stored with its source (the cell, where there is one), its Field Kind and a confidence, and every write is tagged with the run that made it.

Two Suppliers: **A** is WAGO's public price list V0926 (30,907 rows), with 31 articles of ground truth typed by hand. **B** is synthetic: 400 rows generated from a seed, modelled on the mess in real Kaiser and JUNG price lists, with exact ground truth (D9, D27).

## Eval numbers

Two eval runs:
- A's baseline on commit `544eac8`, with the mapping coded by hand (26.10.2026);
- A and B with the LLM step on commit `13a618e` (29.10.2026). Model `openai/gpt-oss-20b`, prompt `column-mapping/1`, one call per Supplier.

| Metric | A, baseline | A, LLM step | B, LLM step |
|---|---|---|---|
| Identifier exact match (the gate) | 31/31 | **31/31** | **366/366** |
| Mapping accuracy per column | 21/21, by construction | **15/21 (71.4 %)** | 12/12 |
| Field accuracy, verbatim | 62/62 | 62/62 | 2,165/2,165 |
| Field accuracy, derived by a rule | 89/89 | 89/89 | 1,055/1,055 |
| Field accuracy, coded from a lookup | 31/31 | 31/31 | none in B |
| Field accuracy, missing | 4/4 | 4/4 | 74/74 |
| Rows sent to Value Review | not measured | 0/30,907 | 5/400 (1.25 %) |
| Value Review items needing correction | not measured | none held | 0/5 |
| Expected Rejections | no file for A | no file for A | 34/34, none missing, none unexpected |
| Proposals corrected, Confidence [0, 0.5) | not measured | 1/1 | 0/0 |
| Proposals corrected, Confidence [0.5, 0.9) | not measured | 0/0 | 0/0 |
| Proposals corrected, Confidence [0.9, 1.0] | not measured | **5/12** | 0/10 |
| Proposals corrected, proposed as `none` | not measured | 0/8 | 0/2 |

**Rows.** A: 30,907 read, 30,900 accepted, 7 rejected (no German name), 30,900 written. B: the first run accepted 361, rejected 34 and held 5. The eval accepted all 5 repairs, and the second run accepted 366, rejected 34, held 0 and wrote 366. Nothing was rejected at export in either Supplier.

**What the numbers show.**
- **Identifiers are exact on both Suppliers.** Any miss would be a bug, not a score.
- **The model mapped B fully and A partly.** B's 12 columns were all right. On A, 6 of 21 were wrong:
  - the English and French names were proposed as `name`;
  - `Preiseinheit` and both pack-unit columns were proposed as `unit`;
  - the customs tariff number was proposed as `manufacturer_part_number`.
- **Every wrong proposal was corrected at confirmation, and none reached a record.** In the eval that holds by construction: the confirming human is scripted from the mapping truth (D32). So A's field accuracy with the LLM step equals its baseline, and how often a real human would catch these errors is not measured.
- **Confidence doesn't separate right from wrong proposals on A.** 5 of the 12 proposals in the top band were wrong:
  - for text fields (name, unit), Confidence measures only how often a column is filled (D29);
  - a customs tariff number passes the identifier format check.

  Only one column, `UVPE`, which is mostly empty, fell into the lowest band. On B every proposal was right, so B's bands say nothing either way. Today the Mapping Confirmation is the safeguard; the Confidence bands are not.
- **Value Review:** B's 5 held rows are the 5 GTINs planted with a lost leading zero, and all 5 repairs were right. A's run held no row.

## Limits

**The eval measures only the mess planted in B (D9).** B is generated, not collected. It contains the 22 kinds of mess listed in `mess.json`, plus two planted columns the list leaves out because no validator test covers them: `EAN Karton`, a pack-level EAN planted as a trap for the column mapping, and `Warengruppe`, noise. The model proposed both as `none`, which was right. The 22 kinds include:
- part numbers with dashes, dots, slashes, spaces or a leading zero;
- EANs stored as numbers, in scientific notation, with a wrong check digit or with a lost leading zero;
- decimal-comma prices and pack prices;
- weights stored as text or with float noise;
- unit variants;
- missing GTINs, manufacturer part numbers, manufacturers, names, prices and weights.

B's 100 % numbers say that the pipeline handles these. They say nothing about mess it doesn't contain. **Not planted in B (D27):**
- **dates** (the reader refuses a file with a date cell, D21);
- **formulas** (a formula saved without its result reads as empty, D21);
- **a header block above the column names** (the reader takes row 1 as the header);
- **gram weights** (B's weights are in kg only).

There are also no EAN-8 codes, because none of the real files had one (D9).

**Price accuracy is measured on B only (D16).** A's ground truth holds identifiers, manufacturer, unit and weight, but no price and no name. Price lists are commercially sensitive, and their prices drift. So A's field accuracy says nothing about prices.

**Other limits:**
- **One call per Supplier is one sample.** It doesn't measure the model. A new call can propose differently, so a rerun is a new sample, not a reproduction. Comparing a larger model is left for later (D28).
- **Field accuracy doesn't measure the proposal.** In the eval, a scripted human corrects every wrong column from the mapping truth before the run (D32). The field numbers measure the deterministic pipeline under a correct mapping.
- **A's baseline mapping accuracy is 100 % by construction.** The proposal and the confirmed mapping are the same file (D25).
- **A's ground truth is 31 articles out of 30,907.** The articles were picked by 9 selection criteria, not drawn at random.
- **Value Review covers only repaired GTINs.** No other kind of uncertain value is held for a human.
- **The eval was measured on `13a618e`.** Since then the eval harness has changed only in how it handles an unusable input file (PR #52 review). A run that finds every input file usable is unaffected.
- **No real import into JTL-Wawi.** The Exporter writes the format documented in `ameise-format.md` (D19). Parts of that format are marked UNCONFIRMED, and no CSV from this pipeline has been imported into Wawi yet.

## Definition of Done (D3)

| Item | Status | Evidence |
|---|---|---|
| End-to-end pipeline on at least one Supplier producing an Ameise CSV | **Met**, for A and B | `python -m stammdaten run`; A writes 30,900 rows, B 366 |
| Eval numbers | **Met** | The table above; `eval-baseline.md` |
| A written results report | **Met** | This document |
| Minimal audit log | **Met**, as the thin version of D7 | Stage events and per-field provenance in SQLite, readable with `sqlite3`. **Missing:** a log report an owner can read without a database tool. The spec's audit log asks that the owner find answers "without reading code", and today that isn't possible without SQL. The spec also asks for rows inserted and updated: a run logs rows written, with no split, which can only be derived from the provenance records. |
| Minimal review step | **Met** | `confirm` (Mapping Confirmation) and `review` (Value Review), both in the CLI |
| *Nice-to-have:* a real JTL-Wawi import | **Not done** | D19: the spike found no working import; weeks 3–4 item 3 |
| *Nice-to-have:* a demo walkthrough | **Not done** | Not planned in weeks 1–2 |

**Hours:** 15.25 h were logged over plan sessions 1–9, against 18 h planned for them, with no slip. This report is session 10 of the 20 h MVP plan. The hard cap is 40 h (D2).

## Next

The weeks 3–4 list in `decisions.md` takes these up in priority order. These items answer the limits above:
- item 1: a rollback command (rule 5 in full);
- item 2: schema drift detection;
- item 3: a real Ameise import;
- item 4: a third Supplier, with thresholds calibrated on it;
- item 5: Confidence by agreement across two runs, the most direct answer to the Confidence finding on A;
- item 6: a log report an owner can read (rule 6 in full);
- item 7: an update of this report.
