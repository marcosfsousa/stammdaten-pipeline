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

5. Run the tests:

   ```sh
   pytest
   ```

   With V0926 in `input/`, this includes the check that A's identifiers come out at 100 % against the ground truth.

## Run

```sh
python -m stammdaten run
```

This takes V0926 to an Ameise CSV under one batch ID (D24). The stages are hash check, read, the confirmed Supplier Mapping, normalisation, validation, upsert, export and export validation. It writes `out/wago_v0926_ameise.csv` and logs every stage to `out/stammdaten.sqlite`, then prints the rows read, accepted, rejected, written and rejected at export. If the file doesn't match the pin, or export validation refuses the CSV, the run exits 1 and the batch is marked `failed`. `python -m stammdaten run --help` lists the options for another file, mapping or output path.

## Data-file guard

`scripts/check_data_files.py` blocks `.xlsx .xls .xlsm .xlsb .ods .csv .tsv .zip .gz .tar .7z .xml .db .sqlite` outside `tests/fixtures/` and `src/stammdaten/eval/ground_truth/` (D16). It runs as the pre-commit hook and as a step in CI. Fetched files go in `input/`, run output in `out/`; both are gitignored.

## Before the repo goes public

- [ ] Run the data-file check over the whole git history, every commit on every branch, not just the current tree (D16).
