"""Value Review decisions (D10, D11, D31): a human accepts, edits or rejects a
GTIN a rule repaired. A decision is stored once per Supplier, supplier article
number, column and raw value, never edited, and reused by every later run."""

from dataclasses import dataclass
from enum import Enum

from stammdaten.validate import check_gtin, repair_gtin

SCHEMA = """
CREATE TABLE IF NOT EXISTS value_reviews (
    supplier TEXT NOT NULL,
    supplier_article_number TEXT NOT NULL,
    column_header TEXT NOT NULL,
    raw TEXT NOT NULL,
    proposed TEXT NOT NULL,
    decision TEXT NOT NULL,
    value TEXT,
    decided_by TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    pending_batch TEXT NOT NULL,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    PRIMARY KEY (supplier, supplier_article_number, column_header, raw)
)
"""


class Decision(Enum):
    ACCEPTED = "accepted"
    EDITED = "edited"
    REJECTED = "rejected"


def _named(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class ValueReview:
    """`raw` is the cell as read; `proposed` is its repair; `value` is what the
    record gets, None for a rejection. `pending_batch` is the run that held the
    row. `decided_at` and `batch_id` are set by the store."""

    supplier: str
    supplier_article_number: str
    column: str
    raw: int
    proposed: str
    decision: Decision
    value: str | None
    decided_by: str
    pending_batch: str
    decided_at: str | None = None
    batch_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.decision, Decision):
            raise TypeError("decision must be a Decision")
        for name in ("supplier", "supplier_article_number", "column", "decided_by", "pending_batch"):
            if not _named(getattr(self, name)):
                raise ValueError(f"a Value Review decision needs a {name}")
        if self.proposed is None or repair_gtin(self.raw, "n") != self.proposed:
            raise ValueError(f"{self.proposed!r} is not the repair of {self.raw!r}")
        if self.decision is Decision.ACCEPTED and self.value != self.proposed:
            raise ValueError("an accepted repair keeps the proposed value")
        if self.decision is Decision.REJECTED and self.value is not None:
            raise ValueError("a rejected repair keeps no value")
        if self.decision is Decision.EDITED and (self.value == self.proposed
                                                  or not is_padding(self.value, self.raw)):
            raise ValueError(f"{self.value!r} is not another valid padding of {self.raw!r}")


def is_padding(value, raw: int) -> bool:
    """D31's edit: a valid GTIN made of the source number's digits with zeros in front (rule 1)."""
    return (isinstance(value, str) and check_gtin(value, "s") is None
            and value.lstrip("0") == str(raw))
