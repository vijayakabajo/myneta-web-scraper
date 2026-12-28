from decimal import Decimal
from pathlib import Path

import pytest
from myneta import parsers as p

FIX = Path(__file__).parent.parent / "fixtures"
B = p.BASE


def rd(name):
    return (FIX / f"{name}.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def cand24():
    return p.parse_candidate(rd("cand24"), B + "LokSabha2024/candidate.php?candidate_id=5395")


def test_candidate_basics(cand24):
    c = cand24
    assert (c["name"], c["party"], c["age"], c["is_winner"]) == ("GODAM NAGESH", "BJP", 59, True)
    assert (c["constituency_id"], c["constituency"], c["state"]) == (423, "ADILABAD (ST)", "TELANGANA")
    assert c["total_assets"] == Decimal(30916833) and c["liabilities"] == Decimal(2901575)
    assert c["criminal_cases"] == 1 and c["person_group_id"] == "bjeZTMkePt63CZcMTKr"


def test_row_values_add_up_to_the_sites_totals(cand24):
    for section in ("immovable_assets", "liabilities"):
        rows = {}
        for d in cand24["declarations"]:
            if d["section"] == section:
                rows.setdefault(d["row_no"], {})[d["owner"]] = d["amount"] or 0
        assert rows
        for owners in rows.values():
            assert sum(v for k, v in owners.items() if k != "total") == owners["total"]


def test_two_items_in_one_cell_are_summed(cand24):
    cell = [d for d in cand24["declarations"] if d["section"] == "immovable_assets"
            and d["description"] == "Residential Buildings" and d["owner"] == "self"][0]
    assert cell["amount"] == Decimal(10400000) and "Jatharla" in cell["detail"]


def test_hidden_data_is_flagged_not_guessed(cand24):
    assert cand24["movable_assets_status"] == "hidden"
    assert not [d for d in cand24["declarations"] if d["section"] == "movable_assets"]


def test_cases_and_tax(cand24):
    case, = cand24["criminal_case_rows"]
    assert case["status"] == "pending" and case["fir_no"].startswith("158/2024") and case["appeal_filed"] == "No"
    own = [r["income"] for r in cand24["income_tax_returns"] if r["relation"] == "self"]
    assert own == [1077415, 1216000, 1067840, 888125, 1130000]
    assert [o["assets"] for o in cand24["other_elections"]] == [18477888, 10378857, 5301250]


def test_2004_layout_with_unknowns():
    c = p.parse_candidate(rd("cand04"), B + "loksabha2004/candidate.php?candidate_id=100")
    assert (c["name"], c["party"], c["age"], c["is_winner"]) == ("MUDRAGADA PADMANABHAM", "TDP", None, False)
    assert (c["total_assets"], c["total_assets_status"]) == (None, "nil")
    assert c["readability"]["Criminal Cases"] == "Page Missing"
    assert c["criminal_case_rows"] == [] and c["relative_name"] is None


def test_constituency_counts_hidden_rows():
    c = p.parse_constituency(rd("const24"), B + "LokSabha2024/index.php?action=show_candidates&constituency_id=579")
    assert c["constituency_id"] == 579 and c["hidden_rows"] == 1
    assert c["listed_rows"] == len(c["candidate_urls"]) == 11
    assert all("print" not in u for u in c["candidate_urls"])


def test_election_index():
    e = p.parse_election(rd("ls24"), B + "LokSabha2024/")
    assert (e["name"], e["year"]) == ("Lok Sabha 2024", 2024)
    assert (e["candidates_reported"], e["winners_reported"], e["constituencies_reported"]) == (8338, 543, 543)
    andaman = [c for c in e["constituencies"] if c["constituency_id"] == 579][0]
    assert andaman["state"] == "ANDAMAN AND NICOBAR ISLANDS" and str(andaman["polling_date"]) == "2024-04-19"
    assert len(e["constituencies"]) == 546


def test_home_and_state_links():
    home, bihar = p.parse_links_page(rd("home"), B), p.parse_links_page(rd("state_bihar"), B + "state_assembly.php?state=Bihar")
    assert B + "state_assembly.php?state=Andhra%20Pradesh" in home["state"] and len(home["state"]) >= 30
    assert B + "bih2005/" in bihar["election"] and B + "LokSabha2024/" in home["election"] and len(home["bonds"]) == 2
    assert not [u for u in home["election"] + bihar["election"] if u.endswith(("/party/", "/lib/", "_test/"))]


def test_bonds_and_generic_tables():
    rows = p.parse_bonds(rd("bonds"), "https://myneta.info/electoral_bonds/parties_highest_to_lowest.php")
    assert len([u for u in rows["links"] if "party.php" in u]) == 23
    rows = rows["rows"]
    assert rows[0]["name"] == "BHARATIYA JANATA PARTY" and rows[0]["amount"] == Decimal("55942011000.00")
    exp = p.parse_tables(rd("expense19"), B + "LokSabha2019/index.php?action=showWinnersExpense&sortExp=default")
    assert any("BAPU RAO SOYAM" in " ".join(r["cells"]) for r in exp["rows"]) and len(exp["links"]) > 400
    party = p.parse_tables(rd("party"), B + "party")
    assert any("action=itr" in u for u in party["links"]) and any("action=donation" in u for u in party["links"])


@pytest.mark.parametrize("text,want", [("Rs 3,09,16,833 ~3 Crore+", (Decimal(30916833), "value")), ("Nil", (None, "nil")),
                                       ("", (None, "blank")), ("Rs 0 ~", (Decimal(0), "value")),
                                       ("PAN given-N", (None, "unparsed"))])
def test_money(text, want):
    assert p.money_text(text) == want


def test_urls_stay_on_site_and_respect_robots():
    page = B + "LokSabha2024/candidate.php?candidate_id=1"
    assert p.normalise_url("candidate.php?candidate_id=1&print=true", page) is None
    assert p.normalise_url("https://twitter.com/x", page) is None
    assert p.normalise_url("https://myneta.info//Delhi2022/#top", page) == B + "Delhi2022/"


def test_rajya_sabha_lists_members_and_two_more_lists():
    e = p.parse_election(rd("rajsab09aff"), B + "rajsab09aff/")
    assert len(e["candidate_urls"]) > 100 and B + "rajsab09aff/candidate.php?candidate_id=929" in e["candidate_urls"]
    assert [u.split("action=")[1] for u in e["list_urls"]] == ["ex_members", "lost_election"]


def test_party_links_are_followed_once():
    links = p.parse_tables(rd("party_don"), B + "party/index.php?action=donation&year=2023&id=1449")["links"]
    assert B + "party/index.php?action=donation&year=2023&id=1449&page=2" in links
    assert not [u for u in links if "alphabet" in u or "printer" in u or "show=" in u or "all_donors" in u]


def test_assets_match_needs_the_movable_table(cand24):
    assert cand24["assets_match"] is None


def test_donor_pages_and_party_detail():
    d = p.parse_bonds(rd("bonds_donors2"), B + "electoral_bonds/donors_highest_to_lowest.php?page=2")
    assert (d["side"], d["rows"][0]["rank"], d["rows"][-1]["rank"]) == ("donor", 31, 60)
    assert B + "electoral_bonds/donors_highest_to_lowest.php?page=41" in d["links"]
    one = p.parse_bonds(rd("bonds_party_detail"), B + "electoral_bonds/party.php?party=BHARATIYA+JANATA+PARTY")
    assert one["party"] == "BHARATIYA JANATA PARTY" and sum(r["amount"] for r in one["rows"]) == one["total"]


@pytest.mark.parametrize("html,want", [
    ("3,000*(Bad Scan)&nbsp;<span style='color:brown'>3 Thou+</span>", (Decimal(3000), "bad_scan")),
    ("0*(Value Not Given)&nbsp;<span style='color:brown'></span>", (None, "not_given")),
    ("500 <span style='color:brown'></span><br>700 <span style='color:brown'></span>", (Decimal(1200), "value"))])
def test_marked_amounts(html, want):
    from myneta.parsers.html import clean, declared_amount, tree
    assert declared_amount(tree(clean(f"<table><tr><td>{html}</td></tr></table>")[0]).css_first("td")) == want
