"""Eval metrics (D12, D16). Identifier exact match: the share of ground-truth
rows whose identifiers come out exactly as typed (D16 item 5)."""

from collections import Counter
from dataclasses import dataclass

KEY = "supplier_article_number"
IDENTIFIERS = (KEY, "manufacturer_part_number", "gtin")


@dataclass(frozen=True)
class Match:
    matched: int
    total: int
    misses: list[tuple[str, str]]  # (ground-truth key, field or row.missing / row.duplicate)

    @property
    def rate(self) -> float:
        return self.matched / self.total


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
