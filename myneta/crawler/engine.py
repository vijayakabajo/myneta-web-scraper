"""Crawls one section politely: two connections, spaced requests, and backing off when the site struggles."""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass

import httpx
import psycopg

from ..parsers import PageMissing
from ..storage import database, loader, queue
from .renderer import BrowserUnavailable, Renderer, RenderError, needs_rendering

log = logging.getLogger("myneta.engine")
page_log = logging.getLogger("myneta.pages")

MAX_ATTEMPTS = 5
STOP_AFTER_FAILURES = 10          # in a row: the site is down or wants us to stop
LOAD_ATTEMPTS = 5                 # tries at storing a page when two workers block each other
PAGE_DEADLINE = 60                # seconds for a whole page, since the site can trickle one out for minutes
KEEP_IDLE = 1.5                   # seconds; the site drops idle connections after 2, which fails the next page
CRAWL_LOCK = 7_402_026            # Postgres advisory lock, so two copies of the app never crawl together
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; research-crawler/1.0)"}

FINISHED, PAUSED, LIMIT, SITE_TROUBLE, ERROR = "finished", "paused", "limit", "site_trouble", "error"


def http_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """IPv4 only: the site's IPv6 address often hangs, and Windows waits 21 seconds before trying the other."""
    return httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True, transport=transport or httpx.HTTPTransport(
        local_address="0.0.0.0", limits=httpx.Limits(keepalive_expiry=KEEP_IDLE)))


@dataclass
class Result:
    outcome: str
    note: str | None
    done: int
    problems: int
    seconds: float


class Engine:
    def __init__(self, dsn: str, section: str, workers: int = 2, delay: float = 1.0, limit: int | None = None,
                 transport: httpx.BaseTransport | None = None, renderer_factory=Renderer, on_page=None,
                 min_free_gb: float = 0):
        self.dsn, self.section, self.workers, self.delay, self.limit = dsn, section, workers, delay, limit
        self.transport, self.renderer_factory = transport, renderer_factory
        self.on_page, self.min_free_gb = on_page or (lambda: None), min_free_gb
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.next_start = 0.0
        self.active = self.taken = self.done = self.problems = self.failures_in_a_row = 0
        self.outcome, self.note = FINISHED, None

    # ---- control ----

    def pause(self) -> None:
        self._halt(PAUSED, None)

    def _halt(self, outcome: str, note: str | None) -> None:
        if not self.stop.is_set():
            self.outcome, self.note = outcome, note
            self.stop.set()

    def run(self) -> Result:
        """Blocks until the section is finished, paused or stopped by trouble."""
        started = time.monotonic()
        try:
            with database.connect(self.dsn) as guard:
                if not guard.execute("SELECT pg_try_advisory_lock(%s)", (CRAWL_LOCK,)).fetchone()[0]:
                    self._halt(ERROR, "Another copy of the app is already crawling")
                elif not self._disk_low(guard):
                    guard.commit()
                    renderer = self.renderer_factory()
                    threads = [threading.Thread(target=self._guarded_worker, args=(renderer,), name=f"worker-{i + 1}", daemon=True)
                               for i in range(self.workers)]
                    for t in threads:
                        t.start()
                    try:
                        for t in threads:
                            while t.is_alive():
                                t.join(0.2)
                    except KeyboardInterrupt:
                        self.pause()
                        for t in threads:
                            t.join(PAGE_DEADLINE + 20)
                    finally:
                        renderer.close()
        except psycopg.Error as e:
            log.exception("Database problem in section %s", self.section)
            self._halt(ERROR, f"Database problem: {type(e).__name__}")
        return Result(self.outcome, self.note, self.done, self.problems, round(time.monotonic() - started, 1))

    # ---- workers ----

    def _guarded_worker(self, renderer) -> None:
        try:
            self._worker(renderer)
        except BrowserUnavailable as e:
            log.error("%s", e)
            self._halt(ERROR, "The invisible browser (Microsoft Edge) could not start")
        except Exception as e:                       # say so instead of dying silently
            log.exception("Worker stopped in section %s", self.section)
            self._halt(ERROR, f"Unexpected error: {type(e).__name__}. See logs/errors.log")

    def _worker(self, renderer) -> None:
        with database.connect(self.dsn) as conn, http_client(self.transport) as http:
            while not self.stop.is_set():
                with self.lock:
                    if self.limit is not None and self.taken >= self.limit:
                        self._halt_when_idle()
                        return
                    self.active += 1
                    self.taken += 1
                try:
                    worked = self._one_page(conn, http, renderer)
                finally:
                    with self.lock:
                        self.active -= 1
                if not worked:
                    with self.lock:
                        self.taken -= 1
                        idle = self.active == 0
                    if idle:                         # nobody is working, so no new pages can appear
                        return
                    self.stop.wait(0.3)

    def _disk_low(self, conn) -> bool:
        free = database.free_gb(conn) if self.min_free_gb else None
        if free is None or free >= self.min_free_gb:
            return False
        self._halt(ERROR, f"Only {free:.1f} GB of disk space is left. Free up some space, then resume")
        return True

    def _halt_when_idle(self) -> None:
        if self.outcome == FINISHED:                 # other worker finishes its page, then also sees the limit
            self.outcome, self.note = LIMIT, f"Stopped after {self.limit} pages"

    def _one_page(self, conn, http, renderer) -> bool:
        page = queue.claim(conn, self.section)
        if page is None:
            conn.rollback()
            return False
        started = time.monotonic()
        if page.body_gz is not None:                 # already downloaded: just read it again
            html = queue.read_body(page.body_gz)
        else:
            self._wait_turn()
            if self.stop.is_set():
                conn.rollback()
                return True
            started = time.monotonic()
            try:
                body, code = self._download(http, page.url)
            except httpx.HTTPError as e:
                self._download_failed(conn, page, e)
                return True
            queue.save_body(conn, page.url, body, code)
            html = body.decode("utf-8", "replace")
        status, error = self._read(conn, page, html, renderer)
        conn.commit()
        with self.lock:
            self.done += status == "parsed"
            self.problems += status != "parsed"
            self.failures_in_a_row = 0
        self.on_page()
        if (self.done + self.problems) % 25 == 0:
            self._disk_low(conn)
            conn.commit()
        if error:
            page_log.warning("%s %s | %s", status, page.url, error)
        else:
            page_log.info("%s %s %.1fs", page.kind, page.url, time.monotonic() - started)
        return True

    def _read(self, conn, page: queue.Page, html: str, renderer) -> tuple[str, str | None]:
        """Reveal, parse and load one page. A bad page is recorded and its raw copy kept."""
        try:
            if needs_rendering(html):
                html = renderer.render(page.url, html)
            hidden = self._load(conn, page, html)
            queue.mark(conn, page.url, "parsed", hidden=hidden)
            return "parsed", None
        except PageMissing as e:
            status, error = "failed", str(e)
        except (psycopg.OperationalError, psycopg.InterfaceError, BrowserUnavailable):
            raise
        except RenderError as e:
            status, error = "fetched", f"hidden data did not appear: {e}"
        except Exception as e:
            log.exception("Could not read %s", page.url)
            status, error = "fetched", f"parse: {e!r}"
        queue.mark(conn, page.url, status, error)
        return status, error

    @staticmethod
    def _load(conn, page: queue.Page, html: str) -> int:
        """Store the page. If two workers block each other, Postgres cancels one, which waits briefly and tries again."""
        for attempt in range(1, LOAD_ATTEMPTS + 1):
            try:
                with conn.transaction():
                    return loader.load_page(conn, page.url, page.kind, page.section, html)
            except psycopg.errors.DeadlockDetected:
                if attempt == LOAD_ATTEMPTS:
                    raise
                log.warning("Deadlock while storing %s, trying again", page.url)
                time.sleep(random.uniform(0.1, 0.5) * attempt)
        raise AssertionError("unreachable")

    # ---- network ----

    def _wait_turn(self) -> None:
        """One shared clock: downloads start at least `delay` seconds apart however many workers run."""
        with self.lock:
            start = max(time.monotonic(), self.next_start)
            self.next_start = start + self.delay
        self.stop.wait(max(0.0, start - time.monotonic()))

    @staticmethod
    def _download(http: httpx.Client, url: str) -> tuple[bytes, int]:
        deadline = time.monotonic() + PAGE_DEADLINE
        with http.stream("GET", url) as r:
            r.raise_for_status()
            chunks = []
            for chunk in r.iter_bytes():
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise httpx.ReadTimeout(f"page took over {PAGE_DEADLINE}s")
        return b"".join(chunks), r.status_code

    def _download_failed(self, conn, page: queue.Page, error: httpx.HTTPError) -> None:
        response = getattr(error, "response", None)
        code = response.status_code if response is not None else None
        gone, refused = code in (404, 410), code in (401, 403)
        permanent = gone or (not refused and page.attempts + 1 >= MAX_ATTEMPTS)
        queue.mark_fetch_failed(conn, page.url, code, repr(error), permanent)
        conn.commit()
        page_log.warning("download failed (attempt %d%s) %s | %r", page.attempts + 1,
                         ", giving up" if permanent else "", page.url, error)
        with self.lock:
            self.problems += permanent
            if gone:
                return
            self.failures_in_a_row += 1
            wait = min(300, 5 * 2 ** self.failures_in_a_row)
            retry_after = response.headers.get("retry-after", "") if response is not None else ""
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            if self.delay:                           # tests run without delay
                self.next_start = max(self.next_start, time.monotonic() + wait)
            if refused:
                self._halt(SITE_TROUBLE, f"The site refused access (HTTP {code}). Check with ADR before resuming")
            elif self.failures_in_a_row >= STOP_AFTER_FAILURES:
                self._halt(SITE_TROUBLE, f"The site failed {STOP_AFTER_FAILURES} times in a row. Try again later")
