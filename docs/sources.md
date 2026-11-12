# Sample data sources

Candidate public price lists for the real Supplier. They were found and checked on 07.10.2026. The files are the manufacturers' copyright: they are fetched by script and never committed (see D9 in `decisions.md`).

**Chosen:** WAGO as Supplier A. Kaiser and JUNG are the models for the mess planted in synthetic Supplier B.

## How they were checked

- Each file was downloaded and parsed. The headers and sample values below were read from the file itself, not from search snippets.
- For each candidate, one sample EAN was compared against a second source. For WAGO, JUNG and Kaiser that was a different export from the same vendor (BMEcat or Datanorm). For Gira it was the online catalogue. All four matched.
- Row counts were checked against the sheet's own dimension field.
- WAGO link re-checked on 07.10.2026: HTTP 200. The `context` token encodes the file size 4,776,112 bytes, which matches the downloaded file.

Found in all four files: every EAN has 13 digits, there are **no EAN-8** codes and **no blank EANs**.

## Candidates

### WAGO (terminals): Supplier A

- **Page:** https://www.wago.com/de/elektronische-preislisten
- **File:** `EURO-Preisliste-202620-V0926.xlsx`. The direct link is a `/medias/` URL with a long `context` token that probably changes with each new list version, so re-fetch it from the page:
  `https://www.wago.com/medias/EURO-Preisliste-202620-V0926.xlsx?context=bWFzdGVyfHB1YmxpY3w0Nzc2MTEyfGFwcGxpY2F0aW9uL3ZuZC5vcGVueG1sZm9ybWF0cy1vZmZpY2Vkb2N1bWVudC5zcHJlYWRzaGVldG1sLnNoZWV0fGFEQmtMMmhsTlM4eE5qWTFPRGt5TnpNeU1URXhPQzlGVlZKUExWQnlaV2x6YkdsemRHVXRNakF5TmpJd0xWWXdPVEkyTG5oc2MzZ3w2ZTIzODI1YTllOGRlMmZlZWZlYjY4OWFmZGVkNTIxYWRlODcwNGQ3NTZlOTg1MThlM2VjMmZlYzNlZTY1ZGI0`
- **Also offered on the page:** BMEcat and Datanorm exports.
- **Size:** about 30,907 rows, one header row.
- **Headers:** Artikelnummer, Bezeichung deutsch (sic), GTIN /EAN Nummer, Listenpreis pro Preiseinheit, Preiseinheit, Währung, VPE, UVPE, Mengeneinheit, Artikelgewicht in kg, Kupfergewicht, …
- **Examples:** `2000-115` / `4045454824198`, and `2000-1201`.
- **Quirks:**
  - Every part number contains a dash.
  - The price is per *Preiseinheit*, often 100.
  - Weights carry float noise (`4.0000000000000001E-3`).
- **Terms:** a "Hinweise" sheet in the file says prices are *freibleibend* and WAGO's AGB apply.

### JUNG (switches): model for B

- **File:** https://downloads.jung.de/public/de/downloads/preislisten/2026/BMEcat_07-2026_mit-Dati.xlsx
- **Also offered:** an `.xls` version and Datanorm ZIPs.
- **Size:** about 14,982 rows. The header block takes 4 rows; the headers are on row 5.
- **Headers:** Artikelnummer, Bezeichnung, EAN, stat. Warennummer, Brutto ohne Mwst., Preisgruppe, Status, kleinste Verkaufseinheit, then Menge/Länge/Breite/Höhe/Gewicht for Karton, Umkarton and Palette.
- **Examples:** `022A-1` / `4011377851702`, `104.15`, `10S23LAWW`.
- **Quirks:**
  - Mixed part-number styles: with a dash (2,856), with a dot (79), with a leading zero (`071A`).
  - **The EAN is stored as a number**, which is the real-world case behind D11.
- **Licence:** none found.

### Kaiser Elektro (installation boxes, cable glands): model for B

- **File:** https://assets.kaiser-elektro.de/misc/PD_Excel_DE-Kaiser-Preisdaten_20260701.zip. The ZIP holds the XLSX plus `__MACOSX` junk files.
- **Pins** (`scripts/fetch_kaiser.py`, #60), checked on 12.11.2026, when the server gave the ZIP's Last-Modified as 03.08.2026:
  - the ZIP: SHA-256 `be22354f3d4e882c7f36255c47e5eb10d08ed3d41e3a658a1deda2da2f5e0834`;
  - the XLSX inside it, `Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx`: SHA-256 `719cad9ae3e9b8407c3721ae35215bda99ce774bfb728ac6a647fe422794cf59`, equal to the reference copy D35 was set on and to the hash in `tests/fixtures/identifier_literals.toml`.
- **Size:** about 5,175 rows.
- **Headers:** Artikelnummer, Preis, Währung, Preismengeneinheit, Einheit, …, EAN/GTIN, Pro Name, EAN/GTIN PAK/KAR/PAL, Einzelgewicht with a separate unit column (AC, `Einzelgewicht-Einheit`, holding `G`, `KG` or empty (36 rows, which have no weight)), and dimensions.
- **Part-number styles** (the most varied of the four):
  - with dots: `1000.06.025` (3,697)
  - with dashes: `1040-01`
  - with slashes: `801/2G`
  - with spaces: `B 107.00.03`
  - plain: `10100`
- **Other quirks:**
  - The file covers several group brands, so EAN prefixes differ: Swiss 7611614, German 4013456, Dutch 8712259, Belgian.
  - EANs are given at several pack levels (PAK/KAR/PAL).
- **Licence:** the page shows only a Haftungsausschluss link. No login needed.

### Gira (switches, sockets): not used

- **File:** https://partner.gira.de/data3/2027_Gira_Preisliste_DE_2026-09-22.zip, a ZIP containing an XLSX. No login needed.
- **Size:** about 4,426 rows. The header block takes 3 rows; the headers are on row 4.
- **Headers:** Artikel-Nr., EAN, Kurztext DE/EN, Neu, Auslauf, BP 1 gültig ab, Brutto 1, PS 1, …, Zolltarifnummer, Ursprungsland, ETIM-Klasse, VPE Min., Gewicht, Länge/Breite/Höhe, then repeated blocks for VPE 2–4.
- **Examples:** `000100` / `4010337001003`, and `100101`.
- **Quirks:**
  - 6-digit text part numbers with leading zeros (991 rows). The web catalogue shows the same one as `0001 00`, with a space.
  - Weight is text with the unit inside it ("171 g").
  - Dates are Excel serial numbers.
- **Licence:** none visible.

## Ruled out

- **No workshop or tool manufacturer qualified:**
  - Knipex returned 403.
  - Wiha and Hazet returned 404.
  - Stahlwille, Gedore and PFERD offered only PDFs or dealer-gated lists.
- **ABB** could not be checked, because both fetch attempts timed out.
