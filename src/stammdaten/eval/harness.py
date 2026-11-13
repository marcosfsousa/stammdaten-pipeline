"""The eval harness (#12, D25; #18, D32): runs the pipeline for each Supplier into
a fresh store, measures the output against that Supplier's ground truth, and
fails when identifier exact match is below 100 % for any Supplier (D16 item 5).
Manual, never part of CI. Wiring only; the numbers come from `metrics.py`.

With a proposer (`python -m stammdaten.eval`, on the LLM side) each Supplier is
proposed, confirmed by a scripted human from its mapping file, and run on the
stored mapping. Without one (`python -m stammdaten eval`) it runs on its mapping
file. Either way, rows held for Value Review are decided from the ground truth
and the run repeated (D32)."""

import csv
import json
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from stammdaten.confirm import build_mapping, confirm, logged_proposals
from stammdaten.eval.metrics import (
    KEY,
    Match,
    assignments,
    corrections,
    field_accuracy_by_kind,
    identifier_exact_match,
    mapping_accuracy,
    rejection_match,
    review_share,
    value_review_truth,
)
from stammdaten.mapping import NONE, Column, MappingProposal, SupplierMapping, load_mapping_file
from stammdaten.pipeline import REFUSALS, Pin, _check_pin, _check_read, load_pin, run
from stammdaten.reader import read_xlsx
from stammdaten.review import pending_items, record
from stammdaten.store import Store
from stammdaten.value_review import ValueReview

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = Path(__file__).resolve().parents[1]

# The Ameise columns that hold identifiers, read back with Python's csv module,
# not the Exporter's code (global rule 1).
EXPORTED_IDENTIFIERS = {"Artikelnummer (Lieferant)": "supplier_article_number", "HAN": "manufacturer_part_number",
                        "GTIN": "gtin"}

NO_LLM_STEP = "not measured: no LLM step"

# A proposer is the LLM side's, handed in (rule 2): store, Supplier, headers read, rows read.
Proposer = Callable[[Store, str, list[str], list], list[MappingProposal]]


class EvalRefused(ValueError):
    """The eval can't give numbers that are this run's own."""


@dataclass(frozen=True)
class Supplier:
    name: str
    input: Path
    pin: Path  # the ground truth's source.toml (D24)
    mapping: Path  # the mapping truth (D32); without an LLM step, also the mapping the run uses
    ground_truth: Path
    expected_rejections: Path | None = None  # D27; None: not measured
    fetch: str = ""  # how to get a missing input


SUPPLIERS = [
    Supplier("WAGO", ROOT / "input/EURO-Preisliste-202620-V0926.xlsx",
             PACKAGE / "eval/ground_truth/wago_v0926.source.toml",
             PACKAGE / "suppliers/wago_v0926.toml",
             PACKAGE / "eval/ground_truth/wago_v0926.csv",
             fetch="python scripts/fetch_v0926.py (README, Setup)"),
    Supplier("B", ROOT / "input/supplier_b/B-Preisliste-seed13.xlsx",
             PACKAGE / "eval/ground_truth/supplier_b.source.toml",
             PACKAGE / "suppliers/supplier_b.toml",
             ROOT / "input/supplier_b/ground_truth.csv",
             expected_rejections=ROOT / "input/supplier_b/expected_rejections.csv",
             fetch="python -m stammdaten.eval.generator_b"),
    # D35; its Rejections are checked by count in a local-only test, not row by row (#62)
    Supplier("Kaiser", ROOT / "input/Excel_DE-Kaiser-Preisdaten_2026-07-01.xlsx",
             PACKAGE / "eval/ground_truth/kaiser_2026-07-01.source.toml",
             PACKAGE / "suppliers/kaiser_2026-07-01.toml",
             PACKAGE / "eval/ground_truth/kaiser_2026-07-01.csv",
             fetch="python scripts/fetch_kaiser.py (README, Setup)"),
]


def evaluate(suppliers: list[Supplier], workdir: Path, started_by: str, propose: Proposer | None = None) -> dict:
    """One fresh store for the whole eval run (D25); the results file goes next to it.
    Field accuracy reads every record of a Supplier in the store, so a store an
    earlier run left, or two Suppliers of one name, would score records this run
    didn't produce (#35 review). Both are refused before anything runs."""
    names = [s.name for s in suppliers]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise EvalRefused(f"Suppliers named more than once: {', '.join(twice)}")
    db = workdir / "stammdaten.sqlite"
    if db.exists():
        raise EvalRefused(f"{workdir} already holds a store; an eval run needs a fresh one")
    workdir.mkdir(parents=True, exist_ok=True)
    store = Store.open(db)
    try:
        results = [_evaluate_one(store, s, workdir, started_by, propose) for s in suppliers]
    finally:
        store.conn.close()
    report = {
        "started_by": started_by,
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(_git("status", "--porcelain")),
        "workdir": str(workdir),
        "llm_step": propose is not None,
        "suppliers": results,
        "passed": all(r["passed"] for r in results),
    }
    (workdir / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def _evaluate_one(store: Store, supplier: Supplier, workdir: Path, started_by: str,
                  propose: Proposer | None) -> dict:
    result = {"supplier": supplier.name, "input": str(supplier.input), "passed": False}
    absent = [str(p) for p in (supplier.input, supplier.ground_truth, supplier.expected_rejections)
              if p is not None and not p.exists()]
    if absent:  # D25: a skipped Supplier fails the eval
        return {**result, "status": "missing input", "missing": absent, "fetch": supplier.fetch}
    # One Supplier's bad input fails that Supplier, and the others still get their
    # results (PR #52 review); KeyError is a CSV or pin file without a column it needs.
    try:
        return {**result, **_measure(store, supplier, workdir, started_by, propose)}
    except (*REFUSALS, EvalRefused, KeyError) as e:
        return {**result, "status": _refused(e)}


def _measure(store: Store, supplier: Supplier, workdir: Path, started_by: str, propose: Proposer | None) -> dict:
    by = f"eval:{started_by}"  # the scripted human, never read as a real one (D32)
    truth_mapping = load_mapping_file(supplier.mapping)[0]
    pin = load_pin(supplier.pin)

    llm, confirmation, proposed = NO_LLM_STEP, None, None
    if propose is not None:
        try:  # the proposer is the LLM side's: any way it fails refuses the Supplier (D32)
            proposal_batch, proposals = _propose(store, supplier, pin, propose, started_by)
        except Exception as e:
            return {"status": _refused(e)}
        llm = _llm_record(store, proposal_batch)
        proposed = {p.column: frozenset() if p.target == NONE else frozenset({p.target}) for p in proposals}
    out = workdir / f"{supplier.name}_ameise.csv"
    mapping_file = supplier.mapping if propose is None else None

    def run_once():
        return run(store, supplier=supplier.name, input_path=supplier.input, pin=pin,
                   mapping_file=mapping_file, out_path=out, started_by=started_by)

    if propose is not None:
        confirmation = _confirm(store, supplier.name, truth_mapping, proposal_batch, by, started_by)
    runs = [run_once()]
    held = list(pending_items(store, supplier.name).items)
    truth = _read_csv(supplier.ground_truth, ",")
    reviewed = value_review_truth([asdict(h) for h in held], {row[KEY]: row["gtin"] for row in truth})
    if held:
        _decide(store, supplier.name, held, reviewed.decisions, by, runs[0].batch_id, started_by)
        runs.append(run_once())

    final = runs[-1]
    exported = [{EXPORTED_IDENTIFIERS[k]: v for k, v in row.items() if k in EXPORTED_IDENTIFIERS}
                for row in _read_csv(out, ";")]
    identifiers = identifier_exact_match(truth, exported)
    fields = field_accuracy_by_kind(truth, store.records(supplier.name))
    if proposed is None:
        # by construction: the mapping the run used is the mapping file (D25)
        mapping = mapping_accuracy(_used_mapping(store, supplier.name, final.batch_id), assignments(truth_mapping))
    else:
        mapping = mapping_accuracy(assignments(truth_mapping), proposed)
    return {
        "status": "ran",
        "passed": identifiers.rate == 1.0,
        "batch_id": final.batch_id,
        "csv": str(out),
        "counts": _counts(final),
        "runs": [{"batch_id": r.batch_id, **_counts(r)} for r in runs],
        "llm": llm,
        "confirmation": confirmation,
        "identifier_exact_match": _match(identifiers),
        "mapping_accuracy": {**_match(mapping),
                             "basis": "by construction" if proposed is None else "LLM proposal"},
        "field_accuracy": {
            **{kind.value: _match(m) for kind, m in fields.by_kind.items()},
            "missing": _match(fields.missing),
            "no_output": fields.no_output,
        },
        "review_share": _match(review_share(runs[0].read, [(h.supplier_article_number, h.header) for h in held])),
        "value_review": {
            "decisions": {key: [d.value, value] for key, (d, value) in reviewed.decisions.items()},
            "corrected": _match(reviewed.corrected),
            "decided_by": by,
        },
        "rejections": _rejections(store, supplier, final.batch_id),
        "corrected_by_band": NO_LLM_STEP if propose is None else _corrections(store, supplier.name),
    }


def _propose(store: Store, supplier: Supplier, pin: Pin, propose: Proposer,
             started_by: str) -> tuple[str, list[MappingProposal]]:
    """One proposal batch: the run's own pin checks, the read, the proposer."""
    batch_id = store.open_batch(started_by)
    try:
        _check_pin(store, supplier.input, pin)
        rows = read_xlsx(supplier.input, store)
        _check_read(store, batch_id, supplier.input, pin)
        # the headers the reader logged for this read, empty columns included
        headers = [e.payload for e in store.stage_events()
                   if e.batch_id == batch_id and e.stage == "read"][-1]["headers"]
        proposals = propose(store, supplier.name, headers, rows)
        if isinstance(proposals, SupplierMapping):
            raise EvalRefused(f"{supplier.name} already has a confirmed mapping in a fresh store")
    except BaseException:
        store.close_batch("failed")
        raise
    store.close_batch("finished")
    return batch_id, proposals


def _confirm(store: Store, supplier: str, truth: SupplierMapping, proposal_batch: str, by: str,
             started_by: str) -> dict:
    """The scripted Mapping Confirmation (D32): every answer and entry from the
    truth file, checked to give the truth file before anything is written."""
    answers = {}
    for header, fields in assignments(truth).items():
        if len(fields) > 1:
            raise EvalRefused(f"{header} feeds {sorted(fields)} in the truth file: no one answer gives that")
        answers[header] = next(iter(fields), NONE)
    fills = {field: entry for field, entry in truth.fields.items() if not isinstance(entry, Column)}
    logged = logged_proposals(store, supplier, proposal_batch)
    built = build_mapping(supplier, logged.headers, answers, fills)
    if (built.fields, built.headers) != (truth.fields, truth.headers):
        raise EvalRefused(f"the confirmation of {supplier} would not give its mapping file")
    store.open_batch(started_by)
    try:
        confirmed = confirm(store, supplier, by, logged, answers, fills)
    except BaseException:
        store.close_batch("failed")
        raise
    store.close_batch("finished")
    return {"version": confirmed.version, "confirmed_by": confirmed.confirmed_by,
            "proposal_batch": proposal_batch}


def _decide(store: Store, supplier: str, held, decisions: dict, by: str, pending_batch: str,
            started_by: str) -> None:
    """Record the decisions the ground truth calls for (D32), as `review` records a human's."""
    reviews = [ValueReview(supplier, h.supplier_article_number, h.header, h.raw, h.proposed,
                           *decisions[h.supplier_article_number], by, pending_batch) for h in held]
    store.open_batch(started_by)
    try:
        record(store, reviews)
    except BaseException:
        store.close_batch("failed")
        raise
    store.close_batch("finished")


def mapping_reviews(store: Store, supplier: str) -> list[tuple[float | None, bool]]:
    """(Confidence, corrected) per `mapping_review` event of the Supplier, from
    finished batches only, so a failed confirmation's events don't count (D30)."""
    return [(e.payload["confidence"], e.payload["corrected"]) for e in store.stage_events()
            if e.stage == "mapping_review" and e.payload["supplier"] == supplier
            and store.batch_status(e.batch_id) == "finished"]


def _corrections(store: Store, supplier: str) -> dict:
    result = corrections(mapping_reviews(store, supplier))
    return {"bands": [{**asdict(b), "rate": b.rate} for b in result.bands], "none": _match(result.none)}


def _rejections(store: Store, supplier: Supplier, batch_id: str) -> dict | str:
    if supplier.expected_rejections is None:
        return f"not measured: no expected Rejections for {supplier.name}"
    expected = [(int(r["row"]), r["field"], r["rule"]) for r in _read_csv(supplier.expected_rejections, ",")]
    logged = [(e.payload["row"], e.payload["field"], e.payload["rule"]) for e in store.stage_events()
              if e.batch_id == batch_id and e.stage == "reject"]
    m = rejection_match(expected, logged)
    return {"matched": m.matched, "total": m.total, "rate": m.rate, "missing": m.missing,
            "unexpected": m.unexpected}


def _llm_record(store: Store, proposal_batch: str) -> dict:
    """What the proposal batch logged about its LLM calls (D28), for the numbers (D32)."""
    events = [e for e in store.stage_events() if e.batch_id == proposal_batch]
    versions = sorted({e.payload["prompt_version"] for e in events if e.stage == "mapping_proposal"})
    calls = [{k: e.payload.get(k) for k in ("model", "prompt_version", "outcome", "status", "cause",
                                            "request_id", "usage")}
             for e in events if e.stage == "llm_call"]
    return {"proposal_batch": proposal_batch, "prompt_version": versions[0] if len(versions) == 1 else versions,
            "calls": calls}


def _used_mapping(store: Store, supplier: str, batch_id: str) -> dict:
    """The confirmed mapping this batch ran with, as its `mapping` event names it."""
    [version] = [e.payload["version"] for e in store.stage_events()
                 if e.batch_id == batch_id and e.stage == "mapping"]
    [mapping] = [m for m in store.mappings(supplier) if m.version == version]
    return assignments(mapping)


def _counts(ran) -> dict:
    return {"read": ran.read, "accepted": ran.accepted, "rejected": ran.rejected, "held": ran.held,
            "written": ran.written, "rejected_at_export": ran.rejected_at_export}


def _refused(e: Exception) -> str:
    return f"refused ({type(e).__name__}): {e}"


def _read_csv(path: Path, delimiter: str) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def _match(m: Match) -> dict:
    return {**asdict(m), "rate": m.rate}


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def default_workdir() -> Path:
    return ROOT / "out/eval" / datetime.now().strftime("%Y%m%d-%H%M%S")


def summary(report: dict) -> str:
    lines = []
    for r in report["suppliers"]:
        lines.append(f"{r['supplier']}: {r['status']}" + ("" if r["passed"] else " — FAILED"))
        if r["status"] == "missing input":
            lines += [f"  missing: {path}" for path in r["missing"]]
            if r["fetch"]:
                lines.append(f"  to get it: {r['fetch']}")
        if r["status"] != "ran":
            continue
        llm = r["llm"]
        if isinstance(llm, str):
            lines.append(f"  LLM: {llm}")
        else:
            for call in llm["calls"]:
                tokens = (call["usage"] or {}).get("total_tokens")
                lines.append(f"  LLM: {call['model']}, prompt {call['prompt_version']}, {call['outcome']}, "
                             f"request {call['request_id']}, {tokens} tokens")
        for i, c in enumerate(r["runs"], 1):
            lines.append(f"  run {i}: read {c['read']}, accepted {c['accepted']}, rejected {c['rejected']}, "
                         f"held {c['held']}, written {c['written']}, rejected at export {c['rejected_at_export']}")
        lines.append(f"  identifier exact match: {_share(r['identifier_exact_match'])}")
        lines.append(f"  mapping accuracy per column ({r['mapping_accuracy']['basis']}): "
                     f"{_share(r['mapping_accuracy'])}")
        fa = r["field_accuracy"]
        for line, m in fa.items():
            if line != "no_output":
                lines.append(f"  field accuracy, {line}: {_share(m)}")
        lines.append(f"  ground-truth rows with no record: {len(fa['no_output'])}")
        lines.append(f"  rows sent to Value Review: {_share(r['review_share'])}")
        lines.append(f"  Value Review items needing correction: {_share(r['value_review']['corrected'])}")
        rej = r["rejections"]
        lines.append(f"  expected Rejections: {rej}" if isinstance(rej, str) else
                     f"  expected Rejections: {rej['matched']}/{rej['total']}, missing {len(rej['missing'])}, "
                     f"unexpected {len(rej['unexpected'])}")
        bands = r["corrected_by_band"]
        if isinstance(bands, str):
            lines.append(f"  Mapping Proposals corrected per Confidence band: {bands}")
        else:
            for b in bands["bands"]:
                rate = "no rate" if b["rate"] is None else f"{b['rate']:.2%}"
                lines.append(f"  corrected, Confidence {b['low']}–{b['high']}: {b['corrected']}/{b['total']} ({rate})")
            lines.append(f"  corrected, proposed as none: {_share(bands['none'])}")
    lines.append(f"Results: {Path(report['workdir']) / 'results.json'}")
    lines.append("Eval passed" if report["passed"] else "Eval FAILED")
    return "\n".join(lines)


def _share(m: dict) -> str:
    rate = "no rate" if m["rate"] is None else f"{m['rate']:.2%}"
    misses = f", misses {m['misses']}" if m["misses"] else ""
    return f"{m['matched']}/{m['total']} ({rate}){misses}"
