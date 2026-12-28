"""Runs a saved page in an invisible Edge so the page's own script fills in the parts it writes itself.

Nothing is downloaded: the saved copy is served to the browser and every other request is blocked.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from ..parsers.html import HIDDEN_SCRIPT

log = logging.getLogger("myneta.renderer")
RECYCLE_AFTER = 1000              # pages; a fresh browser keeps memory use flat over long crawls
COUNT_WRITES = """(() => { window.__writes = 0;
  for (const name of ['write', 'writeln']) {
    const original = document[name].bind(document);
    document[name] = (...a) => { window.__writes++; return original(...a); };
  } })()"""


class RenderError(Exception):
    """This page did not reveal its data."""


class BrowserUnavailable(Exception):
    """No browser could be started, so no page can be rendered."""


def needs_rendering(html: str) -> bool:
    return HIDDEN_SCRIPT.search(html) is not None


def _end_process_tree(pid: int) -> None:
    """End the browser we started and its helpers. Helpers left behind hold its temporary files open."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.kill(pid, signal.SIGTERM)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.debug("Browser had already gone: %r", e)


class Renderer:
    """One browser shared by all workers, since each one costs a few hundred MB of memory.

    Playwright belongs to the thread that starts it, so all the work happens on a thread of its own.
    """

    def __init__(self) -> None:
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="renderer")
        self._pw = self._browser = self._page = self._pid = None
        self._html, self._rendered = b"", 0

    def render(self, url: str, html: str) -> str:
        """The finished page, without scripts. Raises RenderError if any hidden block stayed hidden."""
        return self._thread.submit(self._render, url, html).result()

    def close(self) -> None:
        self._thread.submit(self._close).result()
        self._thread.shutdown()

    def _start(self) -> None:
        try:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(channel="msedge", headless=True)
            context = self._browser.new_context()
            context.add_init_script(COUNT_WRITES)
            self._page = context.new_page()
            self._page.route("**/*", self._serve)
            info = self._browser.new_browser_cdp_session().send("SystemInfo.getProcessInfo")
            self._pid = next((p["id"] for p in info["processInfo"] if p["type"] == "browser"), None)
        except PlaywrightError as e:
            self._close()
            raise BrowserUnavailable(f"Microsoft Edge could not be started: {e}") from e
        log.info("Invisible browser started")

    def _serve(self, route) -> None:
        if route.request.is_navigation_request() and route.request.frame == self._page.main_frame:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=self._html)
        else:
            route.abort()

    def _render(self, url: str, html: str) -> str:
        if self._rendered >= RECYCLE_AFTER:
            self._close()
        if self._page is None:
            self._start()
        self._rendered += 1
        expected = len(HIDDEN_SCRIPT.findall(html))
        self._html = html.encode("utf-8")
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=15000)
            writes = self._page.evaluate("window.__writes")
            if writes < expected:
                raise RenderError(f"{expected} hidden blocks but only {writes} were written")
            return self._page.evaluate("() => { document.querySelectorAll('script').forEach(s => s.remove());"
                                       " return '<!DOCTYPE html>' + document.documentElement.outerHTML; }")
        except PlaywrightError as e:
            self._close()                            # start clean for the next page
            raise RenderError(str(e).splitlines()[0]) from e

    def _close(self) -> None:
        if self._pid:                                # Edge can take 30 seconds to close when asked politely
            _end_process_tree(self._pid)
        for part, stop in ((self._browser, "close"), (self._pw, "stop")):
            try:
                if part is not None:
                    getattr(part, stop)()
            except Exception as e:                   # already gone; nothing left to release
                log.debug("Browser cleanup: %r", e)
        self._pw = self._browser = self._page = self._pid = None
        self._rendered = 0
