"""Logging setup.

logs/app.log     what the app did: sections started, paused, finished
logs/crawl.log   one line per page
logs/errors.log  warnings and errors from everywhere
"""
from __future__ import annotations

import logging
import re
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)-7s %(name)s | %(message)s"
PASSWORD = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")
APP_LINE = re.compile(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d),\d+ (\w+) +(myneta\.\w+) \| (.*)")
recent: deque[dict] = deque(maxlen=200)          # shown in the UI: one line per page
events: deque[dict] = deque(maxlen=200)          # shown in the UI: sections started, paused, finished


class RedactingFormatter(logging.Formatter):
    """Never lets a database password reach a log, tracebacks included."""

    def format(self, record: logging.LogRecord) -> str:
        return PASSWORD.sub(r"\1***@", super().format(record))


class RecentHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        text = PASSWORD.sub(r"\1***@", record.getMessage())
        date, clock = logging.Formatter().formatTime(record, "%Y-%m-%d %H:%M:%S").split()
        (recent if record.name.startswith("myneta.pages") else events).append(
            {"date": date, "time": clock, "level": record.levelname, "text": text})


def load_events(path: Path) -> None:
    """Fill the UI's history from the last run, so what happened overnight is still there after a restart."""
    events.clear()
    if not path.exists():
        return
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - 200_000))
        tail = f.read().decode("utf-8", "replace")
    for m in map(APP_LINE.fullmatch, tail.splitlines()):
        if m:                                    # not a traceback line
            events.append({"date": m[1], "time": m[2], "level": m[3], "text": m[5]})


def setup_logging(log_dir: Path, level: str = "INFO", console: bool = True) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    load_events(log_dir / "app.log")
    formatter = RedactingFormatter(FORMAT)

    def rotating(name: str, min_level: int = logging.NOTSET) -> logging.Handler:
        h = RotatingFileHandler(log_dir / name, maxBytes=10_000_000, backupCount=5, encoding="utf-8")
        h.setFormatter(formatter)
        h.setLevel(min_level)
        return h

    root = logging.getLogger("myneta")
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    root.setLevel(level)
    root.propagate = False
    app = rotating("app.log")
    app.addFilter(lambda r: not r.name.startswith("myneta.pages"))
    crawl = rotating("crawl.log")
    crawl.addFilter(lambda r: r.name.startswith("myneta.pages"))
    handlers = [app, crawl, rotating("errors.log", logging.WARNING), RecentHandler()]
    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        handlers.append(stream)
    for h in handlers:
        root.addHandler(h)
