"""Runs queued sections one at a time in the background, and handles start, pause, resume and retry."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

from ..config import Settings
from ..storage import database, queue, sections
from .engine import ERROR, FINISHED, PAUSED, SITE_TROUBLE, Engine

log = logging.getLogger("myneta.manager")
LONG_GAP = 180        # seconds without a page: the PC slept or the site was down, so it says nothing about speed


class Manager:
    def __init__(self, settings: Settings, engine_factory=Engine):
        self.settings, self.engine_factory = settings, engine_factory
        self.lock = threading.RLock()
        self.wake, self.closing = threading.Event(), threading.Event()
        self.engine: Engine | None = None
        self.current: str | None = None
        self.pausing = False
        self.restart_after_pause = self.hold = False
        self.page_times: deque[float] = deque(maxlen=60)
        self.thread = threading.Thread(target=self._loop, name="manager", daemon=True)

    # ---- life cycle ----

    def start(self) -> None:
        with database.connect(self.settings.database_url) as conn:
            database.init_db(conn)
            n = sections.pause_all_waiting(conn, "Paused when the app closed")
        if n:
            log.info("%d sections were left running or waiting last time; they are now paused", n)
        self.thread.start()

    def close(self) -> None:
        """Finish the page in progress and stop. Sections resume from here next time."""
        with self.lock:
            self.closing.set()
            self.wake.set()
            if self.engine:
                self.pausing = True
                self.engine.pause()
        if self.thread.is_alive():
            self.thread.join(90)

    # ---- actions from the UI ----

    def resume(self, keys: list[str]) -> int:
        """Start or resume. Sections wait their turn."""
        started = 0
        with self.lock, database.connect(self.settings.database_url) as conn:
            for key in keys:
                if key == self.current:
                    self.restart_after_pause = self.pausing
                    started += self.pausing
                    continue
                started += sections.add_to_queue(conn, key)
        if started:
            log.info("Queued %s", _names(keys))
        self.wake.set()
        return started

    def resume_all(self) -> int:
        """Start again whatever was running or waiting when everything stopped, in the same order."""
        with database.connect(self.settings.database_url) as conn:
            keys = sections.held(conn)
        return self.resume(keys)

    def run_next(self, keys: list[str]) -> int:
        """Move to the front of the queue, keeping the order given."""
        with self.lock, database.connect(self.settings.database_url) as conn:
            moved = sum(sections.add_to_front(conn, key) for key in reversed(keys) if key != self.current)
        if moved:
            log.info("Moved to the front: %s", _names(keys))
        self.wake.set()
        return moved

    def run_now(self, keys: list[str]) -> int:
        """Swap the running section for this one. The interrupted section continues right after it."""
        with self.lock:
            moved = self.run_next(keys)
            if moved and self.engine and not self.pausing:
                self.pausing = self.restart_after_pause = True
                self.engine.pause()
                log.info("Pausing %s after the page in progress", self.current)
        return moved

    def pause(self, keys: list[str]) -> int:
        paused = 0
        with self.lock, database.connect(self.settings.database_url) as conn:
            for key in keys:
                if key == self.current and self.engine:
                    self._pause_current()
                    paused += 1
                else:
                    paused += conn.execute("UPDATE sections SET status='paused', held=false, note=NULL "
                                           "WHERE key=%s AND status='queued'", (key,)).rowcount
        return paused

    def pause_all(self) -> int:
        """Stop everything. `resume_all` picks it up again."""
        with self.lock, database.connect(self.settings.database_url) as conn:
            paused = conn.execute("UPDATE sections SET status='paused', held=true, note=NULL WHERE status='queued'").rowcount
            if self.engine:
                self._pause_current(hold=True)
                paused += 1
        return paused

    def _pause_current(self, hold: bool = False) -> None:
        self.restart_after_pause, self.hold = False, hold
        if not self.pausing:
            self.pausing = True
            self.engine.pause()
            log.info("Pausing %s after the page in progress", self.current)

    def retry(self, keys: list[str]) -> int:
        with database.connect(self.settings.database_url) as conn:
            pages = sum(queue.retry_problems(conn, key) for key in keys)
        log.info("Retrying %d problem pages in %s", pages, _names(keys))
        self.resume(keys)
        return pages

    def retry_missing(self, keys: list[str]) -> int:
        with database.connect(self.settings.database_url) as conn:
            pages = sum(queue.retry_problems(conn, key, missing=True) for key in keys)
        log.info("Checking %d missing pages again in %s", pages, _names(keys))
        self.resume(keys)
        return pages

    def delete_raw(self, keys: list[str]) -> int:
        """Only for finished sections: the data stays, the saved page copies go."""
        with database.connect(self.settings.database_url) as conn:
            done = [r[0] for r in conn.execute("SELECT key FROM sections WHERE key=ANY(%s) AND status='done'", (keys,))]
            pages = sum(queue.delete_raw(conn, key) for key in done)
        log.info("Deleted %d raw pages from %s", pages, _names(done))
        return pages

    def snapshot(self) -> dict:
        with database.connect(self.settings.database_url) as conn:
            rows, free = sections.overview(conn), database.free_gb(conn)
        with self.lock:
            current, pausing, times = self.current, self.pausing, list(self.page_times)
            switching = bool(current and pausing and self.restart_after_pause)
        gaps = [g for g in (b - a for a, b in zip(times, times[1:])) if g < LONG_GAP]
        rate = len(gaps) / sum(gaps) if len(gaps) >= 5 and sum(gaps) else None
        for r in rows:
            if r["key"] == current:
                r["status"] = "pausing" if pausing else "running"
            elif r["status"] == "running" or (r["status"] == "done" and r["pending"]):
                r["status"] = "paused"               # interrupted, or new pages were found after it finished
        return {"sections": rows, "groups": sections.GROUPS, "pages_per_minute": rate and round(rate * 60, 1),
                "switching": switching, "seconds_since_page": round(time.monotonic() - times[-1]) if times else None,
                "disk_free_gb": free and round(free, 1), "disk_needed_gb": self.settings.min_free_gb}

    # ---- background loop ----

    def _loop(self) -> None:
        while not self.closing.is_set():
            self.wake.clear()
            try:
                if not self._run_next():
                    self.wake.wait(2)
            except Exception:                        # e.g. Postgres restarting: keep trying
                log.exception("Section manager problem; trying again in 10 seconds")
                self.closing.wait(10)

    def _run_next(self) -> bool:
        s = self.settings
        with self.lock, database.connect(s.database_url) as conn:
            if self.closing.is_set():
                return False
            key = sections.next_queued(conn)
            if key is None:
                return False
            sections.set_status(conn, key, "running")
            self.page_times.clear()
            self.current, self.pausing, self.restart_after_pause, self.hold = key, False, False, False
            self.engine = self.engine_factory(s.database_url, key, s.workers, s.delay_seconds,
                                              on_page=lambda: self.page_times.append(time.monotonic()),
                                              min_free_gb=s.min_free_gb)
        log.info("Started %s", key)
        try:
            result = self.engine.run()
            with self.lock:                          # so a click can't land between saving and clearing the state
                self._finish(key, result)
                self.engine, self.current, self.pausing = None, None, False
        finally:
            with self.lock:
                self.engine, self.current, self.pausing = None, None, False
        return True

    def _finish(self, key: str, result) -> None:
        with self.lock, database.connect(self.settings.database_url) as conn:
            if result.outcome == FINISHED:
                sections.set_status(conn, key, "done")
            elif result.outcome == PAUSED and self.restart_after_pause:
                sections.set_status(conn, key, "queued")
            else:
                closing = self.closing.is_set()
                sections.set_status(conn, key, "paused", "Paused when the app closed" if closing else result.note,
                                    held=closing or self.hold or result.outcome in (SITE_TROUBLE, ERROR))
            if result.outcome in (SITE_TROUBLE, ERROR):
                sections.pause_all_waiting(conn, result.note)      # don't hammer the site with the next section
        level = logging.ERROR if result.outcome in (SITE_TROUBLE, ERROR) else logging.INFO
        log.log(level, "%s %s: %d pages read, %d problems, %.0f seconds%s", result.outcome.replace("_", " ").capitalize(),
                key, result.done, result.problems, result.seconds, f" ({result.note})" if result.note else "")


def _names(keys: list[str]) -> str:
    return ", ".join(keys[:5]) + (f" and {len(keys) - 5} more" if len(keys) > 5 else "")
