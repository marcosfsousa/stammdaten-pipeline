# JTL-Ameise import format

What the Ameise Exporter writes, and what JTL-Wawi does with it. First recorded in the spike of 19.10.2026 (D19, issue #1) against JTL-Wawi 2.1.3 with a test company database and a synthetic four-row CSV. Brought up to date by the real import of 10.11.2026 (#56): Supplier A's Ameise CSV from the pipeline, imported into the same test Wawi. Only counts and Wawi's own messages are recorded here, no value from the manufacturer file (D9, D16).

**The spike imported no row.** Every spike run ended with `0 Artikel importiert! 0 Artikel aktualisiert!`, and the cause was not found within the spike. **The real import did import:** 10 rows first, then the full file, after two country fixes in Wawi and a default category in the template (see *Wawi setup for the import*). So [Spike] below means what Ameise showed, logged or converted while reading the file, and [Import] means a value seen stored in Wawi.

Each claim names its source:

- **[Spike]**: observed in the spike: the Ameise UI, the import log `JTL-Log-Artikelstammdaten-*.log`, the warnings log `JTL-Warnungen-Log-Artikelstammdaten-*.log`, or a read-only query of the Wawi database.
- **[Import]**: observed in the real import of 10.11.2026 (#56): the Ameise UI and logs, Ameise's own run table `ameise_importvorgang`, and read-only queries of the Wawi database. Every exported field of every row was compared with the CSV; the comparison caught 2 of 2 deliberate changes in a copy of the file.
- **[AD]**: JTL Guide, *Artikeldaten importieren*, https://guide.jtl-software.com/jtl-wawi/jtl-ameise/artikeldaten-importieren/
- **[AIF]**: JTL Guide, *Aufbau der Import-Funktion*, https://guide.jtl-software.com/jtl-wawi/jtl-ameise/aufbau-der-import-funktion/
- **[HV]**: JTL Guide, *Verantwortliche Personen und Hersteller über Import Artikeln zuordnen*, https://guide.jtl-software.com/jtl-wawi/jtl-ameise/verantwortliche-personen-und-hersteller-ueber-import-artikeln-zuordnen/
- **[GEN]**: JTL Guide, *Artikelstammdaten Allgemein*, https://guide.jtl-software.com/jtl-wawi/artikel/artikelstammdaten-allgemein/
- **[SUP]**: JTL Guide, *Item master data: Suppliers*, https://guide.jtl-software.com/en/jtl-wawi/items/item-master-data-suppliers/

**UNCONFIRMED** marks anything neither the spike, the import nor a guide page showed.

## Wawi setup for the import

What the test Wawi needed before a row would import [Import]. Each item was changed on 10.11.2026 (#56).

- **The company's country, stored by name.** The company (`tfirma`) had `cLand` `Germany` with `cLandISO` `DE`, and the default warehouse (`tWarenLager`) had `cLand` `Germany` with no ISO column. Wawi's country table holds `DE` as `Deutschland`, with `Germany` only as the English name. Wawi's own warehouse dialog showed the stored `Germany` as Afghanistan, the first entry of its list.
  - Changing the warehouse to `Deutschland` alone left the defect in place (a test run still logged it on every row).
  - Then the company was saved three times. Wawi's trigger on `tfirma` writes a `tFirmaHistory` row on every insert and update, and the rows after the setup's `Germany`/`DE` read: `Deutschland`/`DE` (the dialog, which already showed `Deutschland`, saved as it stood), `Österreich`/`AT`, `Deutschland`/`DE` (a switch to another country and back). The next test run no longer logged the defect. No test run lay between the first save and the switch, so whether that save alone would have removed it is UNCONFIRMED.
  - So the cause is the company's country name, possibly together with the warehouse's, which stayed `Deutschland`: the warehouse change alone did not remove the defect, and the company change was not tested alone. The message lives in Wawi's tax determination (`JTL.Wawi.Verkaufsverwaltung.Core.Contracts.dll`, beside messages for the invoice address, the company and the shipping country), and the template's *Firma (Steuer)* names the company. How Ameise derives the country from the company is UNCONFIRMED; Ameise's code was not read.
  - Likely origin: Wawi's setup in English, the only language in this database (`tSpracheUsed`).
- **A category.** With the country fixed, every row was refused: `Kategorie Ebene 1: Es wurde keine Spalte zugeordnet und in den Standardwerten wurde keine Standard-Kategorie hinterlegt. #DATENSATZ WIRD NICHT IMPORTIERT#`. Wawi had no category. One was created (`Import WAGO`) and set in the template's *Standardkategorie*; every new article is linked to it.
- **Supplier and Manufacturer.** `WAGO GmbH` was created as both, before the first import (D20). The supplier dialog requires a postal code and a city; placeholders were used. The Manufacturer was first created as `Wago GmbH` and renamed to the CSV's spelling, so whether Ameise matches the name case-sensitively is still UNCONFIRMED.
- **A database login for Ameise.** Ameise asks for SQL Server credentials, and the `sa` password set at installation was not known. A SQL login `ameise_test` with `db_owner` on `eazybusiness` was created; Ameise connects with it. No server role was needed.

## Import type and template

- Import type: **Artikel > Artikelstammdaten** [Spike][HV].
- Column headers are free. Each CSV column is mapped to a Wawi database field in the dialogue *Datenbankfelder zuordnen*, and the mapping is saved as an import template (*Vorlage*) [Spike][AIF]. Ameise pre-maps a column whose header matches a field name [Spike][AIF].
- One CSV column can be mapped to several fields [AIF]. This is a trap as well as a feature: in the spike, column 7 sat on both `UVP` and `Netto-EK` [Spike].
- The supplier for the supplier fields (supplier article number, purchase price) is set in the template's default values, *Standardwerte > Lieferant*, with `Ist Standardlieferant 1` as a further default [Spike: template and log]. Every imported article got exactly one supplier link, to that supplier, marked as default supplier (`tliefartikel.nStandard` 1) [Import]. A `Lieferant` column can be mapped instead [Spike: the field is offered]; not tried.
- *Standardwerte* apply only when an article is created, not on update [Spike: log heading "gelten NUR bei Neuanlage"][AIF].
- **Defaults the import relied on** [Import]: *Standardkategorie* (no category is refused, see *Wawi setup*); the VAT rate, `19%` from the template's defaults, logged per row as `'USt. in %' wurde für diesen Artikel nicht angegeben`; `Artikelgewicht` 0 for a new article.
- The template used is `stammdaten-wago` [Import]. Its settings beyond the file-level rules: *Zu aktualisierende Artikel identifizieren anhand* `Artikelnummer (Lieferant)`; *Artikelnummern automatisch vergeben, falls nicht vorhanden* yes; *Nur importieren/aktualisieren, wenn sich Inhalte … geändert haben* `Nein`; *Firma (Steuer)* the test company; *Lager* the default warehouse. A run started without choosing the template is recorded with template 0 in `ameise_importvorgang`.
- **Testlauf.** Ameise has a test run that checks every row and reports what an import would do, without writing [Import]. It reproduced the Lieferadresse defect and was used for every fix after the first.

## File-level rules

| Setting | Value used in the spike | Options | Source |
|---|---|---|---|
| Encoding | UTF-8 | default `windows-1252`; UTF-8 selectable | [Spike] |
| Header row | yes (*Kopfzeile vorhanden*) | optional | [Spike][AD] |
| Delimiter | `;` (*Semikolon*) | further delimiters offered; not listed here | [Spike][AIF] |
| Quote character | `"` | | [Spike] |
| Escape character | `"` | `"` or `\` | [Spike][AD] |
| Decimal separator | `,` (*Komma*) | Komma, Hochkomma, Punkt | [Spike] |
| Thousands separator | `.` (*Punkt*) | Komma, Hochkomma, Punkt; must differ from the decimal separator | [Spike] |
| First data row | *Ab Zeile* 0 | | [Spike] |
| Line endings | CRLF | others UNCONFIRMED | [Spike] |

Umlauts in a UTF-8 file read correctly in the Ameise preview with encoding set to UTF-8 [Spike]. They survive into the stored article, from a UTF-8 file without a BOM: umlauts, `²`, `®` and non-breaking spaces were stored as in the CSV [Import]. A preview loaded before the encoding is switched shows them garbled until the file is loaded again [Import].

## Import behaviour

- Modes: import new and update existing; update existing only; import new only [AD]. The spike used *Neue Artikel importieren, vorhandene aktualisieren* [Spike].
- Existing articles are matched by one key, chosen in the template: Artikelnummer, EAN/Barcode, Artikelname, HAN, Lieferanten-Artikelnummer (against the default supplier) or Interner Schlüssel [AD]. The spike used `Artikelnummer` [Spike]. The import used `Artikelnummer (Lieferant)` with no `Artikelnummer` column (D23): a new article got the next number from Wawi's number range, and a second import of 10 of the rows updated those 10 articles instead of creating new ones [Import].
- **Default trap:** *Nur importieren/aktualisieren, wenn sich Inhalte der CSV-Datei gegenüber dem letzten Import geändert haben* is `Ja` by default [Spike]. A re-import of an unchanged file is then skipped [AIF wording; not isolated in the spike].
- If a row has no Artikelnummer, Ameise assigns the next number from the global number range by default; the alternative is to skip the article [Spike][AD].
- Articles without a name are not imported [AIF].
- **Log:** the import log reports counts (`n Artikel importiert!`, `n Artikel aktualisiert!`) and messages; field conversions go to a separate warnings log [Spike]. Both files are named by import type and date only; whether a second run on the same day overwrites them is UNCONFIRMED. On 10.11.2026 no log file was written by itself: the spike's files were unchanged, and the logs were saved from the Ameise window by hand [Import]. Ameise also records each run in `ameise_importvorgang` (template, counts of imported, updated, warnings and errors, file name) [Import].
- **The Lieferadresse defect (resolved).** The spike's last run logged `Das übergebene Land der Lieferadresse ist ungültig.` once per row, then `0 Artikel importiert! 0 Artikel aktualisiert!` [Spike]. It came back on 10.11.2026 on all 10 rows of the first import, with a new supplier and manufacturer in place [Import]. It went away once the company's stored country name was changed from `Germany` to `Deutschland`, with the warehouse's already changed (see *Wawi setup for the import*) [Import].
- **Counts of the full import** of Supplier A's CSV (30,900 rows, written by `python -m stammdaten run`, batch `20261110-124252-f498`): `30890 Artikel importiert!`, `10 Artikel aktualisiert!` (the 10 rows imported first). The warnings log holds, per row affected, the category default (30,890 rows), the VAT default (30,890), an empty `Artikelgewicht` converted to 0 (676 rows, exactly the CSV's rows with an empty weight) and an `Artikelname` cut to 255 characters (21 rows, exactly the CSV's names longer than that). Afterwards Wawi held 30,900 articles, one per supplier article number [Import].
- **Second import of the same file** (11.11.2026, #57). A new run (batch `20261111-094034-b50d`) wrote a CSV byte-identical to the first import's (same SHA-256, `73b99265…a9da4dd`), imported with the same template, mode *Neue Artikel importieren, vorhandene aktualisieren* and matching on `Artikelnummer (Lieferant)`. *Nur importieren/aktualisieren, wenn sich Inhalte … geändert haben* was set to `Nein`, so the unchanged file was not skipped; whether `Ja` skips it was not tested. Result: `0 Artikel importiert!`, `30900 Artikel aktualisiert!`; `ameise_importvorgang` records 0 imported, 30,900 updated, 697 warnings, 0 errors, 300 s. The warnings log holds the 676 empty weights and the 21 cut names, on the same rows as the first time, and no category or VAT default, since those apply only to new articles. Afterwards Wawi still held 30,900 articles and 30,900 supplier links, one per supplier article number [Import].

## The eight Article Record fields (D8)

| Article Record field | Wawi field (Ameise) | Value rules | Source |
|---|---|---|---|
| supplier article number | `Artikelnummer (Lieferant)` | Needs a supplier: the template's default supplier or a `Lieferant` column. Stored in `tliefartikel.cLiefArtNr`, as in the CSV [Import]. The column holds at most 255 characters (`nvarchar(255)`); A's longest is 31. What Ameise does with a longer one is UNCONFIRMED. | [Spike][AD][Import] |
| manufacturer part number | `HAN` | Optional. Stored in `tArtikel.cHAN`, as in the CSV [Import]. The column holds at most 255 characters (`nvarchar(255)`); A's longest is 31. Uniqueness UNCONFIRMED. | [Spike][GEN][Import] |
| GTIN | `GTIN` | Optional. Stored in `tArtikel.cBarcode` (a text column, `nvarchar(255)`) [Spike: schema], as in the CSV [Import]. Whether a leading zero is kept, and whether Ameise checks the check digit or length, is UNCONFIRMED: A's GTINs have no leading zero, and all of them are valid. | [Spike][GEN][Import] |
| manufacturer | `Hersteller` | Only manufacturers that already exist in Wawi can be assigned: "Sie können nur bereits vorhandene Hersteller … Ihren Artikeln zuordnen." Manufacturers are created by hand or through the import *Artikel > Hersteller*. What happens to an unknown name is UNCONFIRMED. How exactly the name has to match is UNCONFIRMED; with the exact spelling, every article was linked to the existing `WAGO GmbH` (`tArtikel.kHersteller`) [Import]. During the spike's runs the only manufacturer was `Spike_Hersteller`, while the CSV said `Spike Hersteller`; the underscore was a workaround while creating it by hand, not a Wawi rule. `Spike Hersteller`, with a space, was created after the runs without trouble [Spike: query]. | [HV][Spike][Import] |
| name | `Artikelname` | Required: rows without it are not imported [AIF]. **At most 255 characters:** a longer name is cut to its first 255 characters with a warning only, `Diese Zeichenfolge darf maximal [255] Zeichen lang sein!`, and the row is still imported. A space left at the end of the cut is dropped too (6 of 21). Otherwise stored in `tArtikelBeschreibung.cName` (`nvarchar(255)`) as in the CSV [Import]. Whether Ameise counts the 255 in code points or UTF-16 code units is UNCONFIRMED: A's names hold no character where the two differ. The Exporter writes such a name in full and logs it (`name.cut_at_255`, D23); on the second import its 21 rows were exactly Ameise's [Import]. | [AIF][Import] |
| net purchase price | `Netto-EK` | The supplier's price, written to the article's supplier link. **Not** `Netto-VK` or `Brutto-VK` (sales prices), `UVP` (recommended retail) or `Durchschnittlicher Einkaufspreis (netto)` (average from goods receipts). Decimal format as set in the template. Stored in `tliefartikel.fEKNetto` [Spike: schema], equal to the CSV's value [Import]. What an empty value becomes is UNCONFIRMED: A has no empty price. | [Spike][Import] |
| currency | (none found in Ameise) | No currency field was found in the article import's field list. The supplier carries a currency in its master data (`tlieferant.cWaehrungISO`), and the supplier link has its own column `tliefartikel.cWaehrung` [Spike: schema][SUP]. With a supplier in EUR, every supplier link got `EUR` [Import]; that it is copied from the supplier is the likely reading, not tested with another currency. | [Spike: schema][SUP][Import] |
| unit | `Verkaufseinheit` | Template default `Stk`. Units missing in Wawi are added automatically on a CSV article import [GEN]: the test Wawi had no unit at all, and the first row created `Stk` (`Neue Verkaufseinheit angelegt: [Stk]`); every article is linked to it [Import]. | [Spike][GEN][Import] |
| weight | `Artikelgewicht` | **Ameise converts an empty value to 0**, with a warning: `Feld "Artikelgewicht" (Spalte 10) falsch formatiert. [] wurde autom. konvertiert zu [0].` Template default for new articles is also 0. Stored in `tArtikel.fArtGewicht`: 0 for an empty cell, otherwise the CSV's value (`0,004` → 0.004) [Import]. `Versandgewicht` (`tArtikel.fGewicht`) is a separate field, not mapped, and stays 0 [Import]. Unit (kg) UNCONFIRMED: no screen showing the unit was checked. A weight with more than 3 decimals, as the Exporter writes for a gram weight (`12.500` g → `0,012500`, D23 amendment of 11.11.2026), has not been imported; whether all 6 decimals are stored is UNCONFIRMED. | [Spike][Import] |

## What this means for the Exporter and its golden file

- Write UTF-8, `;`, `"` quoting, a header row, decimal comma, no thousands separator. The template that imports the file must be set to match, and the encoding has to be switched away from the default.
- Use the Wawi field names above as headers, so Ameise pre-maps them.
- **Missing weight (hard rule 3):** Ameise turns an empty `Artikelgewicht` into 0 while reading the file, so an empty cell does not stay missing. The Exporter must not let a missing weight through as an empty cell and claim it stays missing. What it does instead is a decision for session 5, not for this spike. *Decided in D23 (26.10.2026):* the cell is written empty and the row is logged as one Wawi will store with weight 0.
- The supplier fields need a supplier existing in Wawi before import; the manufacturer field needs the manufacturer existing in Wawi.
- Open for session 5: whether Wawi's `Artikelnummer` is filled from the supplier article number, or left empty for Wawi to assign. *Decided in D23 (26.10.2026):* the column is left out, and the template matches on `Lieferanten-Artikelnummer`.
- The remaining Exporter rules (units, currency, negative prices, number format, BOM) are in D23.
- *Added 10.11.2026 (#56):* what the real import confirmed and broke of D23 is listed under D23's amendment of that date. Open for the code side (#57): names over 255 characters, which Wawi cuts with a warning only. *Decided in D23's amendment of 11.11.2026 (#57):* written in full, with an `export_warning` per row.
