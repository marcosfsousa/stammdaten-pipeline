"""Mapping Confirmation (#16, D30): the human's answers to the Mapping Proposals
become one Supplier Mapping. Plain code on the deterministic side; nothing here
calls a model."""

import pytest

from stammdaten.confidence import PER
from stammdaten.confirm import build_mapping, reviews
from stammdaten.eval.generator_b import HEADERS
from stammdaten.mapping import NONE, Column, Constant, MappingProposal, Missing, SameAs, SupplierMapping
from stammdaten.record import FieldKind

SUPPLIER = "B"
# The first real proposal for B (28.10.2026): both EANs proposed, `EAN Karton` as none.
PROPOSED = {
    "Art.-Nr.": "supplier_article_number", "Hersteller": "manufacturer",
    "Herst.-Nr.": "manufacturer_part_number", "EAN": "gtin", "EAN Karton": NONE,
    "Kurztext": "name", "Preis": "net_purchase_price", "Preismenge": PER,
    "Währung": "currency", "ME": "unit", "Gewicht kg": "weight", "Warengruppe": NONE,
}
KG = {"weight_unit": Constant("kg", FieldKind.RULE)}


def proposals(targets=PROPOSED):
    return [MappingProposal(c, t, "high", None if t == NONE else 0.9) for c, t in targets.items()]


def test_b_accepted_as_proposed_gives_b_mapping():
    mapping = build_mapping(SUPPLIER, HEADERS, PROPOSED, KG)
    assert mapping == SupplierMapping(SUPPLIER, {
        "supplier_article_number": Column("Art.-Nr."),
        "manufacturer_part_number": Column("Herst.-Nr."),
        "gtin": Column("EAN"),
        "manufacturer": Column("Hersteller"),
        "name": Column("Kurztext"),
        "net_purchase_price": Column("Preis", per="Preismenge"),
        "currency": Column("Währung"),
        "unit": Column("ME"),
        "weight": Column("Gewicht kg"),
        "weight_unit": Constant("kg", FieldKind.RULE),
    }, tuple(HEADERS))


def test_mapping_is_proposed_not_confirmed():
    # Confirming is the store's job, with a named human (rule 7).
    mapping = build_mapping(SUPPLIER, HEADERS, PROPOSED, KG)
    assert (mapping.version, mapping.confirmed_by, mapping.confirmed_at) == (None, None, None)
    assert mapping.state.value == "proposed"


def test_price_without_quantity_column_has_no_per():
    mapping = build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Preismenge": NONE}, KG)
    assert mapping.fields["net_purchase_price"] == Column("Preis")


def test_quantity_column_without_price_is_refused():
    fills = KG | {"net_purchase_price": Missing()}
    with pytest.raises(ValueError, match="Preismenge.*no column for net_purchase_price"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Preis": NONE}, fills)


def test_two_quantity_columns_are_refused():
    with pytest.raises(ValueError, match=r"net_purchase_price\.per.*'Preismenge'.*'Warengruppe'"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Warengruppe": PER}, KG)


def test_two_columns_for_one_field_are_refused():
    # The human picks one before the mapping is built (D30).
    with pytest.raises(ValueError, match=r"gtin.*'EAN'.*'EAN Karton'"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"EAN Karton": "gtin"}, KG)


def test_every_header_needs_an_answer():
    answers = dict(PROPOSED)
    del answers["Warengruppe"]
    with pytest.raises(ValueError, match="no answer for.*Warengruppe"):
        build_mapping(SUPPLIER, HEADERS, answers, KG)


def test_an_answer_for_a_column_not_in_the_source_is_refused():
    with pytest.raises(ValueError, match="not in the source.*Gewicht g"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Gewicht g": NONE}, KG)


@pytest.mark.parametrize("target", ["Gewicht", "weight_kg", "", None, "net_purchase_price.PER"])
def test_unknown_target_is_refused(target):
    with pytest.raises(ValueError, match="Kurztext.*not a target"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED | {"Kurztext": target}, KG)


def test_field_no_column_fills_needs_a_fill():
    with pytest.raises(ValueError, match="weight_unit.*no column and no entry"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, {})


def test_fill_for_a_field_a_column_fills_is_refused():
    with pytest.raises(ValueError, match="name.*column 'Kurztext'.*and an entry"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, KG | {"name": Missing()})


def test_fill_for_an_unknown_field_is_refused():
    with pytest.raises(ValueError, match="not a field.*colour"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, KG | {"colour": Missing()})


def test_fill_is_never_a_column():
    # A column is the answer to a proposal, so a fill can't name one past the review.
    with pytest.raises(ValueError, match="weight_unit.*constant, same_as or missing"):
        build_mapping(SUPPLIER, HEADERS, PROPOSED, {"weight_unit": Column("Warengruppe")})


def test_fills_as_same_as_and_missing():
    answers = PROPOSED | {"Herst.-Nr.": NONE, "Gewicht kg": NONE}
    fills = {"manufacturer_part_number": SameAs("supplier_article_number"),
             "weight": Missing(), "weight_unit": Missing()}
    mapping = build_mapping(SUPPLIER, HEADERS, answers, fills)
    assert mapping.fields["manufacturer_part_number"] == SameAs("supplier_article_number")
    assert (mapping.fields["weight"], mapping.fields["weight_unit"]) == (Missing(), Missing())


def test_mapping_rules_still_apply():
    # SupplierMapping refuses a constant identifier (rule 1); building doesn't get round it.
    answers = PROPOSED | {"EAN": NONE}
    with pytest.raises(ValueError, match="rule 1"):
        build_mapping(SUPPLIER, HEADERS, answers, KG | {"gtin": Constant("4012345678901", FieldKind.RULE)})


def test_answers_are_not_changed():
    answers, fills = dict(PROPOSED), dict(KG)
    build_mapping(SUPPLIER, HEADERS, answers, fills)
    assert (answers, fills) == (PROPOSED, KG)


# --- corrections per proposal (D30)


def test_accepted_proposals_are_not_corrected():
    assert [r.corrected for r in reviews(proposals(), PROPOSED)] == [False] * len(HEADERS)


def test_review_carries_proposal_and_answer():
    [ean, karton] = [r for r in reviews(proposals(), PROPOSED | {"EAN Karton": "gtin", "EAN": NONE})
                     if r.column in ("EAN", "EAN Karton")]
    assert (ean.column, ean.proposed, ean.confidence, ean.chosen, ean.corrected) == \
        ("EAN", "gtin", 0.9, NONE, True)
    # a `none` proposal keeps its missing Confidence; #18 counts it outside the bands
    assert (karton.proposed, karton.confidence, karton.chosen, karton.corrected) == \
        (NONE, None, "gtin", True)


def test_column_losing_a_pick_counts_as_corrected():
    both = proposals(PROPOSED | {"EAN Karton": "gtin"})
    [karton] = [r for r in reviews(both, PROPOSED) if r.column == "EAN Karton"]
    assert (karton.proposed, karton.chosen, karton.corrected) == ("gtin", NONE, True)


def test_reviews_follow_the_proposals_order():
    assert [r.column for r in reviews(list(reversed(proposals())), PROPOSED)] == list(reversed(HEADERS))


def test_review_needs_an_answer_for_every_proposal():
    answers = dict(PROPOSED)
    del answers["ME"]
    with pytest.raises(ValueError, match="no answer for.*ME"):
        reviews(proposals(), answers)
