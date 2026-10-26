"""The eval harness (#12, D25): runs the pipeline for each Supplier into a fresh
store, measures the output against that Supplier's ground truth, and fails when
identifier exact match is below 100 % for any Supplier (D16 item 5). Manual,
never part of CI. Wiring only; the numbers come from `metrics.py`."""

import csv
import json
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from stammdaten.eval.metrics import (
    Match,
    assignments,
    field_accuracy_by_kind,
    identifier_exact_match,
    mapping_accuracy,
)
from stammdaten.mapping import load_mapping_file
from stammdaten.pipeline import REFUSALS, load_pin, run
from stammdaten.store import Store

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = Path(__file__).resolve().parents[1]

# The Ameise columns that hold identifiers, read back with Python's csv module,
# not the Exporter's code (global rule 1).
EXPORTED_IDENTIFIERS = {"Artikelnummer (Lieferant)": "supplier_article_number", "HAN": "manufacturer_part_number",
                        "GTIN": "gtin"}

NOT_MEASURED = {
    "review_share": "not measured: no Value Review until #17",
    "corrected_by_band": "not measured: no Mapping Proposals until #15",
}


class EvalRefused(ValueError):
    """The eval can't give numbers that are this run's own."""


@dataclass(frozen=True)
class Supplier:
    name: str
    input: Path
    pin: Path  # the ground truth's source.toml (D24)
    mapping: Path  # the mapping a run is measured with; for A the hand-coded baseline
    ground_truth: Path


SUPPLIERS = [
    Supplier("WAGO", ROOT / "input/EURO-Preisliste-202620-V0926.xlsx",
             PACKAGE / "eval/ground_truth/wago_v0926.source.toml",
             PACKAGE / "suppliers/wago_v0926.toml",
             PACKAGE / "eval/ground_truth/wago_v0926.csv"),
]


def evaluate(suppliers: list[Supplier], workdir: Path, started_by: str) -> dict:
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
        results = [_evaluate_one(store, s, workdir, started_by) for s in suppliers]
    finally:
        store.conn.close()
    report = {
        "started_by": started_by,
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(_git("status", "--porcelain")),
        "workdir": str(workdir),
        "suppliers": results,
        "passed": all(r["passed"] for r in results),
    }
    (workdir / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def _evaluate_one(store: Store, supplier: Supplier, workdir: Path, started_by: str) -> dict:
    result = {"supplier": supplier.name, "input": str(supplier.input), "passed": False}
    if not supplier.input.exists():
        return {**result, "status": "missing input"}  # D25: a skipped Supplier fails the eval
    out = workdir / f"{supplier.name}_ameise.csv"
    try:
        ran = run(store, supplier=supplier.name, input_path=supplier.input, pin=load_pin(supplier.pin),
                  mapping_file=supplier.mapping, out_path=out, started_by=started_by)
    except REFUSALS as e:
        return {**result, "status": f"refused ({type(e).__name__}): {e}"}

    truth = _read_csv(supplier.ground_truth, ",")
    exported = [{EXPORTED_IDENTIFIERS[k]: v for k, v in row.items() if k in EXPORTED_IDENTIFIERS}
                for row in _read_csv(out, ";")]
    identifiers = identifier_exact_match(truth, exported)
    fields = field_accuracy_by_kind(truth, store.records(supplier.name))
    return {
        **result,
        "status": "ran",
        "passed": identifiers.rate == 1.0,
        "batch_id": ran.batch_id,
        "csv": str(out),
        "counts": {"read": ran.read, "accepted": ran.accepted, "rejected": ran.rejected,
                   "written": ran.written, "rejected_at_export": ran.rejected_at_export},
        "identifier_exact_match": _match(identifiers),
        "mapping_accuracy": _match(mapping_accuracy(_used_mapping(store, supplier.name, ran.batch_id),
                                                    assignments(load_mapping_file(supplier.mapping)[0]))),
        "field_accuracy": {
            **{kind.value: _match(m) for kind, m in fields.by_kind.items()},
            "missing": _match(fields.missing),
            "no_output": fields.no_output,
        },
        **NOT_MEASURED,
    }


def _used_mapping(store: Store, supplier: str, batch_id: str) -> dict:
    """The confirmed mapping this batch ran with, as its `mapping` event names it."""
    [version] = [e.payload["version"] for e in store.stage_events()
                 if e.batch_id == batch_id and e.stage == "mapping"]
    [mapping] = [m for m in store.mappings(supplier) if m.version == version]
    return assignments(mapping)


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
        if r["status"] != "ran":
            continue
        c = r["counts"]
        lines.append(f"  rows: read {c['read']}, accepted {c['accepted']}, rejected {c['rejected']}, "
                     f"written {c['written']}, rejected at export {c['rejected_at_export']}")
        lines.append(f"  identifier exact match: {_share(r['identifier_exact_match'])}")
        lines.append(f"  mapping accuracy per column: {_share(r['mapping_accuracy'])}")
        fa = r["field_accuracy"]
        for line, m in fa.items():
            if line != "no_output":
                lines.append(f"  field accuracy, {line}: {_share(m)}")
        lines.append(f"  ground-truth rows with no record: {len(fa['no_output'])}")
        lines += [f"  {name.replace('_', ' ')}: {text}" for name, text in NOT_MEASURED.items()]
    lines.append(f"Results: {Path(report['workdir']) / 'results.json'}")
    lines.append("Eval passed" if report["passed"] else "Eval FAILED")
    return "\n".join(lines)


def _share(m: dict) -> str:
    rate = "no rate" if m["rate"] is None else f"{m['rate']:.2%}"
    misses = f", misses {m['misses']}" if m["misses"] else ""
    return f"{m['matched']}/{m['total']} ({rate}){misses}"
