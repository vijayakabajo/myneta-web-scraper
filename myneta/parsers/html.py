"""Shared helpers for reading MyNeta HTML: cleaning, tables, amounts and links."""
from __future__ import annotations

import re
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

BASE = "https://www.myneta.info/"
HIDDEN_SCRIPT = re.compile(r"<script>\s*var _0x.*?</script>", re.S | re.I)
SCRIPT_STYLE = re.compile(r"<(script|style)\b.*?</\1>", re.S | re.I)
# An amount is always followed by a small brown "58 Lacs+" hint in asset and liability cells.
# The site may mark the amount: "3,000*(Bad Scan)" or "0*(Value Not Given)".
CELL_AMOUNT = re.compile(
    r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)(?:\*\s*\(([^)]*)\))?(?:\s|</b>|</span>)*<span[^>]*color:\s*brown", re.I)
RS_AMOUNT = re.compile(r"Rs\.?\s*(\d[\d,]*(?:\.\d+)?)", re.I)
BARE_AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?")


class PageMissing(Exception):
    """The site answered 200 but with its 'Page Not Found' body."""



def clean(html: str) -> tuple[str, int]:
    """Drop scripts and styles. Returns the html and how many data blocks the site hid in scripts."""
    html, hidden = HIDDEN_SCRIPT.subn("<i class='site-hidden'></i>", html)
    html = SCRIPT_STYLE.sub("", html)
    return html.replace("\xa0", " ").replace("&nbsp;", " "), hidden


def tree(html: str) -> LexborHTMLParser:
    if "Page Not Found!!" in html:
        raise PageMissing("site returned its Page Not Found body")
    return LexborHTMLParser(html)


def squash(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()


def text_of(node) -> str:
    return squash(node.text(separator=" ")) if node is not None else ""


def strip_tags(fragment: str) -> str:
    return squash(unescape(re.sub(r"<[^>]+>", " ", fragment)))


def number(raw: str) -> Decimal:
    return Decimal(raw.replace(",", ""))


def to_int(text: str) -> int | None:
    m = re.search(r"\d+", (text or "").replace(",", ""))
    return int(m[0]) if m else None


def money(node) -> tuple[Decimal | None, str]:
    """(amount, status) for a single-figure cell such as 'Rs 3,09,16,833 ~3 Crore+'."""
    if node is None:
        return None, "blank"
    if "image_v2.php" in (node.html or "") or node.css_first(".site-hidden") is not None:
        return None, "hidden"
    return money_text(text_of(node))


def money_text(text: str) -> tuple[Decimal | None, str]:
    m = RS_AMOUNT.search(text)
    if m:
        return number(m[1]), "value"
    if not text:
        return None, "blank"
    if text.lower() == "nil":
        return None, "nil"
    if BARE_AMOUNT.fullmatch(text):
        return number(text), "value"
    return None, "unparsed"


def declared_amount(node) -> tuple[Decimal | None, str]:
    """(amount, status) for an asset/liability cell, which can list several items; items are summed."""
    html = node.html or ""
    if "image_v2.php" in html or node.css_first(".site-hidden") is not None:
        return None, "hidden"
    found = CELL_AMOUNT.findall(html)
    if found:
        given = [(number(x), mark.lower()) for x, mark in found if "not given" not in mark.lower()]
        if not given:
            return None, "not_given"
        return sum((x for x, _ in given), Decimal(0)), "bad_scan" if any("scan" in m for _, m in given) else "value"
    return money_text(text_of(node))


def normalise_url(href: str, page_url: str) -> str | None:
    """Absolute https://www.myneta.info URL, or None for other sites and pages robots.txt disallows."""
    href = unescape(href.strip())
    if href.lower().startswith(("javascript:", "mailto:", "#")):
        return None
    parts = urlsplit(urljoin(page_url, href))
    if parts.hostname not in ("myneta.info", "www.myneta.info"):
        return None
    if re.search(r"(?:print|printer)=true", parts.query, re.I):
        return None
    path = quote(re.sub(r"/{2,}", "/", parts.path) or "/", safe="/%")
    query = quote(parts.query, safe="=&%+")
    return BASE.rstrip("/") + path + (f"?{query}" if query else "")


def query_int(url: str, key: str) -> int | None:
    values = parse_qs(urlsplit(url).query).get(key)
    return to_int(values[0]) if values else None


def links(doc, page_url: str) -> list[tuple[str, str, object]]:
    out = []
    for a in doc.css("a[href]"):
        url = normalise_url(a.attributes.get("href") or "", page_url)
        if url:
            out.append((url, text_of(a), a))
    return out


def rows_of(table) -> list[list]:
    """Rows of a table as cell nodes, without rows belonging to nested tables."""
    out = []
    for tr in table.css("tr"):
        parent = tr.parent
        while parent is not None and parent.tag != "table":
            parent = parent.parent
        if parent is None or parent.mem_id != table.mem_id:
            continue
        cells, child = [], tr.child
        while child is not None:
            if child.tag in ("td", "th"):
                cells.append(child)
            child = child.next
        if cells:
            out.append(cells)
    return out
