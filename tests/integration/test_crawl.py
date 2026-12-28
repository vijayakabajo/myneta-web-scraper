import threading
import time

import httpx
import psycopg
import pytest
from conftest import FIXTURES
from myneta.config import Settings
from myneta.crawler import engine as eng
from myneta.crawler.manager import Manager
from myneta.parsers import BASE
from myneta.storage import database, loader, queue, sections

SLUG = "loksabha2024"
LIST = BASE + "LokSabha2024/index.php?action=show_candidates&constituency_id="
PAGES = {n: (FIXTURES / f"{n}.html").read_bytes() for n in ("const24", "cand24")}


class FakeRenderer:
    """Leaves pages as they are; the real browser has its own tests."""
    def render(self, url, html): return html
    def close(self): pass


class Site:
    """A fake MyNeta: one list page and its candidates."""
    def __init__(self, wait=0.0):
        self.asked, self.wait = [], wait

    def __call__(self, request):
        self.asked.append(str(request.url))
        time.sleep(self.wait)
        return httpx.Response(200, content=PAGES["const24" if "show_candidates" in str(request.url) else "cand24"])


def make(dsn, site, section=SLUG, **kw):
    return eng.Engine(dsn, section, delay=0, transport=httpx.MockTransport(site), renderer_factory=FakeRenderer, **kw)


def seed(conn, kind="constituency", urls=(LIST + "579",), section=SLUG):
    sections.register_election(conn, section, None)
    queue.enqueue(conn, kind, urls, section)
    conn.commit()


def test_loading_twice_changes_nothing(conn, one):
    seen = []
    for _ in range(2):
        loader.load_page(conn, BASE + "LokSabha2024/candidate.php?candidate_id=5395", "candidate", SLUG,
                         PAGES["cand24"].decode())
        conn.commit()
        seen.append([one(f"SELECT count(*) FROM {t}") for t in ("candidates", *loader.CHILD_TABLES)])
    assert seen[0] == seen[1] and all(seen[0])
    assert one("SELECT total_assets FROM candidates") == 30916833


def test_limit_then_resume_never_downloads_twice(conn, one, dsn):
    seed(conn)
    site = Site()
    first = make(dsn, site, limit=4).run()
    assert (first.outcome, first.done) == (eng.LIMIT, 4)
    second = make(dsn, site).run()
    assert second.outcome == eng.FINISHED
    assert len(site.asked) == len(set(site.asked)) == 12              # 1 list and 11 candidates
    assert one("SELECT count(*) FROM candidates") == 11
    assert one("SELECT count(*) FROM pages WHERE status='parsed'") == 12


def test_errors_are_retried_and_recorded(conn, one, dsn):
    calls = {}

    def site(request):
        url = str(request.url)
        calls[url] = calls.get(url, 0) + 1
        if url.endswith("=1"):
            return httpx.Response(404)
        return httpx.Response(503) if calls[url] < 3 else httpx.Response(200, content=b"<p>empty list</p>")
    seed(conn, urls=(LIST + "1", LIST + "579"))
    make(dsn, site).run()
    assert calls == {LIST + "1": 1, LIST + "579": 3}
    assert one("SELECT status FROM pages WHERE url=%s", LIST + "1") == "failed"
    assert one("SELECT status FROM pages WHERE url=%s", LIST + "579") == "parsed"


def test_refusal_stops_at_once_and_loses_nothing(conn, one, dsn):
    seed(conn, urls=[LIST + str(i) for i in range(9)])
    result = make(dsn, lambda r: httpx.Response(403)).run()
    assert result.outcome == eng.SITE_TROUBLE and "refused" in result.note
    assert one("SELECT count(*) FROM pages WHERE status='pending'") == 9


def test_unreadable_page_keeps_its_copy_and_retry_does_not_download(conn, one, dsn):
    url = BASE + "electoral_bonds/parties_highest_to_lowest.php"
    queue.enqueue(conn, "bonds", [url], "bonds")
    conn.commit()
    asked = []
    make(dsn, lambda r: asked.append(1) or httpx.Response(200, content=b"<p>odd"), "bonds").run()
    assert one("SELECT status FROM pages") == "fetched" and "no bond rows" in one("SELECT error FROM pages")
    queue.retry_problems(conn, "bonds")
    conn.commit()
    make(dsn, lambda r: asked.append(1) or httpx.Response(200), "bonds").run()
    assert len(asked) == 1


def test_pages_that_link_to_each_other_do_not_deadlock(conn, one, dsn):
    """Both workers hold their own page while queueing the other's, as the bond, party and expense pages do."""
    urls = [f"{BASE}electoral_bonds/donors_highest_to_lowest.php?page={n}" for n in (1, 2)]
    queue.enqueue(conn, "bonds", urls, "bonds")
    conn.commit()
    both = threading.Barrier(2, timeout=10)

    def site(request):
        both.wait()
        n = int(str(request.url)[-1])
        return httpx.Response(200, content=f"<table><tr><td>{n}</td><td>Donor</td><td>Rs 500</td></tr></table>"
                                           f"<a href='{urls[0]}'>1</a><a href='{urls[1]}'>2</a>".encode())
    result = make(dsn, site, "bonds").run()
    assert (result.outcome, result.done) == (eng.FINISHED, 2), result.note
    assert one("SELECT count(*) FROM electoral_bonds") == 2


def test_a_deadlock_is_tried_again(conn, one, dsn, monkeypatch):
    seed(conn, urls=(LIST + "579",))
    load, calls = loader.load_page, []

    def flaky(*args):
        calls.append(1)
        if len(calls) == 1:
            raise psycopg.errors.DeadlockDetected("deadlock detected")
        return load(*args)
    monkeypatch.setattr(loader, "load_page", flaky)
    result = make(dsn, Site(), limit=1).run()
    assert (result.outcome, result.done, result.problems) == (eng.LIMIT, 1, 0)
    assert len(calls) == 2


def test_low_disk_space_stops_before_downloading(conn, dsn, monkeypatch):
    seed(conn)
    site = Site()
    monkeypatch.setattr(database, "free_gb", lambda c: 0.3)
    result = make(dsn, site, min_free_gb=3).run()
    assert result.outcome == eng.ERROR and "0.3 GB" in result.note and not site.asked


def test_plain_nils_are_not_stored(conn, one):
    loader.load_page(conn, BASE + "LokSabha2024/candidate.php?candidate_id=5395", "candidate", SLUG, PAGES["cand24"].decode())
    conn.commit()
    assert one("SELECT count(*) FROM declarations WHERE amount_status='nil' AND owner<>'total'") == 0
    assert one("SELECT count(*) FROM declarations WHERE amount_status='nil' AND owner='total'") > 0
    assert one("SELECT sum(amount) FROM declarations WHERE description='Agricultural Land' AND owner<>'total'") == 11492000


def test_only_one_crawl_at_a_time(conn, dsn):
    seed(conn)
    with database.connect(dsn) as other:
        other.execute("SELECT pg_advisory_lock(%s)", (eng.CRAWL_LOCK,))
        assert make(dsn, Site()).run().outcome == eng.ERROR


def test_one_election_under_two_spellings(conn, one):
    queue.enqueue(conn, "election", [BASE + "LokSabha2004/", BASE + "loksabha2004/"], "loksabha2004")
    conn.commit()
    assert one("SELECT count(*) FROM pages") == 1


# ---- manager ----

def until(condition, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.02)
    pytest.fail("timed out")


@pytest.fixture
def app(conn, dsn, monkeypatch):
    """A manager on a fake site. Calling it again is like restarting the app."""
    monkeypatch.setattr(database, "init_db", lambda c: None)          # keep the real start pages out
    site, opened = Site(wait=0.05), []

    def factory(d, section, workers, delay, on_page, min_free_gb):
        return make(d, app.site, section, workers=workers, on_page=on_page)

    def open_app():
        m = Manager(Settings(dsn), engine_factory=factory)
        m.start()
        opened.append(m)
        return m
    app = open_app
    app.site = site
    yield app
    for m in opened:
        m.close()


def status(m, key=SLUG):
    return next(s["status"] for s in m.snapshot()["sections"] if s["key"] == key)


def test_pause_resume_and_restart(conn, one, app):
    seed(conn)
    m = app()
    assert m.resume([SLUG]) == 1
    until(lambda: len(app.site.asked) >= 3)
    m.pause([SLUG])
    until(lambda: status(m) == "paused")
    count = len(app.site.asked)
    time.sleep(0.3)
    assert len(app.site.asked) == count < 12                          # really stopped
    m.resume([SLUG])
    until(lambda: len(app.site.asked) >= count + 2)
    m.close()                                                         # app closed mid-crawl
    count = len(app.site.asked)
    m = app()
    assert status(m) == "paused" and len(app.site.asked) == count     # nothing starts by itself
    m.resume([SLUG])
    until(lambda: status(m) == "done")
    assert len(app.site.asked) == len(set(app.site.asked)) == 12
    assert one("SELECT count(*) FROM candidates") == 11


def test_sections_wait_their_turn_and_can_be_paused_while_waiting(conn, app):
    seed(conn)
    seed(conn, urls=[BASE + "ls2009/index.php?action=show_candidates&constituency_id=1"], section="ls2009")
    seed(conn, urls=[BASE + "ls2014/index.php?action=show_candidates&constituency_id=1"], section="ls2014")
    m = app()
    m.resume([SLUG, "ls2009", "ls2014"])
    until(lambda: status(m) == "running")
    assert status(m, "ls2009") == status(m, "ls2014") == "queued"
    m.pause(["ls2009"])
    until(lambda: status(m, "ls2014") == "done", 20)
    assert status(m) == "done" and status(m, "ls2009") == "paused"


def three(conn):
    seed(conn)
    for slug in ("ls2009", "ls2014"):
        seed(conn, urls=[f"{BASE}{slug}/index.php?action=show_candidates&constituency_id={i}" for i in range(3)], section=slug)


def waiting(m):
    """Keys in line, or remembered from the line, in order."""
    return [s["key"] for s in sorted(m.snapshot()["sections"], key=lambda s: s["queue_position"] or 0) if s["queue_position"]]


def test_run_next_moves_to_the_front(conn, app):
    three(conn)
    m = app()
    m.resume([SLUG, "ls2009"])
    until(lambda: status(m) == "running")
    assert waiting(m) == ["ls2009"]
    assert m.run_next(["ls2014"]) == 1 and waiting(m) == ["ls2014", "ls2009"]
    assert m.run_next(["ls2009"]) == 1 and waiting(m) == ["ls2009", "ls2014"]
    assert status(m) == "running" and m.run_next([SLUG]) == 0


def test_run_now_swaps_and_the_first_one_continues_next(conn, one, app):
    three(conn)
    app.site.wait = 0.3
    m = app()
    m.resume([SLUG, "ls2009"])
    until(lambda: status(m) == "running" and len(app.site.asked) >= 2)
    assert m.run_now(["ls2014"]) == 1 and m.snapshot()["switching"]
    until(lambda: status(m, "ls2014") == "running")
    assert waiting(m) == [SLUG, "ls2009"]
    until(lambda: status(m) == status(m, "ls2009") == status(m, "ls2014") == "done", 30)
    assert len(app.site.asked) == len(set(app.site.asked))


def test_pause_all_and_closing_both_remember_the_queue(conn, app):
    three(conn)
    m = app()
    m.resume([SLUG, "ls2014", "ls2009"])
    until(lambda: status(m) == "running" and len(app.site.asked) >= 1)
    assert m.pause_all() == 3
    until(lambda: status(m) == "paused")
    time.sleep(0.2)
    assert m.current is None and waiting(m) == [SLUG, "ls2014", "ls2009"]      # nothing else took its place
    assert m.resume_all() == 3
    until(lambda: status(m) == "running")
    m.close()
    m = app()
    m.pause(["ls2014"])                                                       # nothing to pause: it stays remembered
    assert waiting(m) == [SLUG, "ls2014", "ls2009"]
    m.resume_all()
    until(lambda: status(m) == "running")
    m.pause([SLUG])                                                           # one paused by hand is not
    m.pause(["ls2014"])
    until(lambda: status(m, "ls2009") == "done")
    assert status(m) == status(m, "ls2014") == "paused" and m.resume_all() == 0


def test_speed_ignores_time_the_pc_slept(conn, app):
    m = app()
    m.page_times.extend([0, 1, 2, 3, 30000, 30001, 30002, 30003])
    assert m.snapshot()["pages_per_minute"] == 60


def test_trouble_pauses_everything_waiting(conn, app):
    app.site = lambda r: httpx.Response(403)
    seed(conn)
    seed(conn, urls=[BASE + "ls2009/index.php?action=show_candidates&constituency_id=1"], section="ls2009")
    m = app()
    m.resume([SLUG, "ls2009"])
    until(lambda: status(m) == status(m, "ls2009") == "paused")


def test_delete_raw_only_when_done(conn, one, app):
    seed(conn)
    m = app()
    assert m.delete_raw([SLUG]) == 0
    m.resume([SLUG])
    until(lambda: status(m) == "done")
    assert m.delete_raw([SLUG]) == 12
    assert one("SELECT count(*) FROM pages WHERE body_gz IS NOT NULL") == 0 and one("SELECT count(*) FROM candidates") == 11
