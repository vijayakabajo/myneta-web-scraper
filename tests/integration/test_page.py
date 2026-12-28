"""The page itself, in a real (invisible) Edge, on a fake site."""
import re
import threading

import pytest
import uvicorn
from myneta.storage import queue, sections
from myneta.ui.server import create_app
from playwright.sync_api import expect, sync_playwright
from test_crawl import app, three, until  # noqa: F401  (app is a fixture)

STATES = ("Assam", "Bihar", "Delhi", "Goa", "Gujarat", "Haryana", "Kerala", "Manipur", "Odisha", "Punjab", "Sikkim", "Tripura")


@pytest.fixture
def page(conn, app):  # noqa: F811
    three(conn)
    for state in STATES:
        for year in (2017, 2022):
            slug = f"{state.lower()}{year}"
            sections.register_election(conn, slug, state)
            queue.enqueue(conn, "election", [f"https://www.myneta.info/{slug}/"], slug)
    conn.commit()
    app.site.wait = 0.5
    manager = app()
    manager.start = lambda: None                                   # the fixture has already started it
    server = uvicorn.Server(uvicorn.Config(create_app(manager), host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until(lambda: server.started)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        tab = browser.new_page(viewport={"width": 1400, "height": 950})
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto(f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/")
        yield tab
        browser.close()
    server.should_exit = True
    thread.join(20)
    assert errors == []


def test_start_pause_everything_and_resume(page):
    now, waiting = page.locator("#now"), page.locator("#queue li")
    page.get_by_role("button", name="Start all 3").click()
    expect(now).to_contain_text("Crawling")
    expect(waiting).to_have_count(2)
    now.get_by_role("button", name="Pause everything").click()
    expect(now).to_contain_text("Nothing is running")
    expect(waiting).to_have_count(0)
    now.get_by_role("button", name=re.compile("Resume all 3")).click()
    expect(now).to_contain_text("Crawling")
    expect(waiting).to_have_count(2)


def test_find_a_state_and_start_it(page):
    page.get_by_role("button", name=re.compile("^State assemblies")).click()
    rows = page.locator(".rows .row")
    expect(rows).to_have_count(len(STATES))
    box = page.locator(".rows").bounding_box()
    shown = [r for r in (row.bounding_box() for row in rows.all()) if r["y"] + r["height"] <= box["y"] + box["height"] + 1]
    assert len(shown) == 10                                        # the rest scroll

    page.keyboard.press("/")
    page.keyboard.type("goa 2017")
    expect(rows).to_have_count(1)
    page.get_by_role("button", name=re.compile("^Goa 2017: not started")).click()
    panel = page.locator("#drawer")
    expect(panel).to_contain_text("Not started")
    panel.get_by_role("button", name="Start").click()
    expect(page.locator("#toasts")).to_contain_text("Started Goa 2017")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    page.locator("#search").fill("nowhere")
    expect(page.locator(".browse")).to_contain_text("Nothing matches")
