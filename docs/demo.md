# Demo walkthrough

A walkthrough of what this project can show, for someone presenting it. It runs three Suppliers on this machine, in a store of its own, and points to the record wherever a claim isn't shown live. It was written as the closing piece of the project's planned work (D36, #68).

## What it shows, and what it doesn't

It shows:

- **A real import into JTL-Wawi, as recorded.** Supplier A's CSV from this pipeline was imported into a test JTL-Wawi twice (#56, #57). The walkthrough states the counts from the write-up, not from a live import.
- **A Supplier beyond the planted mess.** Kaiser is a real, public price list with 57 columns, a repeated header, gram weights and two rows priced `auf Anfrage`. Its mapping is proposed by the model live, and a human confirms it.
- **A human deciding uncertain values.** B holds 5 rows whose GTINs a rule repaired, until a human decides them.
- **A trail an owner can follow.** The log report (D37) says, in German, what a run did and where one article's `Netto-EK` came from, built by code from the log only.

It doesn't show, and the presenter shouldn't claim:

- **That a run can be undone.** Every write carries its run's batch ID, but there is no rollback command (D7, D33). Rule 5 is still the thin version.
- **What the buyer pays.** `Netto-EK` holds the price from the price list: for A its list price, which its header states, and for Kaiser the price per `Preismengeneinheit` with no metal surcharge added (D20, D35). Neither is what a buyer pays.
- **That the model's proposal is reproducible.** One proposal is one sample (`docs/results.md`, *Limits*). A live proposal may differ from the recorded one.
- **That the eval measures real mess.** The eval measures only the mess planted in B, and price accuracy on B only (D16, D27). The numbers are in `docs/eval-baseline.md`, and their limits in `docs/results.md`.

## Before the demo

1. Setup as in the README: steps 1 (environment), 4 (V0926), 5 (Kaiser), 6 (B) and 8 (the Groq key in `.env`, for Kaiser's proposal).
2. The walkthrough uses its own store, `out/demo/stammdaten.sqlite`, and writes its CSVs to `out/demo/`. Every command below names them, so the default store, `out/stammdaten.sqlite`, and the CSVs in `out/` are never touched. If `out/demo/` is left from a rehearsal, move it aside first: Kaiser's confirmation is refused in a store where Kaiser is already confirmed (rule 7).
3. Wawi isn't needed. The import is shown from the record.

Commands are written for the repo root, with the virtual environment active. Replace `<name>` with the presenter's name: a run without `--by` is logged under the computer's user name, and the report shows that name. Run `confirm` and `review` in a terminal of their own, since they ask questions.

## 1. Supplier A: WAGO to an Ameise CSV, and what Wawi did with it

```sh
python -m stammdaten run --by <name> --db out/demo/stammdaten.sqlite --out out/demo/wago_v0926_ameise.csv
```

A runs on its mapping file (`src/stammdaten/suppliers/wago_v0926.toml`), confirmed by the author on 22.10.2026. The run checks the file against its pin, reads it, normalises and validates every field, and writes the CSV only after the export check passes. It takes about 75 seconds and prints: 30,907 rows read, 30,900 accepted, 7 rejected (an empty name), 0 held, 30,900 written, 0 rejected at export.

**The import, as recorded** (`docs/ameise-format.md`, *Import behaviour*; D19 and D23 amendments of 10.11.2026). This CSV was imported into the test JTL-Wawi 2.1.3 with JTL-Ameise, import type *Artikelstammdaten*, matching on *Artikelnummer (Lieferant)*:

- **First import** (10.11.2026): `30890 Artikel importiert!`, `10 Artikel aktualisiert!` (the 10 rows imported first). Wawi then held 30,900 of A's articles, every exported field stored as written, except 676 empty weights, stored as 0, and 21 names longer than 255 characters, cut. The Exporter now warns about both: the run above logs 676 empty-weight warnings and 21 `name.cut_at_255` warnings, the same counts.
- **Second import of a byte-identical CSV** (11.11.2026): 0 imported, 30,900 updated, and Wawi still held 30,900 articles.
- **What Wawi needed first** (*Wawi setup for the import*):
  - **The country, stored by name.** The company's and the default warehouse's country were both changed from `Germany` to `Deutschland`. The warehouse change alone didn't remove the defect, and the company change alone was never tested, so whether it would have is UNCONFIRMED.
  - **A category.** Wawi had none, so every row was refused until `Import WAGO` was created and set as the template's default category.
  - **Supplier and Manufacturer.** `WAGO GmbH` was created by hand as both; the supplier dialog's required postal code and city were filled with test values. Whether Ameise matches the Manufacturer's name case-sensitively is not confirmed.
  - **A database login.** Ameise connects as a dedicated SQL login, `ameise_test`, with `db_owner` on `eazybusiness`.

## 2. Kaiser: a real price list, proposed by the model, confirmed by a human

Kaiser's price list has 57 columns. In the walkthrough its mapping comes from the store, not from a file: the model proposes a field for every column, and a named human confirms.

**Propose.** One call to the pinned model on Groq's hosted API (D14). It sends the headers only, never a cell value (D29): a fixed instruction naming the record's 10 fields, then `"Column headers: " + json.dumps(headers, ensure_ascii=False)` (`messages()` in `src/stammdaten/propose.py`). The rows stay on the machine, and Confidence is computed from them after the answer comes back:

```sh
python -m stammdaten.propose --supplier Kaiser --by <name> --input input/Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx --db out/demo/stammdaten.sqlite
```

It prints a Mapping Proposal per column, highest Confidence first. Confidence is the share of the column's cells that pass the proposed field's checks, computed by code. The model's own self-report is printed but not used. For text fields, Confidence measures only how often the column is filled (D29).

**The proposal is one sample.** Proposals aren't shown to be reproducible: whether the same request gives the same answer was never measured, and no planned work measures it yet. The deferred seed check (#63) asks a different question, whether another seed changes the answer. So the live proposal is one sample and may differ from the recorded one, the proposal the model returned on 13.11.2026, which had all 57 columns right. Any difference from Kaiser's confirmed version 1 (`src/stammdaten/suppliers/kaiser_2026-07-01.toml`) is corrected during the confirmation, by typing the field from that file instead of pressing Enter. The counts below (5,175 / 5,149 / 26 / 36) hold only for a mapping equal to version 1.

**Confirm.**

```sh
python -m stammdaten confirm --supplier Kaiser --by <name> --db out/demo/stammdaten.sqlite
```

The command makes no call: it reads the proposals the last step logged.

- **Each column, highest Confidence first.** Enter accepts the proposal. Version 1 fills 8 fields from 9 columns: `Artikelnummer`, `EAN/GTIN`, `Pro Name`, `Preis`, `Preismengeneinheit` (the price's `per`), `Währung`, `Einheit`, `Einzelgewicht` and `Einzelgewicht-Einheit`; the other 48 columns are `none`.
- **The two fields no column fills,** asked every time for Kaiser, since no column names a manufacturer (D35). They are not corrections:
  - `manufacturer_part_number`: answer `missing`;
  - `manufacturer`: answer `missing`.
- **The summary,** then `y` to confirm. Anything else stores nothing.

**Run.**

```sh
python -m stammdaten run --supplier Kaiser --by <name> --input input/Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx --pin src/stammdaten/eval/ground_truth/kaiser_2026-07-01.source.toml --stored-mapping --db out/demo/stammdaten.sqlite --out out/demo/kaiser_ameise.csv
```

With a mapping equal to version 1 it prints: 5,175 read, 5,149 accepted, 26 rejected, 0 held, 5,149 written, 0 rejected at export. The 26 are D35's rules at work: 24 rows whose article number appears twice (`identifier.duplicate`) and the 2 `auf Anfrage` rows (`price.unreadable`). The 36 rows with no weight are written with an empty weight and one warning each. Gram weights are converted to kg, and `ST` is written as `Stk` (D34).

**The report.**

```sh
python -m stammdaten report --supplier Kaiser --article 1000.06.030 --db out/demo/stammdaten.sqlite --out out/demo/bericht-kaiser.md
```

Open `out/demo/bericht-kaiser.md`. *Lauf* shows who started the run, the file and its SHA-256 against the pin, the mapping version and who confirmed it, the counts, and the Rejections and warnings by rule. *Netto-EK von Artikel 1000.06.030* traces the price to its file, sheet and cell, shows the `Preis` and `Preismengeneinheit` cells as read, and goes back through the mapping to the proposal: the model, the prompt version, each column's Confidence, and whether the human kept or corrected the proposed field. That is where the model proposed and the human confirmed. The report rounds Confidence down, so `Preis`, with 2 of 5,175 cells failing, shows 99,9 % there and 100.0 % in `propose`'s output, which rounds (D37).

## 3. Supplier B: uncertain values wait for a human

B is synthetic, generated from a seed with planted mess (D27), so its values can be shown on screen. B runs on its mapping file here, a copy of version 1, which the model proposed and the author confirmed on 28.10.2026, so no second call is needed.

```sh
python -m stammdaten run --supplier B --by <name> --input input/supplier_b/B-Preisliste-seed13.xlsx --pin src/stammdaten/eval/ground_truth/supplier_b.source.toml --mapping src/stammdaten/suppliers/supplier_b.toml --db out/demo/stammdaten.sqlite --out out/demo/supplier_b_ameise.csv
```

It prints 400 read, 361 accepted, 34 rejected, 5 held, 361 written, and the `review` command to run next. The printed command names the demo store; it is the one below. The 5 held rows have a GTIN stored as a number that lost its leading zero. A rule pads it back to 13 digits, but the check digit can't confirm the padding, so a human decides (D31). Held rows are neither stored nor exported.

```sh
python -m stammdaten review --supplier B --by <name> --db out/demo/stammdaten.sqlite
```

For each held row the command shows the cell, the number it holds and the repair. `a` accepts the repair, `edit <GTIN>` takes another padding of the same digits, `r` rejects the row. After the summary, `y` records the decisions with your name and the time. Then run B again with the same `run` command: 366 accepted, 34 rejected, 0 held, 366 written. A further run asks nothing new.

```sh
python -m stammdaten report --supplier B --article 22/2K --db out/demo/stammdaten.sqlite --out out/demo/bericht-b.md
```

In this store B's mapping came from its file, not from a proposal, and the report says so. B's values are synthetic, so here is the article's part of the report from the dry run of 16.11.2026 (batch IDs and times differ in every run):

```text
### Netto-EK von Artikel 22/2K

- Lauf 20261116-160856-dee6 hat den Artikel übernommen und in die Ameise-Datei geschrieben.
- Lauf 20261116-160856-dee6 hat den Artikel übernommen und den Wert nicht geändert. Die Herkunft unten ist die des Laufs 20261116-160353-c08c.
- Wert: 63,38
- Herkunft: Datei B-Preisliste-seed13.xlsx, Blatt Preisliste, Zelle G224
- SHA-256 dieser Datei: cdea90301b2f9d9a70135840c3f2bfe937504c861cfaf32925e4b2f7c05a1866
- Gelesene Zellen: Preis G224 = 63,38 (Zahlenzelle), Preiseinheit H224 = 1 (Zahlenzelle)
- Art des Werts: durch eine Regel abgeleitet
- Geschrieben von Lauf 20261116-160353-c08c: erstmals gespeichert
```

The second run took the article and left its price unchanged, so the trail names the first run, which wrote it.

## What the trail can't state

The report names these itself (D37):

- which rule computed a value, and at which code version: rules carry no ID, and runs record no commit;
- how a value is written in the CSV (the decimal comma), which the Exporter decides;
- for an article a run didn't accept, which Rejection hit it, because Rejections name the row, not the article.

Deferred beyond the project's planned scope (D33, D36): a rollback command, schema drift detection, the seed check (#63: whether another seed changes a proposal at temperature 0; whether the same request gives the same answer stays unmeasured), repeated proposals to measure the mapping as a range, and JUNG as a fourth Supplier.

## Presenting in German

Presentation guidance only: D15 keeps the docs in English, and these phrasings follow D15, D33 and D35 rather than adding rules.

**Terms to use, as the log report writes them:**

| English (`CONTEXT.md`) | In the report |
|---|---|
| Supplier | Lieferant |
| run (one Batch) | Lauf |
| Supplier Mapping | Lieferanten-Zuordnung, Zuordnung; *Version n, bestätigt von …* |
| Mapping Proposal | Zuordnungsvorschlag; *Vorgeschlagen vom Sprachmodell …* |
| Confidence | Konfidenz |
| Value Review | Werteprüfung; *zur Werteprüfung zurückgehalten* |
| accepted / Rejection | übernommen / abgelehnt |
| Field Kind | Art des Werts: *unverändert aus der Datei übernommen*, *durch eine Regel abgeleitet*, *aus einer Nachschlagetabelle* |
| the export check | Exportprüfung |
| the CSV | Ameise-Datei |
| the report | Herkunftsbericht, *Erstellt vom Programm aus dem Protokoll der Pipeline, ohne Sprachmodell.* |

**Wawi and Ameise, as they name things:** *Artikelstammdaten* (the import type), *Artikelnummer (Lieferant)* (the match key), *Vorlage*, *Standardwerte*, *Testlauf*, the column `Netto-EK`, and the import log's `… Artikel importiert!` and `… Artikel aktualisiert!`.

**The price.** Say *der Preis aus der Preisliste*, which Wawi stores in the field `Netto-EK`. For A, *Listenpreis* is right, because A's header says so. For Kaiser, add that no metal surcharge is included (*ohne Metallzuschlag*). `Netto-EK` is Wawi's field name, so name the field without making it a claim: *landet im Feld Netto-EK*, not *Ihr Netto-EK*.

**Avoid:**

- anything that says a run can be undone: *rückgängig machen*, *zurücksetzen*, *zurückrollen*, *Rollback*, *wiederherstellen* (D33);
- anything that says what the buyer pays: *Ihr Einkaufspreis*, *was Sie zahlen*, *Ihr Preis*, *Nettopreis* (D35);
- *die KI hat zugeordnet* or *die KI entscheidet*: the model proposes, a named human confirms (*vorgeschlagen*, *bestätigt von*);
- *alle Werte geprüft* or *fehlerfrei*: the checks are format rules, and for text fields Confidence measures only how often a column is filled;
- *immer gleich* or *reproduzierbar* about the proposal: one proposal is one sample;
- *die Daten bleiben im Haus* or *in der EU*: the proposal call goes to Groq's hosted API (D14). It sends the column headers and a fixed instruction naming the record's fields, never a cell value (D29), and the run itself makes no call. The repo records nothing about where Groq processes or keeps a request. Where the model runs for a client is settled per project (spec OQ7; D14 notes that the same open-weight model could run locally). Instead: *Für die Demo geht nur die Kopfzeile der Preisliste an einen externen Dienst, keine Werte. Wo das Modell in einem Projekt läuft, legen wir am Anfang fest.*
