"""Command line. `python -m myneta ui` is the normal way in; the rest help with checking and repair."""
from __future__ import annotations

import argparse
import logging
import sys

import psycopg

from .config import ConfigError, load_settings
from .crawler.engine import ERROR, SITE_TROUBLE, Engine
from .log import setup_logging
from .storage import database, queue, sections
from .ui.server import serve

log = logging.getLogger("myneta.cli")


def table(rows: list[tuple], names: list[str]) -> None:
    cells = [names, *[["" if v is None else str(v) for v in r] for r in rows]]
    widths = [min(60, max(len(r[i]) for r in cells)) for i in range(len(names))]
    for r in cells:
        print("  ".join(v[:60].ljust(w) for v, w in zip(r, widths)).rstrip())


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="myneta")
    sub = p.add_subparsers(dest="command", required=True)
    ui = sub.add_parser("ui", help="open the crawler page")
    ui.add_argument("--no-browser", action="store_true")
    sub.add_parser("init", help="create or update the tables")
    sub.add_parser("sections", help="list sections and progress")
    c = sub.add_parser("crawl", help="run one section without the UI")
    c.add_argument("section")
    c.add_argument("--limit", type=int, help="stop after this many pages")
    r = sub.add_parser("rebuild", help="read a section's saved pages again, without downloading")
    r.add_argument("section")
    sub.add_parser("check", help="compare our candidate counts and asset totals with the site's")
    a = p.parse_args()

    try:
        settings = load_settings()
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    setup_logging(settings.log_dir, settings.log_level)

    if a.command == "ui":
        return serve(settings, not a.no_browser)
    try:
        with database.connect(settings.database_url) as conn:
            if a.command != "check":
                database.init_db(conn)
            if a.command == "init":
                print("Tables are ready.")
            elif a.command == "sections":
                table([(s["key"], s["title"], s["group_name"], s["status"], s["parsed"], s["total"], s["problems"])
                       for s in sections.overview(conn)],
                      ["section", "title", "group", "status", "read", "total", "problems"])
            elif a.command == "check":
                cur = conn.execute("""
                    SELECT e.slug AS section, e.candidates_reported AS site_total, count(c.candidate_id) AS loaded,
                           count(*) FILTER (WHERE c.movable_assets_status='hidden') AS still_hidden,
                           count(*) FILTER (WHERE c.assets_match) AS assets_add_up,
                           count(*) FILTER (WHERE NOT c.assets_match) AS assets_differ
                    FROM elections e LEFT JOIN candidates c ON c.election_slug=e.slug GROUP BY 1,2 ORDER BY 1""")
                table(cur.fetchall(), [d.name for d in cur.description])
            elif a.command == "rebuild":
                print(f"Queued {queue.rebuild(conn, a.section)} saved pages.")
    except psycopg.OperationalError as e:
        log.error("Could not use the database: %s", e)
        return 1
    if a.command in ("crawl", "rebuild"):
        result = Engine(settings.database_url, a.section, settings.workers, settings.delay_seconds,
                        getattr(a, "limit", None), min_free_gb=settings.min_free_gb).run()
        log.info("%s: %d pages read, %d problems, %.0f seconds. %s", result.outcome, result.done, result.problems,
                 result.seconds, result.note or "")
        return 1 if result.outcome in (ERROR, SITE_TROUBLE) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
