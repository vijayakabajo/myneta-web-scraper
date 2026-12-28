"""Uses the installed Microsoft Edge on saved pages. No network."""
import time

import pytest
from conftest import FIXTURES
from myneta import parsers as p
from myneta.crawler.renderer import Renderer, RenderError

CAND = p.BASE + "LokSabha2024/candidate.php?candidate_id=5395"


@pytest.fixture(scope="module")
def renderer():
    r = Renderer()
    yield r
    r.close()


def rd(name):
    return (FIXTURES / f"{name}.html").read_text(encoding="utf-8")


def test_movable_assets_appear_and_everything_adds_up(renderer):
    before, after = p.parse_candidate(rd("cand24"), CAND), p.parse_candidate(renderer.render(CAND, rd("cand24")), CAND)
    totals = {d["description"]: d["amount"] for d in after["declarations"]
              if d["section"] == "movable_assets" and d["owner"] == "total"}
    assert totals["Cash"] == 410000 and after["movable_assets_status"] == "value" and after["assets_match"] is True
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {"declarations", "movable_assets_status", "assets_match", "hidden_blocks"}


def test_hidden_candidate_row_appears(renderer):
    url = p.BASE + "LokSabha2024/index.php?action=show_candidates&constituency_id=579"
    c = p.parse_constituency(renderer.render(url, rd("const24")), url)
    assert (c["listed_rows"], c["hidden_rows"]) == (12, 0)


def test_page_that_reveals_nothing_is_an_error(renderer):
    with pytest.raises(RenderError):
        renderer.render(CAND, "<p>x</p><script>var _0x1=1;</script>")


def test_nothing_is_downloaded(renderer):
    html = "<img src=https://www.myneta.info/a.png onerror=\"document.title='blocked'\"><script>var _0x1=1;document.write('ok')</script>"
    assert "ok" in renderer.render(CAND, html)
    renderer._thread.submit(
        lambda: renderer._page.wait_for_function("document.title === 'blocked'", timeout=3000)).result()


def test_browser_is_replaced_and_closes_quickly(monkeypatch):
    monkeypatch.setattr("myneta.crawler.renderer.RECYCLE_AFTER", 1)
    r = Renderer()
    html, pids = "<script>var _0x1=1;document.write('ok')</script>", []
    for _ in range(2):
        assert "ok" in r.render(CAND, html)
        pids.append(r._pid)
    started = time.monotonic()
    r.close()
    assert pids[0] != pids[1] and time.monotonic() - started < 10


@pytest.mark.parametrize("name,url", [("cand_bih2005", "bih2005/candidate.php?candidate_id=1083"),
                                      ("cand_bmc2012", "bmc2012/candidate.php?candidate_id=1420")])
def test_older_and_city_pages_have_no_unread_amounts(renderer, name, url):
    c = p.parse_candidate(renderer.render(p.BASE + url, rd(name)), p.BASE + url)
    unread = {d["description"] for d in c["declarations"] if d["amount_status"] == "unparsed"}
    assert unread <= {"(b) Permanent Account Number (PAN)"} and c["assets_match"] is True
