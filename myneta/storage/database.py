"""Connections and table creation."""
from __future__ import annotations

import shutil
from pathlib import Path

import psycopg

from ..parsers import BASE
from . import queue, sections

SCHEMA = Path(__file__).with_name("schema.sql")
BONDS = [BASE + "electoral_bonds/parties_highest_to_lowest.php", BASE + "electoral_bonds/donors_highest_to_lowest.php"]


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, connect_timeout=10)


def init_db(conn: psycopg.Connection) -> None:
    """Create or update the tables and queue the starting pages. Safe to run again."""
    conn.execute(SCHEMA.read_text(encoding="utf-8"))
    sections.create_fixed(conn)
    queue.enqueue(conn, "home", [BASE], "discovery")
    queue.enqueue(conn, "bonds", BONDS, "bonds")
    queue.enqueue(conn, "table", [BASE + "party"], "party")
    conn.execute("UPDATE pages SET section='discovery' WHERE section IS NULL AND kind IN ('home','state')")
    conn.commit()


def free_gb(conn: psycopg.Connection) -> float | None:
    """Free space on the disk Postgres uses, or None if it is on another machine or won't say."""
    if conn.info.host not in ("localhost", "127.0.0.1", "::1"):
        return None
    try:
        with conn.transaction():
            folder = conn.execute("SHOW data_directory").fetchone()[0]
        return shutil.disk_usage(folder).free / 1e9
    except (psycopg.errors.InsufficientPrivilege, OSError):
        return None
