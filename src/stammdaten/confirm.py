"""Mapping Confirmation (#16, D30): a human reviews a Supplier's logged Mapping
Proposals, corrects them where needed, and confirms one Supplier Mapping (rule 7).
On the deterministic side: it reads what the proposal run logged and never calls
the model (rule 2)."""

from dataclasses import dataclass

from stammdaten.confidence import PER, TARGETS
from stammdaten.mapping import NONE, Column, Constant, Entry, MappingProposal, Missing, SameAs, SupplierMapping
from stammdaten.record import FIELDS

PRICE = "net_purchase_price"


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
