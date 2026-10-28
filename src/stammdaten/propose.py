"""Mapping Proposals (D12, D13, D29): for a Supplier with no confirmed Supplier
Mapping, the model proposes a target for every source column, and each proposal
gets a Confidence from the column's values. On the LLM side of the package
(rule 2); proposals are logged and returned, never used without a Mapping
Confirmation (#16). `python -m stammdaten.propose` runs it on one Supplier
file; `__main__.py` stays on the deterministic side."""

import argparse
import getpass
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from stammdaten.confidence import TARGETS, column_confidence
from stammdaten.llm import LLM, GroqLLM, LLMError, load_key
from stammdaten.mapping import SupplierMapping, UnconfirmedMapping
from stammdaten.reader import RawRow, read_xlsx
from stammdaten.record import FIELDS
from stammdaten.store import Store

ROOT = Path(__file__).resolve().parents[2]
PROMPT_VERSION = "column-mapping/1"
NONE = "none"
SELF_REPORTS = ("high", "medium", "low")

SCHEMA = {
    "type": "object",
    "properties": {
        "mappings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column": {"type": "string"},
                    "field": {"type": "string", "enum": [*TARGETS, NONE]},
                    "self_report": {"type": "string", "enum": list(SELF_REPORTS)},
                },
                "required": ["column", "field", "self_report"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["mappings"],
    "additionalProperties": False,
}


def messages(headers: list[str]) -> list[dict]:
    """Prompt column-mapping/1: the headers only, never a cell value (D29)."""
    return [
        {"role": "system", "content": (
            "You map the column headers of a supplier's price list to the fields of an article record. "
            f"Fields: {', '.join(FIELDS)}. Use 'net_purchase_price.per' for the column giving the quantity "
            "a price is for, and 'none' for a column that fits no field. Answer once for every header, "
            "spelt exactly as given, and say how sure you are as high, medium or low.")},
        {"role": "user", "content": "Column headers: " + json.dumps(headers, ensure_ascii=False)},
    ]


@dataclass(frozen=True)
class MappingProposal:
    column: str
    target: str
    self_report: str  # logged, never used (D12)
    confidence: float | None  # None for `none`: no field rule to check it against


class ProposalRefused(ValueError):
    """The model's answer doesn't name every source header exactly once."""


def propose_mapping(store: Store, llm: LLM, supplier: str, headers: list[str],
                    rows: list[RawRow]) -> SupplierMapping | list[MappingProposal]:
    """The Supplier's confirmed mapping if it has one, with no LLM call (rule 2);
    otherwise one Mapping Proposal per header, in the source's order."""
    try:
        return store.confirmed_mapping(supplier)
    except UnconfirmedMapping:
        pass
    if not rows:
        raise ValueError("no rows read, so no Confidence to give a proposal")
    result = llm.complete_json(prompt_version=PROMPT_VERSION, messages=messages(list(headers)), schema=SCHEMA)
    answered = {m["column"]: m for m in result["mappings"]}
    _check_columns([m["column"] for m in result["mappings"]], headers, store, supplier)

    weight_headers = [h for h in headers if answered[h]["field"] == "weight"]
    proposals = []
    for header in headers:
        target, self_report = answered[header]["field"], answered[header]["self_report"]
        confidence = None if target == NONE else column_confidence(target, header, rows, weight_headers)
        proposals.append(MappingProposal(header, target, self_report, confidence))
        store.log_stage("mapping_proposal", {
            "supplier": supplier, "prompt_version": PROMPT_VERSION, "column": header,
            "field": target, "confidence": confidence, "self_report": self_report,
        })
    return proposals


def _check_columns(columns: list[str], headers: list[str], store: Store, supplier: str) -> None:
    """Every header once, byte for byte (D29). A column the model made up is
    counted, never logged: it is response text (D28)."""
    counts = Counter(columns)
    unknown = sum(1 for column in counts if column not in headers)
    missing = [h for h in headers if h not in counts]
    duplicate = [h for h in headers if counts[h] > 1]
    if unknown or missing or duplicate:
        store.log_stage("mapping_proposal_refused", {
            "supplier": supplier, "prompt_version": PROMPT_VERSION,
            "unknown": unknown, "missing": missing, "duplicate": duplicate,
        })
        raise ProposalRefused(f"the answer names {unknown} unknown column(s), "
                              f"leaves out {missing} and repeats {duplicate}")


# --- command line

REFUSALS = (OSError, ValueError, TypeError, LLMError)  # ProposalRefused is a ValueError


def main(argv: list[str] | None = None, *, env_file: Path = ROOT / ".env", llm_factory=GroqLLM) -> int:
    parser = argparse.ArgumentParser(prog="python -m stammdaten.propose",
                                     description="Mapping Proposals for one Supplier file, ranked by Confidence")
    parser.add_argument("--supplier", default="B")
    parser.add_argument("--input", type=Path, default=ROOT / "input/supplier_b/B-Preisliste-seed13.xlsx")
    parser.add_argument("--db", type=Path, default=ROOT / "out/stammdaten.sqlite")
    parser.add_argument("--by", default=getpass.getuser(), help="who started the proposal run")
    args = parser.parse_args(argv)

    key = load_key(env_file)
    if not key:
        print("No key: set GROQ_API_KEY or fill it in .env", file=sys.stderr)
        return 1
    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store.open(args.db)
    try:
        batch_id = store.open_batch(args.by)
        try:
            rows = read_xlsx(args.input, store)
            # the headers the reader logged for this read, empty columns included
            headers = [e.payload for e in store.stage_events()
                       if e.batch_id == batch_id and e.stage == "read"][-1]["headers"]
            result = propose_mapping(store, llm_factory(store, key), args.supplier, headers, rows)
        except BaseException as e:
            store.close_batch("failed")
            if isinstance(e, REFUSALS):
                print(f"Proposal failed ({type(e).__name__}): {e}", file=sys.stderr)
                return 1
            raise
        store.close_batch("finished")
    finally:
        store.conn.close()

    if isinstance(result, SupplierMapping):
        print(f"Batch {batch_id}: {args.supplier} has confirmed mapping version {result.version}; "
              "nothing proposed (rule 2).")
        return 0
    print(f"Batch {batch_id}: {len(result)} Mapping Proposals for {args.supplier}, highest Confidence first")
    print("Confidence	Column	Field	Self-report")
    for p in sorted(result, key=lambda p: (p.confidence is None, -(p.confidence or 0))):
        confidence = "-" if p.confidence is None else f"{p.confidence:.1%}"
        print(f"{confidence}	{p.column}	{p.target}	{p.self_report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
