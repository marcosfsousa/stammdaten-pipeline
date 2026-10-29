"""The Article Record: one product, format-neutral, every field with rule-8 metadata."""

import math
from dataclasses import dataclass, fields
from decimal import Decimal
from enum import Enum


class FieldKind(Enum):
    VERBATIM = "verbatim"
    RULE = "rule"
    LOOKUP = "lookup"
    MODEL = "model"


@dataclass(frozen=True)
class Source:
    """Where a value was read. A missing value may have no column or row."""

    file: str
    sheet: str | None = None
    column: str | None = None
    row: int | None = None


@dataclass(frozen=True)
class FieldValue:
    value: str | Decimal | None
    source: Source
    kind: FieldKind
    confidence: float
    # The source cell as read, kept only where a rule repaired it (D31).
    raw: str | int | float | None = None

    def __post_init__(self):
        if self.value is not None and not isinstance(self.value, (str, Decimal)):
            raise TypeError(f"value must be str, Decimal or None, not {type(self.value).__name__}")
        if isinstance(self.value, Decimal) and not self.value.is_finite():
            raise ValueError(f"value must be a finite Decimal, got {self.value}")
        if not isinstance(self.source, Source):
            raise TypeError("source must be a Source")
        if not isinstance(self.kind, FieldKind):
            raise TypeError("kind must be a FieldKind")
        if isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float)):
            raise TypeError("confidence must be a number")
        if math.isnan(self.confidence) or not 0 <= self.confidence <= 1:
            raise ValueError(f"confidence must be in [0, 1], got {self.confidence}")
        if self.raw is not None:
            if isinstance(self.raw, bool) or not isinstance(self.raw, (str, int, float)):
                raise TypeError(f"raw must be a cell value, not {type(self.raw).__name__}")
            if self.value is None:
                raise ValueError("a missing value has no raw value")

    @property
    def missing(self) -> bool:
        return self.value is None


IDENTIFIER_FIELDS = ("supplier_article_number", "manufacturer_part_number", "gtin")
DECIMAL_FIELDS = ("net_purchase_price", "weight")


@dataclass(frozen=True)
class ArticleRecord:
    supplier_article_number: FieldValue
    manufacturer_part_number: FieldValue
    gtin: FieldValue
    manufacturer: FieldValue
    name: FieldValue
    net_purchase_price: FieldValue
    currency: FieldValue
    unit: FieldValue
    weight: FieldValue
    weight_unit: FieldValue

    def __post_init__(self):
        for name in FIELDS:
            field_value = getattr(self, name)
            if not isinstance(field_value, FieldValue):
                raise TypeError(f"{name} must be a FieldValue")
            value = field_value.value
            if value is None:
                continue
            expected = Decimal if name in DECIMAL_FIELDS else str
            if not isinstance(value, expected):
                raise TypeError(f"{name} must be {expected.__name__}, not {type(value).__name__}")


FIELDS = tuple(f.name for f in fields(ArticleRecord))
