"""Election index pages and constituency candidate lists."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlsplit

from .html import clean, links, normalise_url, query_int, text_of, to_int, tree


def parse_election(html: str, page_url: str) -> dict:
    html, _ = clean(html)
    doc = tree(html)
    crumb = doc.css_first("div.w3-light-gray b")
    name = text_of(crumb)
    year = re.search(r"(?:19|20)\d\d", name) or re.search(r"(?:19|20)\d\d", urlsplit(page_url).path)

    def reported(action: str) -> int | None:
        for a in doc.css("a[href]"):
            if f"subAction={action}&" in (a.attributes.get("href") or ""):
                return to_int(text_of(a).split("(")[0])
        return None

    m = re.search(r"constituencies analyzed\s*</th>\s*<th>\s*(\d+)", html, re.I)
    constituencies = {}
    for block in doc.css("div.w3-dropdown-click"):
        button = block.css_first("button")
        for a in block.css("a[href]"):
            url = normalise_url(a.attributes["href"] or "", page_url)
            cid = query_int(url, "constituency_id") if url else None
            if cid is None or "show_candidates" not in url:
                continue
            constituencies[cid] = {"constituency_id": cid, "name": text_of(a), "state": text_of(button) or None,
                                   "polling_date": polling_date(a.attributes.get("title")), "url": url}
    for url, label, _ in links(doc, page_url):       # any link outside the usual state menus
        cid = query_int(url, "constituency_id")
        if cid is not None and "show_candidates" in url and cid not in constituencies:
            constituencies[cid] = {"constituency_id": cid, "name": label, "state": None,
                                   "polling_date": None, "url": url}
    return {"name": name or None, "year": int(year[0]) if year else None,
            "constituencies_reported": int(m[1]) if m else None,
            "candidates_reported": reported("candidates_analyzed"),
            "winners_reported": reported("winner_analyzed"),
            "constituencies": list(constituencies.values()),
            "candidate_urls": candidate_links(doc, page_url),
            # Rajya Sabha keeps former members and losing candidates on their own lists
            "list_urls": sorted({u for u, _, _ in links(doc, page_url)
                                 if re.search(r"action=(ex_members|lost_election)\b", u)})}


def polling_date(title: str | None):
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})", title or "")
    if not m:
        return None
    try:
        return datetime(int(m[3]), int(m[2]), int(m[1])).date()
    except ValueError:
        return None


def candidate_links(doc, page_url: str) -> list[str]:
    return sorted({u for u, _, _ in links(doc, page_url)
                   if "candidate.php" in u and query_int(u, "candidate_id") is not None})


def parse_constituency(html: str, page_url: str) -> dict:
    html, hidden = clean(html)
    urls = candidate_links(tree(html), page_url)
    return {"constituency_id": query_int(page_url, "constituency_id"), "candidate_urls": urls,
            "listed_rows": len(urls), "hidden_rows": hidden}
