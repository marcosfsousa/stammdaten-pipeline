"""The end-to-end run (#11, D24): one Supplier file to an Ameise CSV under one
batch ID. Hash check → read → mapping → normalisation → validation → upsert →
export → export validation. Every stage is plain code (rule 2)."""

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

from stammdaten.ameise import check_ameise_file, export_ameise
from stammdaten.mapping import MappingState, UnconfirmedMapping, store_confirmed_file
from stammdaten.reader import read_xlsx
from stammdaten.rows import process_rows
from stammdaten.store import Store


class PinMismatch(ValueError):
    """The input is not the file the ground truth was checked against."""


class ExportInvalid(ValueError):
    """Export validation refused the written file."""


# What a run refuses: a missing or unreadable file, a file that fails the pin
# or the reader (ValueError, TypeError for a refused cell type, D21), a mapping
# file that isn't confirmed (ValueError) or a stored one that isn't
# (UnconfirmedMapping), and a refused export. The batch is already closed as
# `failed`; anything else is a bug and keeps its traceback.
REFUSALS = (OSError, ValueError, TypeError, UnconfirmedMapping, PinMismatch, ExportInvalid)


@dataclass(frozen=True)
class Pin:
    file: str
    sha256: str


def load_pin(path: Path) -> Pin:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    return Pin(data["file"], data["sha256"])


@dataclass(frozen=True)
class RunResult:
    batch_id: str
    out_path: Path
    read: int
    accepted: int
    rejected: int
    held: int  # waiting for Value Review: not written until a decision is stored and the run repeated (D31)
    written: int
    rejected_at_export: int


def run(store: Store, *, supplier: str, input_path: Path, pin: Pin, mapping_file: Path | None,
        out_path: Path, started_by: str, currency: str = "EUR") -> RunResult:
    """`mapping_file` is a mapping file a human confirmed; None takes the mapping
    already confirmed in the store, e.g. by `python -m stammdaten confirm` (D30)."""
    input_path, out_path = Path(input_path), Path(out_path)
    batch_id = store.open_batch(started_by)
    try:
        _check_pin(store, input_path, pin)
        if mapping_file is None:
            _check_stored(store, supplier)
        else:
            store_confirmed_file(store, mapping_file)  # raises unless a human confirmed it (rule 7)
        rows = read_xlsx(input_path, store)
        _check_read(store, batch_id, input_path, pin)
        process_rows(store, supplier, rows)
        keys = store.accepted_keys(batch_id, supplier)  # the stored list, not the run's memory (#66)
        if keys is None:
            raise RuntimeError(f"batch {batch_id} stored fewer accepted records than it counted")
        _export(store, supplier, out_path, currency, set(keys))
        counts = _counts(store, batch_id)
        store.log_stage("run", {"supplier": supplier, "file": str(out_path), **counts})
    except BaseException:
        store.close_batch("failed")
        raise
    store.close_batch("finished")
    return RunResult(batch_id, out_path, **counts)


def _check_stored(store: Store, supplier: str) -> None:
    """Refuse before reading, as an unconfirmed mapping file is. process_rows
    asks the store again and logs the version it uses (rule 2)."""
    versions = store.mappings(supplier)
    if not versions:
        raise UnconfirmedMapping(f"{supplier} has no Supplier Mapping")
    if versions[-1].state is not MappingState.CONFIRMED:
        raise UnconfirmedMapping(f"{supplier} mapping version {versions[-1].version} is not confirmed")


def _check_pin(store: Store, path: Path, pin: Pin) -> None:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    _compare(store, path.name, h.hexdigest(), pin, log_match=True)


def _check_read(store: Store, batch_id: str, path: Path, pin: Pin) -> None:
    """The check before reading opened the file once; the reader opened it
    again. Compare the hash of the bytes the reader parsed too, so the run
    can't pass the pin on one file and read another (#33 review)."""
    [read] = [e.payload for e in store.stage_events() if e.batch_id == batch_id and e.stage == "read"]
    _compare(store, path.name, read["sha256"], pin, log_match=False)  # a match is the read event itself


def _compare(store: Store, name: str, sha256: str, pin: Pin, log_match: bool) -> None:
    match = name == pin.file and sha256 == pin.sha256
    if log_match or not match:
        store.log_stage("hash_check", {
            "file": name, "expected_file": pin.file,
            "sha256": sha256, "expected_sha256": pin.sha256, "match": match,
        })
    if not match:
        raise PinMismatch(f"{name} (SHA-256 {sha256}) is not the pinned {pin.file} (SHA-256 {pin.sha256})")


def _export(store: Store, supplier: str, out_path: Path, currency: str, keys: set[str]) -> None:
    """Write under a temporary name; only a file export validation accepts gets
    the final name, so a refused file never sits where an import would find it (D24)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    try:
        export_ameise(store, supplier, tmp, currency=currency, keys=keys)
        problems = check_ameise_file(tmp)
        store.log_stage("export_check", {
            "file": str(out_path),
            "problems": [{"line": p.line, "column": p.column, "rule": p.rule} for p in problems],
        })
        if problems:
            raise ExportInvalid(f"export validation refused {out_path.name}: {len(problems)} problem(s)")
        tmp.replace(out_path)
    finally:
        tmp.unlink(missing_ok=True)


def _counts(store: Store, batch_id: str) -> dict:
    """Counted from this batch's own stage events, so the summary is what the
    stages logged, not what the run believes it did (rule 6)."""
    events = [e for e in store.stage_events() if e.batch_id == batch_id]

    def one(stage):
        [payload] = [e.payload for e in events if e.stage == stage]  # a run reads one file
        return payload

    read, normalise, export = one("read"), one("normalise"), one("export")
    return {
        "read": read["rows"],
        "accepted": normalise["accepted"],
        "rejected": normalise["rejected"],
        "held": normalise["held"],
        "written": export["rows_written"],
        "rejected_at_export": export["rows_rejected"],
    }
