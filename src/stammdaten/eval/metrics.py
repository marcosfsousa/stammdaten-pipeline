"""Eval metrics (D12, D16, D25). Identifier exact match: the share of ground-truth
rows whose identifiers come out exactly as typed (D16 item 5). Mapping accuracy
per column, field accuracy per Field Kind, the share of rows sent to Value
Review, and the share of Mapping Proposals corrected per Confidence band. For
#18 (D32): the Rejections against the expected ones, and what the ground truth
says about each Value Review item."""

from collections import Counter
from dataclasses import dataclass

from stammdaten.mapping import Column, SupplierMapping
from stammdaten.record import FIELDS, ArticleRecord, FieldKind
from stammdaten.value_review import Decision, is_padding

KEY = "supplier_article_number"
IDENTIFIERS = (KEY, "manufacturer_part_number", "gtin")


@dataclass(frozen=True)
class Match:
    matched: int
    total: int
    misses: list[tuple[str, str]]  # (ground-truth key or header, field, row.* or column)

    @property
    def rate(self) -> float | None:
        return self.matched / self.total if self.total else None  # nothing counted: no rate


def identifier_exact_match(truth: list[dict], output: list[dict]) -> Match:
    """Compare each ground-truth row with the output row of the same supplier
    article number, as strings, with no trimming or normalising. A row missing
    from the output, or in it twice, is a miss; output rows not in the ground
    truth don't count."""
    if not truth:
        raise ValueError("an empty ground truth can't measure anything")
    count = Counter(row[KEY] for row in output)
    by_key = {row[KEY]: row for row in output}
    matched, misses = 0, []
    for expected in truth:
        key = expected[KEY]
        if count[key] == 0:
            misses.append((key, "row.missing"))
            continue
        if count[key] > 1:
            misses.append((key, "row.duplicate"))
            continue
        wrong = [field for field in IDENTIFIERS if by_key[key].get(field) != expected[field]]
        misses += [(key, field) for field in wrong]
        matched += not wrong
    return Match(matched, len(truth), misses)


def assignments(mapping: SupplierMapping) -> dict[str, frozenset[str]]:
    """Every source header and the fields read from it; a price's quantity column
    as `<field>.per`. A header no field reads maps to the empty set (D25)."""
    out: dict[str, set[str]] = {header: set() for header in mapping.headers}
    for field, entry in mapping.fields.items():
        if isinstance(entry, Column):
            out[entry.header].add(field)
            if entry.per is not None:
                out[entry.per].add(f"{field}.per")
    return {header: frozenset(fields) for header, fields in out.items()}


def mapping_accuracy(truth: dict[str, frozenset[str]], proposed: dict[str, frozenset[str]]) -> Match:
    """Per header of the Supplier's file: does the proposal assign it to the same
    fields as the confirmed mapping, no field included (D25)?"""
    if not truth:
        raise ValueError("an empty mapping truth can't measure anything")
    if set(truth) != set(proposed):
        raise ValueError("the two mappings describe different headers")
    misses = [(header, "column") for header, fields in truth.items() if proposed[header] != fields]
    return Match(len(truth) - len(misses), len(truth), misses)


@dataclass(frozen=True)
class FieldAccuracy:
    by_kind: dict[FieldKind, Match]  # present output values, by the output's kind
    missing: Match  # missing output values, whatever their kind
    no_output: list[str]  # ground-truth keys with no record
    misses: list[tuple[str, str]]  # every (key, field) that differed, in ground-truth order


def field_accuracy_by_kind(truth: list[dict], records: list[ArticleRecord]) -> FieldAccuracy:
    """Each ground-truth value against str() of the record's value, exactly; an
    empty truth matches a missing value and nothing else. Grouped by the kind of
    the output value; a missing value, and a row with no record, on their own
    lines. The key pairs truth with record and is not counted (D25)."""
    if not truth:
        raise ValueError("an empty ground truth can't measure anything")
    unknown = {column for row in truth for column in row} - set(FIELDS)
    if unknown:
        raise ValueError(f"ground-truth columns that are not fields: {sorted(unknown)}")
    by_key: dict[str, ArticleRecord] = {}
    for record in records:
        key = record.supplier_article_number.value
        if key in by_key:
            raise ValueError(f"{key!r} is in the records twice")
        by_key[key] = record

    tallies: dict[FieldKind | None, list] = {}  # None: the missing line
    misses, no_output = [], []
    for expected in truth:
        key = expected[KEY]
        record = by_key.get(key)
        if record is None:
            no_output.append(key)
            continue
        for field, want in expected.items():
            if field == KEY:
                continue
            got = getattr(record, field)
            line = None if got.missing else got.kind
            have = "" if got.missing else str(got.value)
            tally = tallies.setdefault(line, [0, 0, []])
            tally[1] += 1
            if have == want:
                tally[0] += 1
            else:
                tally[2].append((key, field))
                misses.append((key, field))

    def match(line):
        return Match(*tallies.get(line, [0, 0, []]))

    by_kind = {kind: match(kind) for kind in FieldKind if kind in tallies}
    return FieldAccuracy(by_kind, match(None), no_output, misses)


def review_share(rows_read: int, review_items: list[tuple[str, str]]) -> Match:
    """The share of rows read with at least one Value Review item (D25)."""
    if rows_read <= 0:
        raise ValueError("no rows read: no share to give")
    rows = {key for key, _field in review_items}
    if len(rows) > rows_read:
        raise ValueError(f"{len(rows)} rows under review, but only {rows_read} read")
    return Match(len(rows), rows_read, [])


DEFAULT_EDGES = (0.0, 0.5, 0.9, 1.0)


@dataclass(frozen=True)
class Band:
    low: float
    high: float  # exclusive, except for the last band, which holds 1.0
    corrected: int
    total: int

    @property
    def rate(self) -> float | None:
        return self.corrected / self.total if self.total else None


def corrected_by_band(proposals: list[tuple[float, bool]], edges=DEFAULT_EDGES) -> list[Band]:
    """Per Confidence band, how many Mapping Proposals the human corrected (D12, D25).
    `proposals` holds (Confidence, corrected) pairs."""
    edges = tuple(edges)
    if len(edges) < 2 or edges[0] != 0 or edges[-1] != 1 or any(a >= b for a, b in zip(edges, edges[1:])):
        raise ValueError(f"band edges must run from 0 to 1, strictly increasing: {edges}")
    counts = [[0, 0] for _ in edges[1:]]
    for confidence, corrected in proposals:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise TypeError("a Confidence must be a number")
        if not 0 <= confidence <= 1:  # NaN fails this too
            raise ValueError(f"a Confidence must be in [0, 1], got {confidence}")
        band = next(i for i, high in enumerate(edges[1:]) if confidence < high or high == 1)
        counts[band][0] += bool(corrected)
        counts[band][1] += 1
    return [Band(low, high, *c) for low, high, c in zip(edges, edges[1:], counts)]


@dataclass(frozen=True)
class Corrections:
    bands: list[Band]
    none: Match  # matched: `none` proposals the human corrected


def corrections(reviews: list[tuple[float | None, bool]], edges=DEFAULT_EDGES) -> Corrections:
    """(Confidence, corrected) per reviewed Mapping Proposal. A `none` proposal has
    no Confidence (D29), so it is counted on its own, outside the bands (D30)."""
    none = [corrected for confidence, corrected in reviews if confidence is None]
    banded = [(confidence, corrected) for confidence, corrected in reviews if confidence is not None]
    return Corrections(corrected_by_band(banded, edges), Match(sum(map(bool, none)), len(none), []))


Rejection = tuple[int, str, str]  # (row, field, rule)


@dataclass(frozen=True)
class RejectionMatch:
    matched: int
    total: int  # expected Rejections
    missing: list[Rejection]  # expected, not logged
    unexpected: list[Rejection]  # logged, not expected

    @property
    def rate(self) -> float | None:
        return self.matched / self.total if self.total else None


def rejection_match(expected: list[Rejection], logged: list[Rejection]) -> RejectionMatch:
    """The logged Rejections against the expected ones (D27, D32), by row, field
    and rule. A Rejection logged more times than expected is unexpected the
    extra times."""
    for rejection in (*expected, *logged):
        _check_rejection(rejection)
    left = Counter(logged)
    missing = []
    for rejection in expected:
        if left[rejection]:
            left[rejection] -= 1
        else:
            missing.append(rejection)
    unexpected = [r for r, n in left.items() for _ in range(n)]
    return RejectionMatch(len(expected) - len(missing), len(expected), missing, unexpected)


def _check_rejection(rejection) -> None:
    if not isinstance(rejection, tuple) or len(rejection) != 3:
        raise ValueError(f"a Rejection is (row, field, rule), got {rejection!r}")
    row = rejection[0]
    if isinstance(row, bool) or not isinstance(row, int):
        raise TypeError(f"a Rejection's row is a whole number, got {row!r}")  # "28" never meets 28


@dataclass(frozen=True)
class ReviewTruth:
    decisions: dict[str, tuple[Decision, str | None]]  # per supplier article number: decision, value
    corrected: Match  # matched: items whose proposed GTIN needed an edit or a rejection


def value_review_truth(items: list[dict], truth_gtins: dict[str, str]) -> ReviewTruth:
    """The decision the ground truth calls for on each held item (D32): accept the
    proposed GTIN if the truth holds it, edit if the truth holds another padding
    of the same digits, reject otherwise. A truth no padding reaches is rejected,
    since an edit never types a value (rule 1), and the identifier gate then
    misses that row."""
    decisions, misses = {}, []
    for item in items:
        key, raw, proposed = item["supplier_article_number"], item["raw"], item["proposed"]
        if key in decisions:
            raise ValueError(f"{key!r} is under review twice")
        want = truth_gtins.get(key)
        if want == proposed:
            decisions[key] = (Decision.ACCEPTED, proposed)
            continue
        decisions[key] = (Decision.EDITED, want) if is_padding(want, raw) else (Decision.REJECTED, None)
        misses.append((key, decisions[key][0].value))
    return ReviewTruth(decisions, Match(len(misses), len(items), misses))
