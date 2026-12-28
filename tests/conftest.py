import os
from pathlib import Path

import pytest
from myneta.storage import database

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def dsn():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.skip("TEST_DATABASE_URL not set")
    return value


@pytest.fixture
def conn(dsn):
    """An empty database with our tables. Wipes it first, so it must be a throwaway."""
    with database.connect(dsn) as c:
        assert "test" in c.info.dbname, "refusing to wipe a database without 'test' in its name"
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        database.init_db(c)
        c.execute("DELETE FROM pages")
        c.commit()
        yield c


@pytest.fixture
def one(conn):
    def query(sql, *args):
        conn.rollback()
        return conn.execute(sql, args).fetchone()[0]
    return query
