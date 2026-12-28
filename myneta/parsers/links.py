"""Home and state pages: which elections and side pages the site has."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from .html import clean, links, normalise_url, tree

NOT_ELECTIONS = {"party", "electoral_bonds", "lib", "images_candidate", "images"}


def parse_links_page(html: str, page_url: str) -> dict:
    """Home and state pages: which elections, states and side pages they point to."""
    html, _ = clean(html)
    found: dict[str, set] = {"election": set(), "state": set(), "table": set(), "bonds": set()}
    raw = [normalise_url(u, page_url) for u in
           re.findall(r"""href\s*=\s*(?:"([^"]*state_assembly\.php[^"]*)")""", html, re.I)]
    raw += [normalise_url(u, page_url) for u in
            re.findall(r"""href\s*=\s*'([^']*state_assembly\.php[^']*)'""", html, re.I)]
    found["state"].update(u for u in raw if u)
    for url, _, _ in links(tree(html), page_url):
        path = urlsplit(url).path
        if "state_assembly.php" in path:
            found["state"].add(url)
        elif "electoral_bonds" in path and "highest_to_lowest" in path:
            found["bonds"].add(url)
        elif "showWinnersExpense" in url:
            found["table"].add(url)
        elif (m := re.fullmatch(r"/([A-Za-z_0-9]+)/", path)) and "?" not in url:
            if m[1].lower() not in NOT_ELECTIONS and not m[1].lower().endswith("_test"):
                found["election"].add(url)
    return {k: sorted(v) for k, v in found.items()}
