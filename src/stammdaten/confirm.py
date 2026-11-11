"""Mapping Confirmation (#16, D30): a human reviews a Supplier's logged Mapping
Proposals, corrects them where needed, and confirms one Supplier Mapping (rule 7).
On the deterministic side: it reads what the proposal run logged and never calls
the model (rule 2)."""

from dataclasses import dataclass

from stammdaten.confidence import PER, TARGETS
from stammdaten.mapping import (NONE, Column, Constant, Entry, MappingProposal, MappingState, Missing, SameAs,
                                SupplierMapping, entry_to_dict)
from stammdaten.record import FIELDS, FieldKind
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

    def __post_init__(self):
        # Headers a Supplier Mapping refuses whatever the answers: refused here,
        # before the first prompt, not on every pass of the review (PR #49 review).
        for header in self.headers:
            if not isinstance(header, str) or not header.strip():
                raise ConfirmationRefused(f"batch {self.batch_id}: header {header!r} is not named, "
                                          "so no Supplier Mapping can hold it")
        repeated = [h for h in dict.fromkeys(self.headers) if self.headers.count(h) > 1]
        if repeated:
            raise ConfirmationRefused(f"batch {self.batch_id}: header {repeated[0]!r} is repeated, "
                                      "so no Supplier Mapping can hold it")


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
    require_named(by)
    refuse_if_confirmed(store, supplier)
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
    # The mapping, its confirmation and their event are stored together, or not at all;
    # the events above stay in a failed batch (D30 amendment of 11.11.2026).
    with store.atomic():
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


def require_named(by) -> None:
    if not isinstance(by, str) or not by.strip():
        raise ConfirmationRefused("a Mapping Confirmation needs a named human")


def refuse_if_confirmed(store: Store, supplier: str) -> None:
    """Rule 7: one Mapping Confirmation per Supplier. A changed format is schema
    drift detection's to find (D30), not a second confirmation's."""
    versions = store.mappings(supplier)
    if versions and versions[-1].state is MappingState.CONFIRMED:
        raise ConfirmationRefused(f"{supplier} already has confirmed mapping version {versions[-1].version}")


# --- the prompts (D30): line by line, with `ask` and `say` injected


def interact(logged: LoggedProposals, by: str, ask, say) -> tuple[dict[str, str], dict[str, Entry]] | None:
    """Ask the human about every proposal, the fields no column fills, and the
    confirmation. Returns the answers and fills to confirm, or None if the
    human doesn't confirm. Writes nothing."""
    require_named(by)  # refused before the first prompt, not after the last (PR #49 review)
    ranked = sorted(logged.proposals, key=lambda p: (p.confidence is None, -(p.confidence or 0)))
    say(f"Mapping Proposals from batch {logged.batch_id} ({logged.prompt_version}), highest Confidence first")
    say("Confidence\tColumn\tField\tSelf-report")
    for p in ranked:
        say(f"{'-' if p.confidence is None else f'{p.confidence:.1%}'}\t{p.column}\t{p.target}\t{p.self_report}")

    while True:
        say(f"For each column: Enter accepts the proposal; otherwise type a target ({', '.join(TARGETS)}) "
            f"or {NONE}.")
        answers = {p.column: _ask_target(p, ask, say) for p in ranked}
        _pick_one_column(logged.headers, answers, ask, say)
        unfilled = [f for f in FIELDS if f not in answers.values()]
        try:  # every field no column fills as missing, for now: what's left are the column answers' own faults
            build_mapping("check", logged.headers, answers, {f: Missing() for f in unfilled})
        except ValueError as e:
            say(f"These answers make no Supplier Mapping: {e}. Starting the review over.")
            continue
        break

    fills = {}
    for field in unfilled:
        fills[field] = _ask_fill(field, logged.headers, answers, fills, unfilled, ask, say)

    mapping = build_mapping("check", logged.headers, answers, fills)
    say("The Supplier Mapping to confirm:")
    for field in FIELDS:
        say(f"  {field}: {_describe(mapping.fields[field])}")
    if ask(f"Confirm as {by}? [y/N]: ").strip().lower() != "y":
        return None
    return answers, fills


def _ask_target(p: MappingProposal, ask, say) -> str:
    while True:
        answer = ask(f"{p.column} -> {p.target}: ").strip()
        if not answer:
            return p.target
        if answer == NONE or answer in TARGETS:
            return answer
        say(f"{answer!r} is not a target.")


def _pick_one_column(headers, answers: dict[str, str], ask, say) -> None:
    for target in TARGETS:
        named = [h for h in headers if answers[h] == target]
        if len(named) < 2:
            continue
        say(f"{target} has {len(named)} columns; pick one, the others become {NONE}:")
        for i, header in enumerate(named, 1):
            say(f"  {i}) {header}")
        while True:
            answer = ask(f"Column for {target}: ").strip()
            if answer.isdigit() and 1 <= int(answer) <= len(named):
                break
            say(f"Type a number from 1 to {len(named)}.")
        for i, header in enumerate(named, 1):
            if i != int(answer):
                answers[header] = NONE


def _ask_fill(field, headers, answers, fills, unfilled, ask, say) -> Entry:
    while True:
        answer = ask(f"{field}: ").strip()
        word, _, rest = answer.partition(" ")
        rest = rest.strip()
        if answer == "missing":
            entry = Missing()
        elif word == "same_as" and rest:
            entry = SameAs(rest)
        elif word == "constant" and rest:
            entry = Constant(rest, _ask_kind(field, ask, say))
        else:
            say(f"{field} has no column: answer constant <value>, same_as <field> or missing.")
            continue
        trial = {f: Missing() for f in unfilled} | fills | {field: entry}
        try:
            build_mapping("check", headers, answers, trial)
        except ValueError as e:
            say(f"Refused: {e}")
            continue
        return entry


def _ask_kind(field, ask, say) -> FieldKind:
    kinds = {k.value: k for k in (FieldKind.RULE, FieldKind.LOOKUP)}
    while True:
        answer = ask(f"{field} kind: ").strip()
        if answer in kinds:
            return kinds[answer]
        say("A constant is derived by a rule (e.g. from a header) or coded from a lookup: answer rule or lookup.")


def _describe(entry: Entry) -> str:
    if isinstance(entry, Column):
        return f"column {entry.header!r}" + (f" per {entry.per!r}" if entry.per else "")
    if isinstance(entry, Constant):
        return f"constant {entry.value!r} ({entry.kind.value})"
    if isinstance(entry, SameAs):
        return f"same as {entry.field}"
    return "missing"
