"""Electoral bonds, and a generic reader for party finance, expense and minister tables."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from .html import BASE, clean, links, money, rows_of, text_of, tree

FOOTER = re.compile(r"DONATE NOW|Share On:|Download App")


def parse_bonds(html: str, page_url: str) -> dict:
    """A ranked list of parties or donors, or one party's page listing everyone who gave to it."""
    html, _ = clean(html)
    doc = tree(html)
    party = parse_qs(urlsplit(page_url).query).get("party", [None])[0]
    rows, total = [], None
    for table in doc.css("table"):
        for cells in rows_of(table):
            if len(cells) == 3 and text_of(cells[0]).isdigit():
                amount, status = money(cells[2])
                rows.append({"rank": int(text_of(cells[0])), "name": text_of(cells[1]).rstrip(" *"),
                             "amount": amount, "amount_status": status})
            elif len(cells) == 2 and text_of(cells[0]).lower() == "total":
                total = money(cells[1])[0]
    follow = sorted({u for u, _, _ in links(doc, page_url)
                     if re.search(r"/electoral_bonds/(party\.php\?party=.|\w+_highest_to_lowest\.php\?page=\d+$)", u)})
    return {"side": "donor" if "donor" in page_url else "party", "party": party, "rows": rows, "total": total,
            "links": follow}


def parse_tables(html: str, page_url: str) -> dict:
    """Every innermost table on a page, cell by cell, plus links worth following."""
    html, hidden = clean(html)
    doc = tree(html)
    rows = []
    tables = [t for t in doc.css("table") if len(t.css("table")) <= 1]      # css() includes the table itself
    for table_no, table in enumerate(tables, 1):
        for row_no, cells in enumerate(rows_of(table), 1):
            texts = [text_of(c) for c in cells]
            if any(texts) and not FOOTER.match(texts[0]):
                rows.append({"table_no": table_no, "row_no": row_no, "cells": texts})
    follow = sorted({u for u in (page_to_follow(u) for u, _, _ in links(doc, page_url)) if u})
    return {"rows": rows, "links": follow, "hidden_blocks": hidden}


def page_to_follow(url: str) -> str | None:
    """The one address for a party or expense page, or None for sorted, filtered and duplicate views."""
    if re.search(r"/party/unrecognized[^?]*\.php$", url) or re.search(r"/expense\.php\?candidate_id=\d+$", url):
        return url
    if "/party/index.php?" not in url:
        return None
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}      # drops empty values such as page=
    if set(q) - {"action", "year", "id", "page"} or "id" not in q:
        return None
    base = f"{BASE}party/index.php?action={q.get('action')}"
    if q.get("action") == "summary":
        return f"{base}&id={q['id']}"
    if q.get("action") in ("itr", "donation") and "year" in q:
        page = f"&page={q['page']}" if q.get("page", "1") != "1" else ""
        return f"{base}&year={q['year']}&id={q['id']}{page}"
    return None
