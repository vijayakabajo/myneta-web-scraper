"""Write parsed pages to Postgres. Loading the same page twice leaves the same rows."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from psycopg import sql
from psycopg.types.json import Jsonb

from .. import parsers
from . import sections
from .queue import enqueue, slug_of

CANDIDATE_COLUMNS = (
    "candidate_id", "constituency_id", "name", "constituency", "state", "party", "is_winner", "age", "relative_name",
    "voter_enrolment", "self_profession", "spouse_profession", "education_category", "education_detail",
    "criminal_cases", "total_assets", "total_assets_status", "liabilities", "liabilities_status",
    "movable_assets_status", "assets_match", "person_group_id", "photo_url", "source_url")
CHILD_TABLES = {"criminal_cases": "criminal_case_rows", "charge_summary": "charge_summary",
                "declarations": "declarations", "income_tax_returns": "income_tax_returns",
                "candidate_facts": "facts", "other_elections": "other_elections"}


def load_page(conn, url: str, kind: str, section: str, html: str) -> int:
    """Parse one page, store its rows and queue the pages it links to. Returns how many blocks stayed hidden."""
    if kind in ("home", "state"):
        return _load_links(conn, url, kind, html)
    if kind == "election":
        return _load_election(conn, url, section, html)
    if kind in ("constituency", "list"):
        return _load_list(conn, url, kind, section, html)
    if kind == "candidate":
        return _load_candidate(conn, slug_of(url), parsers.parse_candidate(html, url))
    if kind == "bonds":
        return _load_bonds(conn, url, section, html)
    if kind == "table":
        return _load_tables(conn, url, section, html)
    raise ValueError(f"unknown page kind {kind}")


def _load_links(conn, url: str, kind: str, html: str) -> int:
    found = parsers.parse_links_page(html, url)
    state = parse_qs(urlsplit(url).query).get("state", [None])[0] if kind == "state" else None
    for election in found["election"]:
        slug = slug_of(election)
        sections.register_election(conn, slug, state)
        enqueue(conn, "election", [election], slug)
    enqueue(conn, "state", found["state"], "discovery")
    enqueue(conn, "table", found["table"], "expenses")
    return 0


def _load_election(conn, url: str, section: str, html: str) -> int:
    slug, e = slug_of(url), parsers.parse_election(html, url)
    _upsert(conn, "elections", ("slug",), {"slug": slug, **{k: e[k] for k in (
        "name", "year", "constituencies_reported", "candidates_reported", "winners_reported")}})
    if e["name"]:
        sections.set_title(conn, section, e["name"])
    for c in e["constituencies"]:
        _upsert(conn, "constituencies", ("election_slug", "constituency_id"),
                {"election_slug": slug, **{k: c[k] for k in ("constituency_id", "name", "state", "polling_date")}})
    enqueue(conn, "constituency", [c["url"] for c in e["constituencies"]], section)
    enqueue(conn, "list", e["list_urls"], section)
    enqueue(conn, "candidate", e["candidate_urls"], section)
    return 0


def _load_list(conn, url: str, kind: str, section: str, html: str) -> int:
    c = parsers.parse_constituency(html, url)
    if kind == "constituency":
        slug = slug_of(url)
        _ensure_election(conn, slug)
        _upsert(conn, "constituencies", ("election_slug", "constituency_id"),
                {"election_slug": slug, **{k: c[k] for k in ("constituency_id", "listed_rows", "hidden_rows")}})
    enqueue(conn, "candidate", c["candidate_urls"], section)
    return c["hidden_rows"]


def _load_bonds(conn, url: str, section: str, html: str) -> int:
    b = parsers.parse_bonds(html, url)
    if not b["rows"]:
        raise ValueError("no bond rows found")
    if b["party"]:
        if b["total"] is not None and sum(r["amount"] or 0 for r in b["rows"]) != b["total"]:
            raise ValueError("donations do not add up to the page's total")
        conn.execute("DELETE FROM bond_donations WHERE party=%s", (b["party"],))
        _insert_many(conn, "bond_donations", [
            {"party": b["party"], "donor": r["name"], **{k: r[k] for k in ("rank", "amount", "amount_status")}}
            for r in b["rows"]])
    else:
        for r in b["rows"]:
            _upsert(conn, "electoral_bonds", ("side", "rank"), {"side": b["side"], **r})
    enqueue(conn, "bonds", b["links"], section)
    return 0


def _load_tables(conn, url: str, section: str, html: str) -> int:
    t = parsers.parse_tables(html, url)
    conn.execute("DELETE FROM table_rows WHERE url=%s", (url,))
    _insert_many(conn, "table_rows", [{"url": url, **r, "cells": Jsonb(r["cells"])} for r in t["rows"]])
    enqueue(conn, "table", t["links"], section)
    return t["hidden_blocks"]


def _load_candidate(conn, slug: str, c: dict) -> int:
    _ensure_election(conn, slug)
    key = {"election_slug": slug, "candidate_id": c["candidate_id"]}
    _upsert(conn, "candidates", ("election_slug", "candidate_id"),
            {"election_slug": slug, **{k: c[k] for k in CANDIDATE_COLUMNS}, "readability": Jsonb(c["readability"])})
    for table, field in CHILD_TABLES.items():
        conn.execute(sql.SQL("DELETE FROM {} WHERE election_slug=%s AND candidate_id=%s").format(sql.Identifier(table)),
                     tuple(key.values()))
        rows = [{**key, **r} for r in c[field] if not _is_plain_nil(r)]
        for i, r in enumerate(rows, 1):
            r.setdefault("row_no", i)
        _insert_many(conn, table, rows)
    return c["hidden_blocks"]


def _is_plain_nil(row: dict) -> bool:
    """A family member's "Nil" for one item: nine cells in ten. The item's total row is always kept."""
    return row.get("amount_status") == "nil" and row.get("owner") != "total"


def _ensure_election(conn, slug: str) -> None:
    conn.execute("INSERT INTO elections (slug) VALUES (%s) ON CONFLICT DO NOTHING", (slug,))


def _upsert(conn, table: str, keys: tuple, row: dict) -> None:
    updates = [c for c in row if c not in keys]
    conn.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT ({}) DO UPDATE SET {}").format(
        sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, row)),
        sql.SQL(",").join(sql.Placeholder() * len(row)), sql.SQL(",").join(map(sql.Identifier, keys)),
        sql.SQL(",").join(sql.SQL("{0}=EXCLUDED.{0}").format(sql.Identifier(c)) for c in updates)),
        list(row.values()))


def _insert_many(conn, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    columns = sorted({c for r in rows for c in r})
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)),
        sql.SQL(",").join(sql.Placeholder() * len(columns)))
    with conn.cursor() as cur:
        cur.executemany(query, [[r.get(c) for c in columns] for r in rows])
