"""Sections: the units a person starts, pauses and resumes."""
from __future__ import annotations

import re

from .queue import MISSING

LOK_SABHA, STATES, LOCAL = "Lok Sabha", "State assemblies", "Local bodies"
MINISTERS, EXPENSES, PARTIES, BONDS, SETUP = ("Rajya Sabha and ministers", "Election expenses", "Party finances",
                                              "Electoral bonds", "Setup")
GROUPS = [SETUP, LOK_SABHA, STATES, LOCAL, MINISTERS, EXPENSES, PARTIES, BONDS]
FIXED = [("discovery", "Find all elections", SETUP), ("expenses", "Winners' election expenses", EXPENSES),
         ("party", "Party income, spending and donations", PARTIES), ("bonds", "Electoral bonds", BONDS)]

# Names for folders that don't say what they are. Everything else is named from its state or its own page.
TITLES = {
    "bihar2022": "Bihar Municipal Corporation 2022", "bihar2017": "Bihar Municipal Corporation 2017",
    "delhi2022": "Delhi Municipal Corporation 2022", "delhi2017": "Delhi Municipal Corporation 2017",
    "mcd2012": "Delhi Municipal Corporation 2012", "odishapanchayat2022": "Odisha Panchayat 2022",
    "suratmuncorpgujarat2021": "Surat Municipal Corporation 2021", "ccpanaji2016": "Panaji City Corporation 2016",
    "bmc2012": "Mumbai Municipal Corporation 2012", "punjab_mc_2012": "Punjab Municipal Corporations 2012",
    "pmc2007": "PMC 2007", "rajsab09aff": "Rajya Sabha affidavits", "rajsab09sec": "Rajya Sabha 2009 Secretariat"}


def create_fixed(conn) -> None:
    for row in FIXED:
        conn.execute("INSERT INTO sections (key, title, group_name) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", row)
    for (key,) in conn.execute("SELECT key FROM sections WHERE title=key").fetchall():
        conn.execute("UPDATE sections SET title=%s WHERE key=%s", (default_title(key), key))


def default_title(slug: str) -> str:
    if slug in TITLES:
        return TITLES[slug]
    prefix = {LOK_SABHA: "Lok Sabha", MINISTERS: "Union Council of Ministers"}.get(group_of(slug))
    return f"{prefix} {year_of(slug) or ''}".strip() if prefix else slug


def year_of(slug: str) -> int | None:
    m = re.search(r"(?:19|20)\d\d", slug)
    if m:
        return int(m[0])
    m = re.search(r"\d\d", slug)                     # ap09, manipur07
    return 2000 + int(m[0]) if m else None


def group_of(slug: str) -> str:
    if re.match(r"(loksabha|ls)\d", slug):
        return LOK_SABHA
    if re.match(r"(rajsab|union)", slug):
        return MINISTERS
    return LOCAL


def register_election(conn, slug: str, state: str | None) -> None:
    """Add an election section. Only state pages know the state, so they override a guess from the home page."""
    year = year_of(slug)
    title = f"{state} {year or ''}".strip() if state else default_title(slug)
    if state and slug.endswith("ver4"):              # the site has two folders for these elections
        title += " (Ver4)"
    conn.execute(
        "INSERT INTO sections (key, title, group_name, state, year) VALUES (%s,%s,%s,%s,%s) "
        "ON CONFLICT (key) DO " + ("UPDATE SET group_name=EXCLUDED.group_name, state=EXCLUDED.state, "
                                   "title=EXCLUDED.title" if state else "NOTHING"),
        (slug, title, STATES if state else group_of(slug), state, year))


def set_title(conn, key: str, title: str) -> None:
    conn.execute("UPDATE sections SET title=%s WHERE key=%s AND title NOT LIKE '%%(Ver4)'", (title, key))


def set_status(conn, key: str, status: str, note: str | None = None, held: bool = False) -> None:
    conn.execute("UPDATE sections SET status=%(s)s, note=%(n)s, held=%(h)s, "
                 "finished_at=CASE WHEN %(s)s='done' THEN now() END WHERE key=%(k)s",
                 {"s": status, "n": note, "h": held, "k": key})


CAN_QUEUE = ("status IN ('idle','paused','done','running') "
             "AND EXISTS (SELECT 1 FROM pages p WHERE p.section=s.key AND p.status='pending')")


def add_to_queue(conn, key: str) -> int:
    return conn.execute(f"UPDATE sections s SET status='queued', note=NULL, held=false, queued_at=clock_timestamp() "
                        f"WHERE key=%s AND {CAN_QUEUE}", (key,)).rowcount


def add_to_front(conn, key: str) -> int:
    """Ahead of everything waiting, and of the running section should that go back in the queue."""
    return conn.execute(
        "UPDATE sections s SET status='queued', note=NULL, held=false, queued_at=coalesce((SELECT min(queued_at) FROM sections "
        f"WHERE status IN ('queued','running')), clock_timestamp()) - interval '1 second' "
        f"WHERE key=%s AND (status='queued' OR {CAN_QUEUE})", (key,)).rowcount


def next_queued(conn) -> str | None:
    row = conn.execute("SELECT key FROM sections WHERE status='queued' ORDER BY queued_at, year DESC NULLS LAST, key "
                       "LIMIT 1").fetchone()
    return row[0] if row else None


def pause_all_waiting(conn, note: str | None) -> int:
    """Stop everything but remember it, in order, for `held`."""
    return conn.execute("UPDATE sections SET status='paused', held=true, note=%s WHERE status IN ('queued','running')",
                        (note,)).rowcount


def held(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT key FROM sections WHERE held ORDER BY queued_at, year DESC NULLS LAST, key")]


def overview(conn) -> list[dict]:
    """One row per section with its progress. `total` uses the site's own count until every list has been read."""
    cur = conn.execute(f"""
        WITH p AS (
            SELECT section, count(*) AS queued, count(*) FILTER (WHERE status='parsed') AS parsed,
                   count(*) FILTER (WHERE status IN ('failed','fetched') AND ({MISSING}) IS NOT TRUE) AS problems,
                   count(*) FILTER (WHERE {MISSING}) AS missing,
                   count(*) FILTER (WHERE status='pending') AS pending,
                   count(*) FILTER (WHERE status='pending' AND kind IN ('election','constituency','list')) AS lists_left,
                   coalesce(sum(pg_column_size(body_gz)),0) AS raw_bytes
            FROM pages GROUP BY section),
        c AS (SELECT election_slug, count(*) AS n FROM candidates GROUP BY 1),
        k AS (SELECT election_slug, count(*) AS n FROM constituencies GROUP BY 1)
        SELECT s.key, s.title, s.group_name, s.state, s.year, s.status, s.note, s.held,
               coalesce(p.parsed,0) AS parsed, coalesce(p.problems,0) AS problems, coalesce(p.pending,0) AS pending,
               coalesce(p.missing,0) AS missing, coalesce(p.raw_bytes,0)::bigint AS raw_bytes,
               CASE WHEN s.status='queued' OR s.held THEN row_number() OVER (
                    PARTITION BY s.status ORDER BY s.queued_at, s.year DESC NULLS LAST, s.key) END AS queue_position,
               CASE WHEN coalesce(p.lists_left,0) > 0
                    THEN greatest(p.queued, 1 + coalesce(k.n,0) + coalesce(e.candidates_reported,0))
                    ELSE coalesce(p.queued,0) END AS total,
               e.candidates_reported AS site_candidates, coalesce(c.n,0) AS candidates
        FROM sections s LEFT JOIN p ON p.section=s.key LEFT JOIN elections e ON e.slug=s.key
             LEFT JOIN c ON c.election_slug=s.key LEFT JOIN k ON k.election_slug=s.key
        ORDER BY s.state NULLS FIRST, s.year DESC NULLS LAST, s.key""")
    names = [d.name for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def detail(conn, key: str) -> dict | None:
    """What a section holds so far, and which pages went wrong."""
    row = conn.execute("""
        SELECT s.finished_at, (SELECT max(fetched_at) FROM pages WHERE section=s.key) AS last_page_at,
               count(c.candidate_id) AS candidates, count(*) FILTER (WHERE c.is_winner) AS winners,
               count(DISTINCT c.constituency_id) AS constituencies,
               count(*) FILTER (WHERE c.assets_match IS NOT NULL) AS assets_checked,
               count(*) FILTER (WHERE c.assets_match IS FALSE) AS assets_differ
        FROM sections s LEFT JOIN candidates c ON c.election_slug=s.key WHERE s.key=%s GROUP BY s.key""", (key,))
    names = [d.name for d in row.description]
    found = row.fetchone()
    if found is None:
        return None
    problems = conn.execute(f"""
        SELECT kind, count(*), (array_agg(url ORDER BY url))[1:50] FROM (
            SELECT url, CASE WHEN {MISSING} THEN 'missing' WHEN status='failed' THEN 'download' ELSE 'unreadable' END AS kind
            FROM pages WHERE section=%s AND status IN ('failed','fetched')) x
        GROUP BY kind ORDER BY kind""", (key,)).fetchall()
    return {**dict(zip(names, found)), "problems": [{"kind": k, "count": n, "urls": u} for k, n, u in problems]}
