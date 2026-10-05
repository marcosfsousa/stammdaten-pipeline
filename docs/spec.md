# Supplier product data to JTL-Ameise: PoC spec

**Status:** draft for discussion. Items under "Open questions" are not decided. Settle them together before building the part they affect.
**Last updated:** 23.09.2026

## Goal

A pipeline that takes supplier product data in mixed formats and turns it into validated article records, exported as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read.

The interesting part isn't reading files. It's the discipline around it:

- The LLM proposes and a human or a rule confirms. The model never creates or changes an identifier.
- Uncertain values stop at a review step instead of flowing silently into the shop.
- Every run can be traced and rolled back.
- The result is measured, not asserted.

## Who has this problem

Small German online retailers on JTL-Wawi who sell products from many manufacturers. Each manufacturer sends data differently: Excel price lists, PDF datasheets, product pages, catalogues. The same field goes by different names, e.g. "Art.-Nr.", "HAN", "Bestellnummer", "Manufacturer Number". Today someone maps and retypes this by hand.

The demo uses public manufacturer data only. It contains no data from any client or prospect.

## Non-goals

- A general product information management system.
- An OCR engine, or training a model.
- Scheduled production automation. Runs are started and watched by a person.
- Shop features beyond producing the import file: SEO texts, pricing strategy, marketing.
- A dependency on any agent framework.

## Hard rules

These hold regardless of how the open questions are settled.

1. **Identifiers are copied, never generated.** Article numbers, manufacturer part numbers and GTINs come verbatim from the source and are checked against format rules, including the GTIN check digit. If the model's output contains an identifier that isn't in the source, the row is rejected.
2. **Deterministic backbone.** Normalisation, validation, upsert and export are plain code. The LLM works only before the point where both paths converge.
3. **Missing stays missing.** A field the source doesn't contain is empty and flagged. It's never filled with a plausible guess.
4. **Row-level rejection.** An error in an import-critical field blocks the whole row, not the run.
5. **Every run has a batch ID.** All changes from a run can be undone together.
6. **The log is written by code.** Provenance is recorded deterministically at each stage, never summarised by a model.
7. **One mapping confirmation per supplier.** A human confirms how a supplier's columns map to the schema once. The confirmed mapping is stored and reused until the supplier's format changes.
8. **Per-field metadata from v1.** Every output value carries its source, its kind and a confidence. Kinds: read verbatim, derived by a rule, coded from a lookup, or interpreted by the model.

## Pipeline

```
raw file
  -> duplicate check (file hash)
  -> store immutable copy
  -> parse / extract
       structured (Excel, CSV): rows are already rows
       unstructured (PDF, web): extract text, LLM proposes candidate rows
  -> field mapping
       proposal -> validity check -> human confirmation (first time per supplier)
       -> store as supplier-specific mapping
  -> schema drift check against the stored mapping
  -> value normalisation
  -> upsert into the article store
  -> export (Ameise CSV first)
  -> export validation
  -> run log (provenance, counts, errors, approvals, versions)
```

Structured and unstructured sources converge at the mapping step. Everything after it is shared and deterministic.

## Division of work

| Deterministic | LLM |
|---|---|
| Parsing Excel and CSV | Proposing column-to-field mappings for an unknown supplier |
| Copying and validating identifiers | Extracting structure from unstructured text |
| Unit, price and number normalisation | Nothing else in the first version |
| Detecting schema drift | |
| Upsert, export, export validation | |
| Writing the log | |

If a later step seems to need the model, that's a decision to record, not a default.

## Output

The pipeline keeps one neutral internal article record. Exporters sit on top of it.

- **JTL-Ameise CSV** is the first exporter and the reason the demo is interesting to a JTL retailer.
- **JSON or plain CSV** are nearly free once the internal record exists. They make the pipeline usable without JTL.

The exact Ameise column set and value rules come from JTL's documentation. How far to validate against a real JTL-Wawi is open, see below.

## Audit log

Per run:

- batch ID, start and end, who started it, status
- input files with hash and storage location
- mapping version per supplier and whether a human confirmed it, who and when
- model name and version, prompt version, per LLM call
- rows read, accepted, rejected, sent to review, inserted, updated
- per rejected row, the field and the rule that failed
- review decisions: accepted, edited, rejected, by whom
- generated files with hash

The log has two readers: a developer debugging a run and an owner asking "why is this price in my shop". Both should find their answer without reading code.

## Evaluation

The evaluation exists before the LLM step, so the first model-based version is measured against a baseline from day one.

- **Baseline:** hand-coded mapping for one supplier. Sets the floor.
- **Ground truth:** a hand-checked set of articles from the sample suppliers. Its size is open.
- **Metrics, first cut:**
  - identifier exact match. Anything below 100 % is a bug, not a score
  - mapping accuracy per column
  - field accuracy per kind
  - share of rows sent to review, a proxy for the human workload
  - share of review items that actually needed correction, which checks whether confidence means anything
- **Regression:** re-run the set on every model or prompt change and compare.

In a real client pilot, the retailer's existing JTL-Wawi articles would be the ground truth. That's out of scope for the public demo.

## Suggested increments

This follows the order of risk. Each increment ends with something that runs.

1. One clean Excel price list, hand-coded mapping, a valid Ameise CSV. Proves the export, the biggest unknown.
2. LLM mapping proposals, identifier validation, drift detection, stored mappings per supplier.
3. Provenance log, row rejection, review step, batch rollback.
4. A second and third supplier with different layouts. Calibrate thresholds. Write up results.
5. Optional: PDF datasheets as an unstructured source.

## Open questions

Discuss these together before the increment that needs the answer.

1. **Target article schema.** Which fields make up the internal record for the demo? Minimum set vs. what Ameise can take.
2. **Ameise validation depth.** Validate against the documented format only, or install a local JTL-Wawi test instance and prove a real import? Recommendation: try the install, time-boxed to half a day. A real import is the strongest claim the demo can make. If the install drags on, fall back to the documented format.
3. **How mappings are proposed.** A synonym table first with the LLM only for unknown columns, or the LLM proposing everything with the table as a check?
4. **What confidence means here.** Rule outcomes, model self-report, agreement between two runs or two models, or a mix. It has to be defined and then tested for whether it predicts errors.
5. **Review step.** A minimal local web page, a CLI, or batched email approval as in the original concept? It should stay deliberately plain either way.
6. **Storage.** SQLite for the demo, Postgres later? No vector database in the first version. Revisit only if fuzzy matching becomes necessary, see question 10.
7. **Models.** Hosted API, local open-weight models, or both behind one interface? This affects cost, setup and the data-privacy story for clients.
8. **Sample data.** Which manufacturers and product category? Price lists and datasheets are the manufacturers' copyrighted files, so how are they fetched and kept out of the public repo?
9. **PDF in the first cut or later.** The increment plan puts it last. Is that the right call for a demo?
10. **Matching without a shared identifier.** If a product page or catalogue entry lacks a part number or GTIN, how are records joined? Probably candidate matching plus confirmation. Only needed if the sample data shows the gap.
11. **Stale data.** Detecting discontinued articles and proposing removal with approval. In the demo or later?
12. **Agent-framework readiness.** Each stage as a plain callable step with logged inputs and outputs, so an agent framework could use it later. How much of that shape to build now vs. keep in mind?
13. **Repo layout.** One package with the eval set as a first-class module, or eval as a test subtree?
14. **Language.** UI texts, log messages and docs in German, English or both? The end users are German retail staff.

## Working method

- Decisions go into `docs/decisions.md` with date, alternatives and reason.
- If implementation shows the spec is wrong, amend the spec first, in its own commit.
- A `CLAUDE.md` at the repo root holds the goal, the hard rules and the open questions, and is updated at the end of each session.
