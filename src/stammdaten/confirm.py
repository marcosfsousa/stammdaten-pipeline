"""Mapping Confirmation (#16, D30): a human reviews a Supplier's logged Mapping
Proposals, corrects them where needed, and confirms one Supplier Mapping (rule 7).
On the deterministic side: it reads what the proposal run logged and never calls
the model (rule 2)."""

from dataclasses import dataclass

from stammdaten.confidence import PER, TARGETS
from stammdaten.mapping import (NONE, Column, Constant, Entry, MappingProposal, MappingState, Missing, SameAs,
                                SupplierMapping, entry_to_dict)
from stammdaten.record import FIELDS
from stammdaten.store import Store

PRICE = "net_purchase_price"


class ConfirmationRefused(ValueError):
    """Nothing to confirm, or nothing that may be confirmed."""


@dataclass(frozen=True)
class LoggedProposals:
    """One proposal run's Mapping Proposals for a Supplier, read back from its log."""

    batch_id: str
    prompt_version: str
    headers: tuple[str, ...]  # as the proposal run read them, empty columns included
    proposals: list[MappingProposal]


def logged_proposals(store: Store, supplier: str, batch: str | None = None) -> LoggedProposals:
    """The Mapping Proposals of the Supplier's latest finished proposal batch,
    or of `batch` (D30). A proposal batch logged one `mapping_proposal` event
    per header it read, in the headers' order."""
    events = store.stage_events()
    proposal_batches = list(dict.fromkeys(
        e.batch_id for e in events if e.stage == "mapping_proposal" and e.payload["supplier"] == supplier))
    if batch is None:
        finished = [b for b in proposal_batches if store.batch_status(b) == "finished"]
        if not finished:
            raise ConfirmationRefused(f"no finished proposal batch for {supplier}")
        batch = finished[-1]
    else:
        status = store.batch_status(batch)
        if status is None:
            raise ConfirmationRefused(f"no batch {batch!r}")
        if status != "finished":
            raise ConfirmationRefused(f"batch {batch} is {status}, not finished")
        if batch not in proposal_batches:
            raise ConfirmationRefused(f"batch {batch} holds no Mapping Proposals for {supplier}")

    reads = [e.payload for e in events if e.batch_id == batch and e.stage == "read"]
    logged = [e.payload for e in events if e.batch_id == batch and e.stage == "mapping_proposal"
              and e.payload["supplier"] == supplier]
    headers = tuple(reads[-1]["headers"]) if reads else ()
    if [p["column"] for p in logged] != list(headers):
        raise ConfirmationRefused(f"batch {batch}: the Mapping Proposals do not match the headers read")
    versions = {p["prompt_version"] for p in logged}
    if len(versions) != 1:
        raise ConfirmationRefused(f"batch {batch}: Mapping Proposals from prompt versions {sorted(versions)}")
    proposals = [MappingProposal(p["column"], p["field"], p["self_report"], p["confidence"]) for p in logged]
    return LoggedProposals(batch, versions.pop(), headers, proposals)


def confirm(store: Store, supplier: str, by: str, logged: LoggedProposals, answers: dict[str, str],
            fills: dict[str, Entry]) -> SupplierMapping:
    """The Mapping Confirmation (rule 7): log what the human made of each
    proposal and of each field no column fills, then store the mapping as
    confirmed by `by`, now. Everything is checked before anything is written."""
    if not isinstance(by, str) or not by.strip():
        raise ConfirmationRefused("a Mapping Confirmation needs a named human")
    versions = store.mappings(supplier)
    if versions and versions[-1].state is MappingState.CONFIRMED:
        raise ConfirmationRefused(f"{supplier} already has confirmed mapping version {versions[-1].version}")
    mapping = build_mapping(supplier, logged.headers, answers, fills)
    done = reviews(logged.proposals, answers)

    # log_stage refuses outside an open batch, before the mapping is stored
    for review in done:
        store.log_stage("mapping_review", {
            "supplier": supplier, "proposal_batch": logged.batch_id, "prompt_version": logged.prompt_version,
            "column": review.column, "proposed": review.proposed, "confidence": review.confidence,
            "chosen": review.chosen, "corrected": review.corrected,
        })
    for field in FIELDS:
        if field in fills:
            store.log_stage("mapping_field_set", {"supplier": supplier, "field": field,
                                                  "entry": entry_to_dict(fills[field])})
    confirmed = store.confirm_mapping(supplier, store.save_mapping(mapping), by=by)
    store.log_stage("mapping_confirmation", {
        "supplier": supplier, "version": confirmed.version, "confirmed_by": confirmed.confirmed_by,
        "confirmed_at": confirmed.confirmed_at, "proposal_batch": logged.batch_id,
    })
    return confirmed


@dataclass(frozen=True)
class Review:
    """What the human made of one Mapping Proposal, logged so the eval can count
    corrections per Confidence band (D12, D30)."""

    column: str
    proposed: str
    confidence: float | None
    chosen: str
    corrected: bool


def reviews(proposals: list[MappingProposal], answers: dict[str, str]) -> list[Review]:
    """One Review per proposal, in the proposals' order. A column that lost a
    pick between two columns for one field was answered `none`, so it counts as
    corrected (D30)."""
    unanswered = [p.column for p in proposals if p.column not in answers]
    if unanswered:
        raise ValueError(f"no answer for {unanswered}")
    return [Review(p.column, p.target, p.confidence, answers[p.column], answers[p.column] != p.target)
            for p in proposals]


def build_mapping(supplier: str, headers: list[str], answers: dict[str, str],
                  fills: dict[str, Entry]) -> SupplierMapping:
    """The Supplier Mapping the human's answers give, still to be confirmed.
    `answers` holds the target the human settled on for every source column;
    `fills` holds an entry for every field no column fills (D30)."""
    headers = tuple(headers)
    unknown = [c for c in answers if c not in headers]
    if unknown:
        raise ValueError(f"answers for columns not in the source: {unknown}")
    unanswered = [h for h in headers if h not in answers]
    if unanswered:
        raise ValueError(f"no answer for {unanswered}")
    for header in headers:
        if answers[header] != NONE and answers[header] not in TARGETS:
            raise ValueError(f"{header}: {answers[header]!r} is not a target")

    columns = {}  # target -> the one column answered for it
    for target in TARGETS:
        named = [h for h in headers if answers[h] == target]
        if len(named) > 1:
            raise ValueError(f"{target}: {len(named)} columns {named}; pick one, answer the others {NONE!r}")
        if named:
            columns[target] = named[0]
    if PER in columns and PRICE not in columns:
        raise ValueError(f"{columns[PER]}: a quantity column, but no column for {PRICE}")

    unknown = [f for f in fills if f not in FIELDS]
    if unknown:
        raise ValueError(f"fills name something that is not a field: {unknown}")
    fields = {}
    for field in FIELDS:
        if field in columns:
            if field in fills:
                raise ValueError(f"{field}: column {columns[field]!r} fills it, and an entry is given too")
            fields[field] = Column(columns[field], per=columns.get(PER) if field == PRICE else None)
        elif field not in fills:
            raise ValueError(f"{field}: no column and no entry")
        elif not isinstance(fills[field], (Constant, SameAs, Missing)):
            raise ValueError(f"{field}: a field no column fills takes a constant, same_as or missing, "
                             f"not {fills[field]!r}")
        else:
            fields[field] = fills[field]
    return SupplierMapping(supplier, fields, headers)
