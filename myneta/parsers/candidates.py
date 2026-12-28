"""A candidate's affidavit page."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from .html import (PageMissing, clean, declared_amount, links, money, money_text, query_int, rows_of, squash,
                   strip_tags, text_of, to_int, tree)


def parse_candidate(html: str, page_url: str) -> dict:
    html, hidden = clean(html)
    doc = tree(html)
    heading = next((h for h in doc.css("div.w3-sand h2") if text_of(h)), None)
    if heading is None:
        raise PageMissing("no candidate name on the page")
    title = text_of(heading)
    out: dict = {
        "candidate_id": query_int(page_url, "candidate_id"),
        "name": squash(title.replace("(Winner)", "")),
        "is_winner": "(Winner)" in title,
        "constituency_id": None, "constituency": None, "state": None, "person_group_id": None,
        "source_url": page_url,
    }
    for url, label, _ in links(doc, page_url):
        if "show_candidates" in url and out["constituency_id"] is None:
            out["constituency_id"], out["constituency"] = query_int(url, "constituency_id"), label
        elif "show_constituencies" in url and out["state"] is None:
            out["state"] = label
        elif "compare_profile.php" in url:
            out["person_group_id"] = parse_qs(urlsplit(url).query).get("group_id", [None])[0]

    labels = {strip_tags(k).rstrip(" :").lower(): strip_tags(v)
              for k, v in re.findall(r"<b>([^<]{3,40}:\s*)</b>(.*?)(?=<b>|</div>|</p>|<br)", html, re.S | re.I)}
    out["party"] = labels.get("party") or None
    out["age"] = to_int(labels.get("age", ""))
    out["relative_name"] = labels.get("s/o|d/o|w/o") or None
    out["voter_enrolment"] = labels.get("name enrolled as voter in") or None
    out["self_profession"] = labels.get("self profession") or None
    out["spouse_profession"] = labels.get("spouse profession") or None

    photo = doc.css_first("img[alt='profile image']")
    out["photo_url"] = photo.attributes.get("src") if photo is not None else None

    m = re.search(r"Number of Criminal Cases:\s*(?:<[^>]+>\s*)*(\d+)", html, re.I)
    out["criminal_cases"] = int(m[1]) if m else (0 if re.search(r"No criminal cases", html, re.I) else None)

    m = re.search(r"Educational Details\s*</h3>\s*<hr\s*/?>(.*?)</div>", html, re.S | re.I)
    edu = re.split(r"<br\s*/?>", m[1], maxsplit=1, flags=re.I) if m else []
    out["education_category"] = squash(strip_tags(edu[0]).removeprefix("Category:")) or None if edu else None
    out["education_detail"] = strip_tags(edu[1]) or None if len(edu) > 1 else None

    for field in ("total_assets", "liabilities"):
        out[field], out[f"{field}_status"] = None, "blank"
    for table in doc.css("table"):
        for cells in rows_of(table):
            if len(cells) == 2 and (key := text_of(cells[0]).lower()) in ("assets:", "liabilities:"):
                field = "total_assets" if key == "assets:" else "liabilities"
                out[field], out[f"{field}_status"] = money(cells[1])

    out["readability"] = {squash(k): strip_tags(v) for k, v in
                          re.findall(r"Data Readability Report of ([^:<]+?)\s*:\s*</b>([^<]*)", html, re.I)}
    out["declarations"] = []
    for section in ("movable_assets", "immovable_assets", "liabilities"):
        out["declarations"] += parse_declarations(doc.css_first(f"table#{section}"), section)
    has_movable = doc.css_first("table#movable_assets") is not None
    out["movable_assets_status"] = "value" if has_movable else ("hidden" if hidden else "blank")
    out["assets_match"] = assets_match(out)
    out["hidden_blocks"] = hidden
    out["income_tax_returns"] = parse_income_tax(doc.css_first("table#income_tax"))
    out["criminal_case_rows"] = parse_cases(doc)
    out["charge_summary"] = [
        {"charge_count": int(n), "description": strip_tags(d)}
        for n, d in re.findall(r"w3-badge[^>]*>\s*(\d+)\s*</span>(.*?)(?=<br|<li|</ul|</li)", html, re.S | re.I)]
    out["facts"] = []
    for section, tid in (("profession", "profession"), ("income_source", "incomesource"),
                         ("contracts", "contractdetails")):
        outer = doc.css_first(f"table#{tid}")
        for table in (outer.css("table") if outer is not None else []):
            for cells in rows_of(table):
                if len(cells) == 2 and cells[1].css_first("table") is None:
                    out["facts"].append({"section": section, "label": text_of(cells[0]), "value": text_of(cells[1])})
    out["other_elections"] = parse_other_elections(doc)
    return out


def assets_match(candidate: dict) -> bool | None:
    """Did we read every asset row, and do the tables explain the page's headline figure? None if we can't tell.

    Newer pages give two totals per table: the one the candidate declared, and one the site calculated from the
    rows. They often differ, because candidates add up wrongly. The headline uses the declared one, or the
    calculated one where nothing was declared.
    """
    if candidate["total_assets_status"] not in ("value", "nil"):
        return None
    headline = 0
    for section in ("movable_assets", "immovable_assets"):
        items = 0
        declared = calculated = None
        for d in candidate["declarations"]:
            if d["section"] != section or d["owner"] != "total":
                continue
            label = d["description"].lower()
            if label.startswith(("gross total", "total current market value")):
                declared = d
            elif label.startswith("totals"):
                calculated = d
            elif "not counted in total" not in label:           # older pages list insurance this way
                items += d["amount"] or 0
        if calculated is None or calculated["amount_status"] not in ("value", "nil"):
            return None
        if abs(items - (calculated["amount"] or 0)) > 1:
            return False
        headline += (declared and declared["amount"]) or calculated["amount"] or 0
    return abs(headline - (candidate["total_assets"] or 0)) <= 1


def parse_declarations(table, section: str) -> list[dict]:
    if table is None:
        return []
    rows = rows_of(table)
    owners = [text_of(c).lower() for c in rows[0][2:]] + ["total"] if rows else []
    out = []
    for row_no, cells in enumerate(rows[1:], 1):
        first_value = max(1, len(cells) - len(owners))
        label_cells, values = cells[:first_value], cells[first_value:]
        labels = [text_of(c) for c in label_cells]
        for owner, cell in zip(owners[-len(values):] if values else [], values):
            amount, status = declared_amount(cell)
            detail = text_of(cell)
            simple = status in ("nil", "blank", "hidden") or cell.css_first(".desc") is None
            out.append({"section": section, "row_no": row_no, "owner": owner,
                        "serial": labels[0] if len(labels) > 1 else None, "description": labels[-1],
                        "amount": amount, "amount_status": status,
                        "detail": None if simple and status != "unparsed" else detail})
    return out


def parse_income_tax(table) -> list[dict]:
    out = []
    for cells in (rows_of(table)[1:] if table is not None else []):
        if len(cells) < 4:
            continue
        relation, pan = text_of(cells[0]), text_of(cells[1])
        if "image_v2.php" in cells[3].html or cells[3].css_first(".site-hidden") is not None:
            entries = [(text_of(cells[2]), None, "hidden")]
        else:
            entries = []
            for part in re.split(r"<br\s*/?>", cells[3].html):
                year, _, value = strip_tags(part).partition("**")
                if value:
                    entries.append((squash(year), *money_text(squash(value))))
        entries = [e for e in entries if e[0] and e[0].lower() != "none"]       # the site's empty filler rows
        for i, (year, income, status) in enumerate(entries or [(None, None, "blank")], 1):
            out.append({"relation": relation, "row_no": i, "pan_given": pan or None, "financial_year": year,
                        "income": income, "income_status": status})
    return out


CASE_COLUMNS = (("fir no", "fir_no"), ("case no", "case_no"), ("court", "court"), ("ipc", "ipc_sections"),
                ("other details", "other_acts"), ("date on which charges", "charges_framed_on"),
                ("charges framed", "charges_framed"), ("date on which convicted", "convicted_on"),
                ("punishment", "punishment"), ("appeal filed", "appeal_filed"),
                ("details and present status", "appeal_status"))


def parse_cases(doc) -> list[dict]:
    out, counts = [], {"pending": 0, "convicted": 0}
    for table in doc.css("table#cases"):
        rows = rows_of(table)
        if not rows:
            continue
        header = [text_of(c).lower() for c in rows[0]]
        columns = [next((col for key, col in CASE_COLUMNS if h.startswith(key)), None) for h in header]
        status = "convicted" if any("punishment" in h or "convicted" in h for h in header) else "pending"
        for cells in rows[1:]:
            if len(cells) < 4:                       # "No Cases" filler
                continue
            counts[status] += 1
            row = {col: text_of(c) or None for col, c in zip(columns, cells) if col}
            out.append({"status": status, "row_no": counts[status], **row})
    return out


def parse_other_elections(doc) -> list[dict]:
    for table in doc.css("table"):
        rows = rows_of(table)
        if rows and text_of(rows[0][0]).lower().startswith("other elections"):
            out = []
            for cells in rows[1:]:
                if len(cells) != 3 or text_of(cells[0]).lower().startswith("declaration in"):
                    continue
                assets, status = money(cells[1])
                out.append({"election_name": text_of(cells[0]), "assets": assets, "assets_status": status,
                            "cases": to_int(text_of(cells[2]))})
            return out
    return []
