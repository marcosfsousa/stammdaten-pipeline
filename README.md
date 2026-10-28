# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral Article Records and exports them as a file JTL-Ameise can import into JTL-Wawi. Every step leaves an audit trail a non-technical owner can read. The design is in `docs/spec.md`, the decisions in `docs/decisions.md`.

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

3. Keep a copy of the WAGO price list V0926 outside the clone. The fetch script pins its SHA-256, so the copy can be identified if the download changes or disappears.

4. Fetch V0926 into `input/`:

   ```sh
   python scripts/fetch_v0926.py
   ```

   It finds the download link on WAGO's page, checks the file name and SHA-256 against the pin, and only then places the file. On a mismatch it stops and places nothing; a file already in `input/` that fails the pin is moved aside to `…V0926.mismatch.xlsx`. Either way, A's ground truth has to be re-checked against the new file first (D16). If WAGO no longer offers V0926, load your copy from step 3 instead: `python scripts/fetch_v0926.py --from <path>\EURO-Preisliste-202620-V0926.xlsx`.

5. Generate the synthetic Supplier B into `input/supplier_b/`:

   ```sh
   python -m stammdaten.eval.generator_b
   ```

   It writes the price list, its ground truth, the rows the rules should reject and the list of planted mess (D27). The same seed always gives the same file; its SHA-256 is pinned in `src/stammdaten/eval/ground_truth/supplier_b.source.toml`.

6. Run the tests:

   ```sh
   pytest
   ```

   With V0926 in `input/`, this includes the check that A's identifiers come out at 100 % against the ground truth.

7. Only for calls to Groq: put the API key in a `.env` file at the repo root (`GROQ_API_KEY=...`; the file is gitignored). So far only `scripts/record_groq.py` reads it. The tests don't need it: they replay responses recorded once from the pinned model. When the pinned model changes, re-record them as described in `tests/fixtures/groq/README.md` (D28).

## Run

```sh
python -m stammdaten run
```

This takes V0926 to an Ameise CSV under one batch ID (D24). The stages are hash check, read, the confirmed Supplier Mapping, normalisation, validation, upsert, export and export validation. It writes `out/wago_v0926_ameise.csv` and logs every stage to `out/stammdaten.sqlite`, then prints the rows read, accepted, rejected, written and rejected at export. If the file doesn't match the pin, or export validation refuses the CSV, the run exits 1 and the batch is marked `failed`. `python -m stammdaten run --help` lists the options for another file, mapping or output path.

## Mapping Proposals

```sh
python -m stammdaten.propose
```

For a Supplier with no confirmed Supplier Mapping, by default B's generated file (setup step for generator B), the model proposes a field for every column (D29). It is one call to Groq and needs `GROQ_API_KEY`, set in the environment or in the gitignored `.env` at the repo root. The command prints the proposals highest Confidence first; Confidence is the share of rows whose cell passes the proposed field's checks. Every proposal is logged to `out/stammdaten.sqlite` under one batch ID. A Supplier that already has a confirmed mapping gets no call and no proposal (rule 2). An answer that doesn't name every column exactly once is refused: the command exits 1 and the batch is marked `failed`. Proposals aren't used until a human confirms a mapping (#16).

## Eval

```sh
python -m stammdaten eval
```

This runs every Supplier against its ground truth (D25), into a fresh store in `out/eval/<timestamp>/`, and prints identifier exact match, mapping accuracy per column and field accuracy per Field Kind. The full results go to `results.json` in the same folder, with the commit they were measured on. The eval exits 1 if identifier exact match is below 100 % for any Supplier, if a Supplier's run is refused, or if its input file is missing. It refuses to start, also with exit 1, in a `--workdir` that already holds a store, or with two Suppliers of one name, since either would score records this run didn't produce. It is manual and never runs in CI.

## Data-file guard

`scripts/check_data_files.py` blocks `.xlsx .xls .xlsm .xlsb .ods .csv .tsv .zip .gz .tar .7z .xml .db .sqlite` outside `tests/fixtures/` and `src/stammdaten/eval/ground_truth/` (D16). It runs as the pre-commit hook and as a step in CI. Fetched files go in `input/`, run output in `out/`; both are gitignored.

## Before the repo goes public

- [ ] Run the data-file check over the whole git history, every commit on every branch, not just the current tree (D16).
