"""Figures are from real Lok Sabha 2024 pages, where the declared and calculated totals differ."""
import pytest
from myneta.parsers.candidates import assets_match


def page(headline, movable, immovable, lost_row=0):
    """Each table is (declared, calculated). The rows add up to the calculated total, less any lost row."""
    rows = []
    for section, label, (declared, calculated) in (
            ("movable_assets", "Gross Total Value (as per Affidavit)", movable),
            ("immovable_assets", "Total Current Market Value of (i) to (v) (as per Affidavit)", immovable)):
        for text, amount in (("Item", calculated - lost_row), (label, declared), ("Totals Calculated", calculated)):
            rows.append({"section": section, "owner": "total", "description": text, "amount": amount,
                         "amount_status": "value" if amount else "nil"})
    return {"total_assets": headline, "total_assets_status": "value", "declarations": rows}


@pytest.mark.parametrize("headline, movable, immovable", [
    (720227, (720227, 750227), (0, 0)),                     # candidate added up wrongly
    (12617000, (5217000, 5217000), (None, 7400000)),        # nothing declared: the site uses its own sum
    (6250000, (0, 750000), (5500000, 7500000)),             # one of each
])
def test_headline_follows_declared_then_calculated(headline, movable, immovable):
    assert assets_match(page(headline, movable, immovable)) is True


def test_flags_a_missing_row_and_a_wrong_headline():
    assert assets_match(page(750000, (750000, 750000), (0, 0), lost_row=1000)) is False
    assert assets_match(page(999, (750000, 750000), (0, 0))) is False
