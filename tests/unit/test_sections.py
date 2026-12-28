import pytest
from myneta.storage import sections as s


@pytest.mark.parametrize("slug,group,year,title", [
    ("loksabha2024", s.LOK_SABHA, 2024, "Lok Sabha 2024"), ("ls2009", s.LOK_SABHA, 2009, "Lok Sabha 2009"),
    ("unioncouncil2016", s.MINISTERS, 2016, "Union Council of Ministers 2016"),
    ("rajsab09aff", s.MINISTERS, 2009, "Rajya Sabha affidavits"), ("bmc2012", s.LOCAL, 2012, "Mumbai Municipal Corporation 2012"),
    ("newplace2027", s.LOCAL, 2027, "newplace2027")])
def test_names_and_groups(slug, group, year, title):
    assert (s.group_of(slug), s.year_of(slug), s.default_title(slug)) == (group, year, title)
