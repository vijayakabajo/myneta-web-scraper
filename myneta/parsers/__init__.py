"""Turn MyNeta HTML into plain dicts. No network or database access in this package."""
from .candidates import parse_candidate
from .elections import parse_constituency, parse_election
from .html import BASE, PageMissing, money_text, normalise_url, query_int
from .links import parse_links_page
from .tables import parse_bonds, parse_tables

__all__ = ["BASE", "PageMissing", "money_text", "normalise_url", "parse_bonds", "parse_candidate",
           "parse_constituency", "parse_election", "parse_links_page", "parse_tables", "query_int"]
