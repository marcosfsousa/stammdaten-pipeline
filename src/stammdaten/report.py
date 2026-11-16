"""The log report (#67, D37): for one run, and for one article's Netto-EK in
it, where the value came from. On the deterministic side: built by code from
the stage events and provenance only (rule 6), never by a model, and
read-only: it opens no batch and writes no row.

The text is German, for the owner who reads it (D15 amendment of 16.11.2026);
code, rule names and field names stay English. What the log can't state, the
report says it can't state."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import ROUND_DOWN, Decimal

from stammdaten.mapping import Column
from stammdaten.record import FieldKind, PriceCells, Source
from stammdaten.store import Store

FIELD = "net_purchase_price"  # written to Ameise's Netto-EK (D23)
PER = "net_purchase_price.per"


class ReportRefused(ValueError):
    """No such run, or no such article in it."""


# --- the run


@dataclass(frozen=True)
class RunSummary:
    batch_id: str
    supplier: str
    started_by: str
    started_at: str
    finished_at: str | None
    status: str
    file: str | None
    sha256: str | None
    pin_match: bool | None
    sheet: str | None
    rows_read: int | None
    mapping_version: int | None
    confirmed_by: str | None
    confirmed_at: str | None
    counts: dict | None  # the `run` event's counts; None when the run didn't get that far
    rejections: dict  # (field, rule) -> rows, from `reject`
    export_rejections: dict  # (field, rule) -> events, from `export_reject`
    export_warnings: dict  # (field, rule) -> events, from `export_warning`
    export_file: str | None  # the final name, from `export_check`; None unless the check passed
    export_sha256: str | None  # likewise: a refused file is deleted, never renamed (D24)
    export_problems: int | None  # None when the run didn't reach the check


def latest_run(store: Store, supplier: str) -> str:
    """The Supplier's latest finished run. A run is a batch that logged a
    `normalise` event for the Supplier, as for Value Review (D31)."""
    finished = [b for b in _runs(store, supplier) if store.batch_status(b) == "finished"]
    if not finished:
        raise ReportRefused(f"no finished run for {supplier}")
    return finished[-1]


def run_summary(store: Store, supplier: str, batch_id: str) -> RunSummary:
    _check_run(store, supplier, batch_id)
    batch = store.batch(batch_id)
    events = store.stage_events(batch_id=batch_id)

    def last(stage):
        found = [e.payload for e in events if e.stage == stage]
        return found[-1] if found else None

    def counted(stage):
        return dict(Counter((e.payload["field"], e.payload["rule"]) for e in events if e.stage == stage))

    hashes = [e.payload for e in events if e.stage == "hash_check"]
    read, mapping, run, export, check = (last(s) for s in ("read", "mapping", "run", "export", "export_check"))
    written = check is not None and not check["problems"]  # the check logs before it refuses (PR #96 review)
    return RunSummary(
        batch_id=batch_id,
        supplier=supplier,
        started_by=batch["started_by"],
        started_at=batch["started_at"],
        finished_at=batch["finished_at"],
        status=batch["status"],
        file=(read or (hashes[0] if hashes else {})).get("file"),
        sha256=(read or (hashes[0] if hashes else {})).get("sha256"),
        pin_match=all(h["match"] for h in hashes) if hashes else None,
        sheet=read and read["sheet"],
        rows_read=read and read["rows"],
        mapping_version=mapping and mapping["version"],
        confirmed_by=mapping and mapping["confirmed_by"],
        confirmed_at=mapping and mapping["confirmed_at"],
        counts=run and {k: v for k, v in run.items() if k not in ("supplier", "file")},
        rejections=counted("reject"),
        export_rejections=counted("export_reject"),
        export_warnings=counted("export_warning"),
        export_file=check["file"] if written else None,
        export_sha256=export["sha256"] if written and export else None,
        export_problems=None if check is None else len(check["problems"]),
    )


def _runs(store: Store, supplier: str) -> list[str]:
    return list(dict.fromkeys(e.batch_id for e in store.stage_events(stage="normalise")
                              if e.payload["supplier"] == supplier))


def _check_run(store: Store, supplier: str, batch_id: str) -> None:
    if not any(e.payload["supplier"] == supplier for e in store.stage_events(batch_id=batch_id, stage="normalise")):
        raise ReportRefused(f"batch {batch_id} is no run of {supplier}")


# --- one article's Netto-EK


@dataclass(frozen=True)
class ColumnReview:
    """What the human made of the proposal for one column (D30)."""

    column: str
    proposed: str
    confidence: float | None
    chosen: str
    corrected: bool


@dataclass(frozen=True)
class Confirmation:
    """The Mapping Confirmation that stored the version, and the proposal behind it."""

    batch_id: str
    proposal_batch: str
    model: str | None  # from the proposal batch's one `llm_call`; None when not logged
    prompt_version: str | None
    reviews: tuple[ColumnReview, ...]  # the price column, then the Preiseinheit column


@dataclass(frozen=True)
class MappingLink:
    version: int
    confirmed_by: str | None
    confirmed_at: str | None
    price_header: str | None  # None when no column fills the price
    per_header: str | None
    confirmation: Confirmation | None  # None when the version came from a mapping file


@dataclass(frozen=True)
class Write:
    """The field as it stood after the run: the last provenance record that wrote it."""

    batch_id: str
    ts: str
    change: str  # new | changed | cells_recorded | rewritten
    previous: str | None  # the value before, for `changed`
    value: Decimal | None
    source: Source
    kind: FieldKind
    cells: PriceCells | None  # None for a price stored before #66
    file_sha256: str | None  # of the file the writing batch read
    mapping: MappingLink | None  # the writing batch's mapping


@dataclass(frozen=True)
class PriceChain:
    supplier: str
    article: str
    batch_id: str
    # exported | rejected_at_export | export_refused | not_exported | held | not_accepted | not_recorded
    status: str
    reasons: tuple[str, ...]  # the rules, for rejected_at_export
    written: Write | None  # None where the run didn't take the article


def price_chain(store: Store, supplier: str, batch_id: str, article: str) -> PriceChain:
    _check_run(store, supplier, batch_id)
    keys = store.accepted_keys(batch_id, supplier)
    events = store.stage_events(batch_id=batch_id)
    record = store.field_write(supplier, article, FIELD, as_of=batch_id)
    reasons = ()
    if keys is None:
        status = "not_recorded"  # a run from before #66
    elif article in keys:
        reasons = tuple(e.payload["rule"] for e in events
                        if e.stage == "export_reject" and e.payload["supplier_article_number"] == article)
        checks = [e.payload for e in events if e.stage == "export_check"]
        if reasons:
            status = "rejected_at_export"
        elif not checks:
            status = "not_exported"
        elif checks[-1]["problems"]:
            status = "export_refused"  # logged, then the CSV was deleted, not written (PR #96 review)
        else:
            status = "exported"
    elif any(e.stage == "value_review_pending" and e.payload["supplier_article_number"] == article
             for e in events):
        return PriceChain(supplier, article, batch_id, "held", (), None)
    else:
        status = "not_accepted"
    if record is None:
        raise ReportRefused(f"{supplier} article {article} has no Netto-EK in the store as of batch {batch_id}")
    if status == "not_accepted":
        return PriceChain(supplier, article, batch_id, status, (), None)
    return PriceChain(supplier, article, batch_id, status, reasons, _write(store, supplier, record))


def _write(store: Store, supplier: str, record) -> Write:
    old, new = record.old, record.new
    if old is None:
        change = "new"
    elif old["value"] != new["value"]:
        change = "changed"
    elif "raw" not in old and "raw" in new:
        change = "cells_recorded"  # the one-time rewrite after #66 (D31 amendment)
    else:
        change = "rewritten"
    raw = new.get("raw")
    read = store.stage_events(batch_id=record.batch_id, stage="read")
    mapping = store.stage_events(batch_id=record.batch_id, stage="mapping")
    return Write(
        batch_id=record.batch_id,
        ts=record.ts,
        change=change,
        previous=old["value"] if change == "changed" else None,
        value=None if new["value"] is None else Decimal(new["value"]),
        source=Source(**new["source"]),
        kind=FieldKind(new["kind"]),
        cells=PriceCells(**raw) if isinstance(raw, dict) else None,
        file_sha256=read[-1].payload["sha256"] if read else None,
        mapping=_mapping(store, supplier, mapping[-1].payload["version"]) if mapping else None,
    )


def _mapping(store: Store, supplier: str, version: int) -> MappingLink:
    [stored] = [m for m in store.mappings(supplier) if m.version == version]
    entry = stored.fields.get(FIELD)
    price, per = (entry.header, entry.per) if isinstance(entry, Column) else (None, None)
    return MappingLink(version, stored.confirmed_by, stored.confirmed_at, price, per,
                       _confirmation(store, supplier, version, (price, per)))


def _confirmation(store: Store, supplier: str, version: int, columns) -> Confirmation | None:
    """Only the confirmation that stored this version, in a finished batch: a
    failed one leaves its reviews in its own batch (D30)."""
    found = [e for e in store.stage_events(stage="mapping_confirmation")
             if e.payload["supplier"] == supplier and e.payload["version"] == version
             and store.batch_status(e.batch_id) == "finished"]
    if not found:
        return None  # stored from a mapping file
    event = found[-1]
    proposal_batch = event.payload["proposal_batch"]
    logged = {e.payload["column"]: e.payload for e in store.stage_events(batch_id=event.batch_id,
                                                                          stage="mapping_review")
              if e.payload["supplier"] == supplier}
    reviews = tuple(ColumnReview(p["column"], p["proposed"], p["confidence"], p["chosen"], p["corrected"])
                    for c in columns if c is not None and (p := logged.get(c)) is not None)
    calls = store.stage_events(batch_id=proposal_batch, stage="llm_call")
    versions = {p["prompt_version"] for p in logged.values()}
    return Confirmation(
        batch_id=event.batch_id,
        proposal_batch=proposal_batch,
        model=calls[0].payload.get("model") if len(calls) == 1 else None,
        prompt_version=versions.pop() if len(versions) == 1 else None,
        reviews=reviews,
    )


# --- the text (German)

STATUS = {"finished": "abgeschlossen", "failed": "fehlgeschlagen", "open": "offen, nicht abgeschlossen"}
KINDS = {
    FieldKind.VERBATIM: "unverändert aus der Datei übernommen",
    FieldKind.RULE: "durch eine Regel abgeleitet",
    FieldKind.LOOKUP: "aus einer Nachschlagetabelle",
    FieldKind.MODEL: "vom Sprachmodell interpretiert",
}
CHANGES = {
    "new": "erstmals gespeichert",
    "cells_recorded": "Zellen nachgetragen, Wert unverändert",
    "rewritten": "neu gespeichert, Wert unverändert (Herkunft oder Art geändert)",
}
NO_RULE = ("- Welche Regel den Wert berechnet hat und in welchem Programmstand, ist nicht protokolliert: "
           "Regeln tragen keine Kennung, und ein Lauf speichert keinen Commit.")
CONFIDENCE = ("- Konfidenz ist der Anteil der Zellen einer Spalte, die die Prüfung des Zielfelds bestehen. "
              "Die Selbsteinschätzung des Sprachmodells fließt nicht ein.")


def render(summary: RunSummary, chain: PriceChain | None = None) -> str:
    s = summary
    lines = [f"# Herkunftsbericht: Lauf {s.batch_id}, Lieferant {s.supplier}", "",
             "Erstellt vom Programm aus dem Protokoll der Pipeline, ohne Sprachmodell.", "", "## Lauf", ""]
    ended = f"; beendet am {when(s.finished_at)}" if s.finished_at else ""
    lines.append(f"- Gestartet von {s.started_by} am {when(s.started_at)}{ended}; Status: {STATUS.get(s.status, s.status)}")
    if s.file is not None:
        where = f", Blatt {s.sheet}, {s.rows_read} Zeilen" if s.sheet is not None else ""
        lines.append(f"- Gelesene Datei: {s.file}{where}")
        match = {True: "stimmt mit dem hinterlegten Prüfwert überein",
                 False: "weicht vom hinterlegten Prüfwert ab", None: "nicht geprüft"}[s.pin_match]
        lines.append(f"- SHA-256: {s.sha256} ({match})")
    if s.mapping_version is not None:
        lines.append(f"- Lieferanten-Zuordnung: Version {s.mapping_version}, "
                     f"bestätigt von {s.confirmed_by} am {when(s.confirmed_at)}")
    if s.counts is not None:
        c = s.counts
        held = f"{c['held']} zur Werteprüfung zurückgehalten, " if "held" in c else ""
        lines.append(f"- Ergebnis: {c['read']} gelesen, {c['accepted']} übernommen, {c['rejected']} abgelehnt, "
                     f"{held}{c['written']} in die Ameise-Datei geschrieben, "
                     f"{c['rejected_at_export']} beim Export abgelehnt")
        if "held" not in c:  # a run from before #17
            lines.append("- Zur Werteprüfung zurückgehaltene Zeilen: nicht protokolliert (Lauf vor der Werteprüfung)")
    else:
        lines.append("- Ergebnis: Der Lauf ist nicht bis zum Ende gekommen; "
                     "aufgeführt ist, was er bis dahin protokolliert hat.")
    for title, counted in (("Abgelehnte Zeilen nach Regel", s.rejections),
                           ("Beim Export abgelehnt, nach Regel", s.export_rejections),
                           ("Hinweise beim Export, nach Regel", s.export_warnings)):
        if counted:
            lines.append(f"- {title}:")
            lines += [f"  - {rule} (Feld {field}): {n}" for (field, rule), n in sorted(counted.items())]
    if s.export_problems:
        problems = "1 Problem" if s.export_problems == 1 else f"{s.export_problems} Probleme"
        lines.append(f"- Ameise-Datei: nicht geschrieben, die Exportprüfung hat {problems} gefunden")
    elif s.export_file is not None:
        lines.append(f"- Ameise-Datei: {s.export_file}")
        lines.append(f"- SHA-256 der Ameise-Datei: {s.export_sha256}; Exportprüfung: {s.export_problems} Probleme")
    text = "\n".join(lines) + "\n"
    return text if chain is None else text + "\n" + render_chain(chain)


def render_chain(chain: PriceChain) -> str:
    c, w = chain, chain.written
    lines = [f"## Netto-EK von Artikel {c.article}", ""]
    if c.status == "held":
        lines.append(f"- Lauf {c.batch_id} hat die Zeile des Artikels zur Werteprüfung zurückgehalten "
                     "(reparierte GTIN). Sie wurde nicht gespeichert und nicht exportiert.")
        return "\n".join(lines) + "\n"
    if c.status == "not_accepted":
        lines.append(f"- Lauf {c.batch_id} hat den Artikel nicht übernommen. Abgelehnte Zeilen protokolliert "
                     "der Lauf nach Zeilennummer, nicht nach Artikelnummer; welche Ablehnung den Artikel betraf, "
                     "lässt sich deshalb nicht angeben.")
        return "\n".join(lines) + "\n"
    lines.append({
        "exported": f"- Lauf {c.batch_id} hat den Artikel übernommen und in die Ameise-Datei geschrieben.",
        "rejected_at_export": f"- Lauf {c.batch_id} hat den Artikel übernommen, beim Export aber abgelehnt: "
                              + ", ".join(c.reasons),
        "export_refused": f"- Lauf {c.batch_id} hat den Artikel übernommen, die Exportprüfung hat die "
                          "Ameise-Datei aber verworfen; sie wurde nicht geschrieben.",
        "not_exported": f"- Lauf {c.batch_id} hat den Artikel übernommen, aber nicht exportiert: "
                        "der Lauf ist nicht bis zum Export gekommen.",
        "not_recorded": "- Ob dieser Lauf den Artikel übernommen hat, ist nicht protokolliert: der Lauf liegt vor "
                        "der Speicherung übernommener Artikel. Gezeigt ist der Stand nach diesem Lauf.",
    }[c.status])
    if w.batch_id != c.batch_id and c.status != "not_recorded":
        lines.append(f"- Lauf {c.batch_id} hat den Artikel übernommen und den Wert nicht geändert. "
                     f"Die Herkunft unten ist die des Laufs {w.batch_id}.")
    lines.append(f"- Wert: {_de(w.value)}")
    cell = f"{w.source.column}{w.source.row}" if w.source.column and w.source.row else "keine"
    lines.append(f"- Herkunft: Datei {w.source.file}, Blatt {w.source.sheet}, Zelle {cell}")
    if w.file_sha256:
        lines.append(f"- SHA-256 dieser Datei: {w.file_sha256}")
    if w.cells is None:
        lines.append("- Gelesene Zellen: nicht erfasst (gespeichert vor der Zellenerfassung)")
    else:
        read = f"Preis {cell} = {_cell(w.cells.price)}"
        if w.cells.per_column is not None:
            read += f", Preiseinheit {w.cells.per_column}{w.source.row} = {_cell(w.cells.per)}"
        else:
            read += ", keine Preiseinheit-Spalte (Preis je Einheit)"
        lines.append(f"- Gelesene Zellen: {read}")
    lines.append(f"- Art des Werts: {KINDS[w.kind]}")
    change = f"geändert (vorher {_de(w.previous)})" if w.change == "changed" else CHANGES[w.change]
    lines.append(f"- Geschrieben von Lauf {w.batch_id}: {change}")
    lines.append(NO_RULE)
    lines.append("- In der Ameise-Datei steht der Wert in der Spalte Netto-EK; seine Schreibweise dort legt das "
                 "Exportprogramm fest und ist nicht protokolliert.")
    lines += ["", "### Zuordnung", ""] + _render_mapping(w)
    return "\n".join(lines) + "\n"


def _render_mapping(w: Write) -> list[str]:
    m = w.mapping
    if m is None:
        return ["- Der schreibende Lauf hat keine Zuordnung protokolliert."]
    lines = []
    if m.price_header is None:
        lines.append("- Der Preis stammt aus keiner Spalte.")
    else:
        price_col = f" ({w.source.column})" if w.source.column else ""
        line = f"- Preis aus Spalte „{m.price_header}“{price_col}"
        if m.per_header is not None:
            per_col = f" ({w.cells.per_column})" if w.cells is not None and w.cells.per_column else ""
            line += f", Preiseinheit aus Spalte „{m.per_header}“{per_col}"
        lines.append(line)
    lines.append(f"- Zuordnung: Version {m.version}, bestätigt von {m.confirmed_by} am {when(m.confirmed_at)}")
    k = m.confirmation
    if k is None:
        lines.append("- Die Zuordnung stammt aus einer Zuordnungsdatei; ein Zuordnungsvorschlag ist nicht protokolliert.")
        return lines
    model = k.model or "(Modell nicht protokolliert)"
    lines.append(f"- Vorgeschlagen vom Sprachmodell {model} (Prompt {k.prompt_version}) in Batch {k.proposal_batch}")
    for r in k.reviews:
        decided = (f"von {m.confirmed_by} übernommen" if not r.corrected
                   else f"von {m.confirmed_by} korrigiert zu {r.chosen}")
        lines.append(f"  - „{r.column}“ → {r.proposed}, Konfidenz {percent(r.confidence)}; {decided}")
    lines.append(CONFIDENCE)
    lines.append(f"- Bestätigt in Batch {k.batch_id}")
    return lines


def when(stored: str | None) -> str:
    """A stored time as 28.10.2026, 20:05 UTC, a stored date as 22.10.2026;
    anything else as stored."""
    if stored is None:
        return "nicht protokolliert"
    try:
        if len(stored) == 10:
            return date.fromisoformat(stored).strftime("%d.%m.%Y")
        at = datetime.fromisoformat(stored)
    except ValueError:
        return stored
    if at.tzinfo is None:
        return at.strftime("%d.%m.%Y, %H:%M")  # no offset stored: no zone claimed
    return at.astimezone(timezone.utc).strftime("%d.%m.%Y, %H:%M UTC")


def _de(value) -> str:
    return "leer" if value is None else str(value).replace(".", ",")


def _cell(value) -> str:
    if isinstance(value, str):
        return f"„{value}“ (Textzelle)"
    return f"{_de(value)} (Zahlenzelle)"


def percent(confidence: float | None) -> str:
    """Rounded down, so 100 % means every cell passed (Kaiser's Preis, 2 of
    5,175 failing, is 99,9 %). Through its decimal text, so 0.965 stays 96,5."""
    if confidence is None:
        return "keine"
    share = (Decimal(str(confidence)) * 100).quantize(Decimal("0.1"), rounding=ROUND_DOWN)
    return f"{_de(share)} %"
