# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral Article Records and exports them as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read. The design is in `docs/spec.md`, the decisions in `docs/decisions.md`, and a walkthrough for presenting it in `docs/demo.md`.

## Setup

1. Create a virtual environment and install the package with its dev tools:

   ```sh
   python -m venv .venv
   .venv\Scripts\Activate.ps1    # Windows PowerShell; Linux/macOS: source .venv/bin/activate
   pip install -e ".[dev]"
   ```

2. Enable the data-file guard as a pre-commit hook:

   ```sh
   git config core.hooksPath .githooks
   ```

3. Keep a copy of the WAGO price list V0926 outside the clone, and one of Kaiser's ZIP or the XLSX inside it. The fetch scripts pin their SHA-256, so the copies can be identified if a download changes or disappears.

4. Fetch V0926 into `input/`:

   ```sh
   python scripts/fetch_v0926.py
   ```

   It finds the download link on WAGO's page, checks the file name and SHA-256 against the pin, and only then places the file. On a mismatch it stops and places nothing; a file already in `input/` that fails the pin is moved aside to `…V0926.mismatch.xlsx`. Either way, A's ground truth has to be re-checked against the new file first (D16). If WAGO no longer offers V0926, load your copy from step 3 instead: `python scripts/fetch_v0926.py --from <path>\EURO-Preisliste-202620-V0926.xlsx`.

5. Fetch Kaiser's price list into `input/`:

   ```sh
   python scripts/fetch_kaiser.py
   ```

   It downloads Kaiser's ZIP and checks it against its SHA-256 pin before opening it. Then it takes out the one XLSX, ignoring the `__MACOSX` entries, and checks that against its own pin, the one the run reads (`src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml`). Only the XLSX is placed; the ZIP is not kept. On a mismatch it stops and places nothing, and a file already in `input/` that fails the pin is moved aside, as for V0926. D35's rules and Kaiser's ground truth then have to be re-checked against the new file (D16). To load your copy from step 3 instead: `python scripts/fetch_kaiser.py --from <path>`, where the file is either `PD_Excel_DE-Kaiser-Preisdaten_20260701.zip` or `Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx`. The arguments are checked first, so an unknown option or a `--from` path that doesn't exist stops the script before anything else happens. A file already in `input/` is checked before `--from` is used: if it matches the pin it is kept and `--from` is not read, and if it doesn't it is moved aside and the script stops, so run it again.

6. Generate the synthetic Supplier B into `input/supplier_b/`:

   ```sh
   python -m stammdaten.eval.generator_b
   ```

   It writes the price list, its ground truth, the rows the rules should reject and the list of planted mess (D27). The same seed always gives the same file; its SHA-256 is pinned in `src/stammdaten/eval/ground_truth/supplier_b.source.toml`.

7. Run the tests:

   ```sh
   pytest
   ```

   With V0926 in `input/`, this includes the check that A's identifiers come out at 100 % against the ground truth.

8. Only for calls to Groq: put the API key in a `.env` file at the repo root (`GROQ_API_KEY=...`; the file is gitignored). It is read by `python -m stammdaten.propose`, by `python -m stammdaten.eval` (the eval with the LLM step) and by `scripts/record_groq.py`. The tests don't need it: they replay responses recorded once from the pinned model. When the pinned model changes, re-record them as described in `tests/fixtures/groq/README.md` (D28).

## Run

```sh
python -m stammdaten run
```

This takes V0926 to an Ameise CSV under one batch ID (D24). The stages are hash check, read, the confirmed Supplier Mapping, normalisation, validation, upsert, export and export validation. It writes `out/wago_v0926_ameise.csv` and logs every stage to `out/stammdaten.sqlite`, then prints the rows read, accepted, rejected, held for Value Review, written and rejected at export. If the file doesn't match the pin, or export validation refuses the CSV, the run exits 1 and the batch is marked `failed`. `python -m stammdaten run --help` lists the options for another file, mapping or output path.

## Mapping Proposals

```sh
python -m stammdaten.propose
```

For a Supplier with no confirmed Supplier Mapping, by default B's generated file (setup step for generator B), the model proposes a field for every column (D29). It is one call to Groq and needs `GROQ_API_KEY`, set in the environment or in the gitignored `.env` at the repo root. The command prints the proposals highest Confidence first; Confidence is the share of rows whose cell passes the proposed field's checks. Every proposal is logged to `out/stammdaten.sqlite` under one batch ID. A Supplier that already has a confirmed mapping gets no call and no proposal (rule 2). An answer that doesn't name every column exactly once is refused: the command exits 1 and the batch is marked `failed`. Proposals aren't used until a human confirms a mapping (next section).

## Mapping Confirmation

```sh
python -m stammdaten confirm --supplier B --by <your name>
```

A human reviews the Supplier's Mapping Proposals from its latest finished proposal batch (`--proposals <batch>` picks another) and confirms its Supplier Mapping (D30). It reads what the proposal run logged and makes no LLM call. The proposals are asked highest Confidence first: Enter accepts one, or type another field, `net_purchase_price.per` or `none`. Where two columns are left on one field, you pick one. Each field no column fills gets `constant <value>` (then `rule` or `lookup`), `same_as <field>` or `missing`; for B that is `weight_unit`, `constant kg`, `rule`. After a summary, only `y` stores the mapping as confirmed by `--by`, with the time. Anything else, or ending the input, stores nothing, and the command exits 1. Every answer is logged per proposal, so the eval can count corrections per Confidence band. A Supplier that already has a confirmed mapping is refused before the first question (rule 7).

Then B runs like A, with the mapping confirmed in the store instead of a mapping file:

```sh
python -m stammdaten run --supplier B --input input/supplier_b/B-Preisliste-seed13.xlsx --pin src/stammdaten/eval/ground_truth/supplier_b.source.toml --stored-mapping --out out/supplier_b_ameise.csv
```

On seed 13 it reads 400 rows, accepts 361, rejects 34, holds 5 for Value Review and writes 361. A second `python -m stammdaten.propose` for B makes no call, since B's mapping is confirmed.

## Value Review

```sh
python -m stammdaten review --supplier B --by <your name>
```

A GTIN that a number cell stored without its leading zeros (`212345678909` for `0212345678909`) is padded back to 13 digits by a rule, but the check digit can't confirm the padding, so its row is held: it isn't stored and isn't in the CSV (D31). The run says how many rows it held. Only a whole number of 12 digits or fewer is repaired; a 13- or 14-digit number, or one in scientific notation, is still rejected.

The command shows each held row of the Supplier's latest finished run: its cell, the number it holds and the repair. Answer `a` to accept the repair, `edit <GTIN>` for another padding of the same digits (a GTIN-12 or GTIN-14), or `r` to reject the row. After a summary, only `y` records the decisions with your name and the time; anything else, or ending the input, stores nothing, and the command exits 1. Each decision is stored once and never changed.

Then run B again with the same command as above. The run applies the stored decisions: on seed 13 it accepts 366, rejects 34, holds 0 and writes 366. A later run of the same file asks nothing new; a changed cell is asked again.

## Log report

```sh
python -m stammdaten report --supplier B --article 22/2K
```

The log report says, for an owner who doesn't read the database, what a run did and where one article's `Netto-EK` came from (D37). It is German (D15 amendment) and built by code from the log only, with no model. It writes nothing.

- **The run:** by default the Supplier's latest finished run; `--batch <id>` names another. The report shows who started it, the file read and its SHA-256 against the pin, the mapping version and who confirmed it, the counts, and Rejections and export warnings by rule.
- **The article** (`--article <supplier article number>`): the value as it stood after that run, its file, sheet and cell, the price and Preiseinheit cells as read, the run that wrote it, and the mapping behind it. If the mapping was confirmed from a proposal, the report also shows the model, each column's Confidence and whether the human kept the proposed field. If a link isn't in the log, the report says so: the rule and code version behind the value are never logged.
- `--out bericht.md` writes the report to a file (UTF-8). Printed on a Windows console, umlauts may show wrong; the file is right.

## Eval

```sh
python -m stammdaten.eval      # with the LLM step: one Groq call per Supplier, needs the key
python -m stammdaten eval      # without it: every Supplier runs on its mapping file
```

Both run A (WAGO V0926, `python scripts/fetch_v0926.py`), B (`python -m stammdaten.eval.generator_b`) and Kaiser (`python scripts/fetch_kaiser.py`) against their ground truth (D25, D32, D35), into a fresh store in `out/eval/<timestamp>/`. A Supplier whose input is missing fails the eval, and the summary names the command that gets it.

- **With the LLM step,** each Supplier's file is proposed (D29), then confirmed from its mapping file (`src/stammdaten/suppliers/`) by a scripted human logged as `eval:<by>`, and run on the stored mapping. Mapping accuracy compares the proposal with the mapping file, and corrections are counted per Confidence band from the confirmation's `mapping_review` events, `none` proposals apart (D30). The model, prompt version, request ID and tokens of each call are recorded with the numbers.
- **Without it,** mapping accuracy is 100 % by construction, and corrections per band are not measured.
- **Either way,** rows held for Value Review are decided from the ground truth (accept, another padding, or reject), recorded as `eval:<by>`, and the run repeated. The share of rows held, the items whose repair needed correcting, and B's Rejections against `expected_rejections.csv` are reported. Kaiser's Rejections are not matched row by row: a local-only test holds their counts (D35 note of 13.11.2026).

The summary shows identifier exact match, mapping accuracy per column and field accuracy per Field Kind next to these. The full results go to `results.json` in the same folder, with the commit they were measured on. The eval exits 1 if identifier exact match is below 100 % for any Supplier, if a Supplier's proposal, confirmation or run is refused, or if an input file is missing; the Rejections and the other metrics are reported, not gated. It refuses to start, also with exit 1, in a `--workdir` that already holds a store, or with two Suppliers of one name, since either would score records this run didn't produce. It is manual and never runs in CI.

The measured numbers are in `docs/eval-baseline.md`, and what they show and don't show is in the results report, `docs/results.md`.

## Data-file guard

`scripts/check_data_files.py` blocks `.xlsx .xls .xlsm .xlsb .ods .csv .tsv .zip .gz .tar .7z .xml .db .sqlite` outside `tests/fixtures/` and `src/stammdaten/eval/ground_truth/` (D16). It runs as the pre-commit hook and as a step in CI. Fetched files go in `input/`, run output in `out/`; both are gitignored.

## Before the repo goes public

- [x] Run the data-file check over the whole git history, every commit on every branch, not just the current tree (D16). Done on 14.12.2026: the script's `is_blocked` was applied to every path of every commit reachable from a local or GitHub ref, and none is blocked. One probe commit, `cbdf3ac` (synthetic, 16 bytes, made to prove the guard blocks it), is still served by GitHub without a branch. It is accepted.
