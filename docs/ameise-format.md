# JTL-Ameise import format

What the Ameise Exporter writes, and what JTL-Wawi does with it. Recorded in the spike of 19.10.2026 (D19, issue #1) against JTL-Wawi 2.1.3 with a test company database and a synthetic four-row CSV; nothing here comes from a manufacturer file.

**No row was imported.** Every run ended with `0 Artikel importiert! 0 Artikel aktualisiert!`, and a read-only query of the database afterwards found 0 articles. The cause was not found within the spike (see *Import behaviour*). So [Spike] below means what Ameise showed, logged or converted while reading the file, never a value seen stored in Wawi.

Each claim names its source:

- **[Spike]**: observed in the spike: the Ameise UI, the import log `JTL-Log-Artikelstammdaten-*.log`, the warnings log `JTL-Warnungen-Log-Artikelstammdaten-*.log`, or a read-only query of the Wawi database.
- **[AD]**: JTL Guide, *Artikeldaten importieren*, https://guide.jtl-software.com/jtl-wawi/jtl-ameise/artikeldaten-importieren/
- **[AIF]**: JTL Guide, *Aufbau der Import-Funktion*, https://guide.jtl-software.com/jtl-wawi/jtl-ameise/aufbau-der-import-funktion/
- **[HV]**: JTL Guide, *Verantwortliche Personen und Hersteller über Import Artikeln zuordnen*, https://guide.jtl-software.com/jtl-wawi/jtl-ameise/verantwortliche-personen-und-hersteller-ueber-import-artikeln-zuordnen/
- **[GEN]**: JTL Guide, *Artikelstammdaten Allgemein*, https://guide.jtl-software.com/jtl-wawi/artikel/artikelstammdaten-allgemein/
- **[SUP]**: JTL Guide, *Item master data: Suppliers*, https://guide.jtl-software.com/en/jtl-wawi/items/item-master-data-suppliers/

**UNCONFIRMED** marks anything neither the spike nor a guide page showed.

## Import type and template

- Import type: **Artikel > Artikelstammdaten** [Spike][HV].
- Column headers are free. Each CSV column is mapped to a Wawi database field in the dialogue *Datenbankfelder zuordnen*, and the mapping is saved as an import template (*Vorlage*) [Spike][AIF]. Ameise pre-maps a column whose header matches a field name [Spike][AIF].
- One CSV column can be mapped to several fields [AIF]. This is a trap as well as a feature: in the spike, column 7 sat on both `UVP` and `Netto-EK` [Spike].
- The supplier for the supplier fields (supplier article number, purchase price) is set in the template's default values, *Standardwerte > Lieferant*, with `Ist Standardlieferant 1` as a further default [Spike: template and log]. That the article then gets the link is UNCONFIRMED, since no row was imported. A `Lieferant` column can be mapped instead [Spike: the field is offered]; not tried.
- *Standardwerte* apply only when an article is created, not on update [Spike: log heading "gelten NUR bei Neuanlage"][AIF].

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

Umlauts in a UTF-8 file read correctly in the Ameise preview with encoding set to UTF-8 [Spike]. Whether they survive into the stored article is UNCONFIRMED.

## Import behaviour

- Modes: import new and update existing; update existing only; import new only [AD]. The spike used *Neue Artikel importieren, vorhandene aktualisieren* [Spike].
- Existing articles are matched by one key, chosen in the template: Artikelnummer, EAN/Barcode, Artikelname, HAN, Lieferanten-Artikelnummer (against the default supplier) or Interner Schlüssel [AD]. The spike used `Artikelnummer` [Spike].
- **Default trap:** *Nur importieren/aktualisieren, wenn sich Inhalte der CSV-Datei gegenüber dem letzten Import geändert haben* is `Ja` by default [Spike]. A re-import of an unchanged file is then skipped [AIF wording; not isolated in the spike].
- If a row has no Artikelnummer, Ameise assigns the next number from the global number range by default; the alternative is to skip the article [Spike][AD].
- Articles without a name are not imported [AIF].
- **Log:** the import log reports counts (`n Artikel importiert!`, `n Artikel aktualisiert!`) and messages; field conversions go to a separate warnings log [Spike]. Both files are named by import type and date only; whether a second run on the same day overwrites them is UNCONFIRMED.
- **Open defect:** the last run logged `Das übergebene Land der Lieferadresse ist ungültig.` once per row, then `0 Artikel importiert! 0 Artikel aktualisiert!` [Spike]. The database query found 0 articles in total, so nothing was imported by any run [Spike]. The test supplier is not the cause by its stored data: it has `cLand` Deutschland, `cISO` DE, `cWaehrungISO` EUR [Spike: query]. Whose "Lieferadresse" is meant is not known; candidates not checked: the company (*Firma (Steuer)*) and the default warehouse.

## The eight Article Record fields (D8)

| Article Record field | Wawi field (Ameise) | Value rules | Source |
|---|---|---|---|
| supplier article number | `Artikelnummer (Lieferant)` | Needs a supplier: the template's default supplier or a `Lieferant` column. Max length UNCONFIRMED. | [Spike][AD] |
| manufacturer part number | `HAN` | Optional. Length and uniqueness UNCONFIRMED. | [Spike][GEN] |
| GTIN | `GTIN` | Optional. Stored in `tArtikel.cBarcode` (a text column) [Spike: schema]. Whether a leading zero is kept, and whether Ameise checks the check digit or length, is UNCONFIRMED. | [Spike][GEN] |
| manufacturer | `Hersteller` | Only manufacturers that already exist in Wawi can be assigned: "Sie können nur bereits vorhandene Hersteller … Ihren Artikeln zuordnen." Manufacturers are created by hand or through the import *Artikel > Hersteller*. What happens to an unknown name is UNCONFIRMED. How exactly the name has to match is UNCONFIRMED. During the import runs the only manufacturer was `Spike_Hersteller`, while the CSV said `Spike Hersteller`; the underscore was a workaround while creating it by hand, not a Wawi rule. `Spike Hersteller`, with a space, was created after the runs without trouble [Spike: query]. | [HV][Spike] |
| name | `Artikelname` | Required: rows without it are not imported. Max length UNCONFIRMED. | [Spike][AIF] |
| net purchase price | `Netto-EK` | The supplier's price, written to the article's supplier link. **Not** `Netto-VK` or `Brutto-VK` (sales prices), `UVP` (recommended retail) or `Durchschnittlicher Einkaufspreis (netto)` (average from goods receipts). Decimal format as set in the template. Stored in `tliefartikel.fEKNetto` [Spike: schema]. | [Spike] |
| currency | (none found in Ameise) | No currency field was found in the article import's field list. The supplier carries a currency in its master data (`tlieferant.cWaehrungISO`), and the supplier link has its own column `tliefartikel.cWaehrung`; how that is filled is UNCONFIRMED. | [Spike: schema][SUP] |
| unit | `Verkaufseinheit` | Template default `Stk`. Units missing in Wawi are added automatically on a CSV article import. | [Spike][GEN] |
| weight | `Artikelgewicht` | **Ameise converts an empty value to 0**, with a warning: `Feld "Artikelgewicht" (Spalte 10) falsch formatiert. [] wurde autom. konvertiert zu [0].` Template default for new articles is also 0. Not seen stored, since no row was imported. `Versandgewicht` is a separate field, not mapped. Unit (kg) UNCONFIRMED. | [Spike] |

## What this means for the Exporter and its golden file

- Write UTF-8, `;`, `"` quoting, a header row, decimal comma, no thousands separator. The template that imports the file must be set to match, and the encoding has to be switched away from the default.
- Use the Wawi field names above as headers, so Ameise pre-maps them.
- **Missing weight (hard rule 3):** Ameise turns an empty `Artikelgewicht` into 0 while reading the file, so an empty cell does not stay missing. The Exporter must not let a missing weight through as an empty cell and claim it stays missing. What it does instead is a decision for session 5, not for this spike. *Decided in D23 (26.10.2026):* the cell is written empty and the row is logged as one Wawi will store with weight 0.
- The supplier fields need a supplier existing in Wawi before import; the manufacturer field needs the manufacturer existing in Wawi.
- Open for session 5: whether Wawi's `Artikelnummer` is filled from the supplier article number, or left empty for Wawi to assign. *Decided in D23 (26.10.2026):* the column is left out, and the template matches on `Lieferanten-Artikelnummer`.
- The remaining Exporter rules (units, currency, negative prices, number format, BOM) are in D23.
