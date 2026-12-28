"""The page queue. It lives in Postgres, which is what makes pause and resume survive a restart."""
from __future__ import annotations

import gzip
from typing import NamedTuple
from urllib.parse import urlsplit

# Lower runs first. Candidates come before the next list, so finished constituencies appear early.
PRIORITY = {"home": 1, "state": 2, "bonds": 3, "election": 5, "candidate": 10, "list": 20, "constituency": 20, "table": 30}


# Pages the site links to but does not have. Asking again rarely helps, so they are not counted as problems.
MISSING = "status='failed' AND (http_status IN (404,410) OR error='site returned its Page Not Found body')"


class Page(NamedTuple):
    url: str
    kind: str
    section: str
    attempts: int
    body_gz: bytes | None


def slug_of(url: str) -> str | None:
    """Folder name in lower case: the site links to both LokSabha2004 and loksabha2004."""
    first = urlsplit(url).path.strip("/").split("/")[0]
    return first.lower() if first and "." not in first else None


def enqueue(conn, kind: str, urls, section: str) -> int:
    """Add pages we don't have yet.

    Known pages are skipped by looking, not by inserting. An insert would wait for a worker reading that page, and
    two pages that link to each other would then wait forever. New ones go in sorted order for the same reason.
    """
    added = 0
    for url in sorted(set(urls)):
        added += conn.execute(
            "INSERT INTO pages (url, kind, election_slug, section, priority) "
            "SELECT %(url)s, %(kind)s, %(slug)s, %(section)s, %(priority)s "
            "WHERE NOT EXISTS (SELECT 1 FROM pages WHERE url=%(url)s) ON CONFLICT DO NOTHING",
            {"url": url, "kind": kind, "slug": slug_of(url), "section": section, "priority": PRIORITY[kind]}).rowcount
    return added


def claim(conn, section: str) -> Page | None:
    """Lock the next page. The lock ends at commit, so after a crash the page is simply pending again."""
    row = conn.execute(
        "SELECT url, kind, section, attempts, body_gz FROM pages WHERE status='pending' AND section=%s "
        "ORDER BY priority, attempts, url LIMIT 1 FOR UPDATE SKIP LOCKED", (section,)).fetchone()
    return Page(*row) if row else None


def save_body(conn, url: str, body: bytes, http_status: int) -> None:
    conn.execute("UPDATE pages SET body_gz=%s, http_status=%s, fetched_at=now(), error=NULL WHERE url=%s",
                 (gzip.compress(body, 6), http_status, url))


def read_body(blob: bytes) -> str:
    return gzip.decompress(blob).decode("utf-8", "replace")


def mark(conn, url: str, status: str, error: str | None = None, hidden: int = 0) -> None:
    conn.execute("UPDATE pages SET status=%(s)s, error=%(e)s, hidden_blocks=%(h)s, "
                 "parsed_at=CASE WHEN %(s)s='parsed' THEN now() END WHERE url=%(u)s",
                 {"s": status, "e": error and error[:300], "h": hidden, "u": url})


def mark_fetch_failed(conn, url: str, http_status: int | None, error: str, permanent: bool) -> None:
    conn.execute("UPDATE pages SET status=%s, attempts=attempts+1, http_status=%s, error=%s WHERE url=%s",
                 ("failed" if permanent else "pending", http_status, error[:300], url))


def retry_problems(conn, section: str, missing: bool = False) -> int:
    """Failed downloads are fetched again; pages that would not parse are read again from their saved copy.

    `missing` picks the pages the site does not have instead of the real problems.
    """
    return conn.execute(
        "UPDATE pages SET status='pending', attempts=0, error=NULL, "
        "body_gz=CASE WHEN status='fetched' THEN body_gz END "
        f"WHERE section=%s AND status IN ('failed','fetched') AND ({MISSING}) IS {'TRUE' if missing else 'NOT TRUE'}",
        (section,)).rowcount


def rebuild(conn, section: str) -> int:
    """Queue every saved page to be read again, without downloading."""
    return conn.execute("UPDATE pages SET status='pending', attempts=0 WHERE section=%s AND body_gz IS NOT NULL",
                        (section,)).rowcount


def delete_raw(conn, section: str) -> int:
    return conn.execute("UPDATE pages SET body_gz=NULL WHERE section=%s AND status='parsed' AND body_gz IS NOT NULL",
                        (section,)).rowcount
