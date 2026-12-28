import socket

import pytest
from fastapi.testclient import TestClient
from myneta.config import Settings
from myneta.crawler.manager import Manager
from myneta.storage import queue
from myneta.ui import server
from myneta.ui.server import create_app


@pytest.fixture
def client(conn, dsn):
    with TestClient(create_app(Manager(Settings(dsn))), base_url="http://127.0.0.1") as c:
        yield c


def test_state_and_page(client):
    assert "MyNeta crawler" in client.get("/").text and client.get("/static/js/main.js").status_code == 200
    assert client.get("/static/js/main.js").headers["content-type"].startswith("text/javascript")
    state = client.get("/api/state").json()
    assert {"discovery", "expenses", "party", "bonds"} <= {s["key"] for s in state["sections"]}


def test_other_websites_cannot_control_it(client):
    body = {"action": "pause", "keys": ["bonds"]}
    assert client.post("/api/action", json=body).status_code == 403
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 400
    ok = {"X-MyNeta": "1"}
    assert client.post("/api/action", json=body, headers=ok).json() == {"changed": 0}
    assert client.post("/api/action", json={"action": "close", "keys": ["x"]}, headers=ok).status_code == 422
    assert client.post("/api/action", json={"action": "pause"}, headers=ok).status_code == 422
    assert client.post("/api/action", json={"action": "pause_all"}, headers=ok).json() == {"changed": 0}


def test_details_separate_missing_pages_from_real_problems(client, conn):
    urls = [f"https://www.myneta.info/expense/{i}" for i in range(4)]
    queue.enqueue(conn, "table", urls, "expenses")
    queue.mark(conn, urls[0], "failed", "site returned its Page Not Found body")
    queue.mark_fetch_failed(conn, urls[1], 404, "HTTPStatusError", permanent=True)
    queue.mark_fetch_failed(conn, urls[2], None, "ReadTimeout", permanent=True)
    queue.mark(conn, urls[3], "fetched", "parse: ValueError")
    conn.commit()
    found = {p["kind"]: p["count"] for p in client.get("/api/sections/expenses").json()["problems"]}
    assert found == {"missing": 2, "download": 1, "unreadable": 1}
    row = next(s for s in client.get("/api/state").json()["sections"] if s["key"] == "expenses")
    assert (row["problems"], row["missing"]) == (2, 2)
    assert queue.retry_problems(conn, "expenses") == 2
    assert queue.retry_problems(conn, "expenses", missing=True) == 2
    assert client.get("/api/sections/nothing").status_code == 404


def test_opening_it_twice_only_opens_the_page(monkeypatch):
    """A second copy used to pause everything the first one had waiting."""
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    monkeypatch.setattr(server, "Manager", lambda s: pytest.fail("a second crawler was started"))
    monkeypatch.setattr(server, "already_running", lambda port: True)
    assert server.serve(Settings("unused")) == 0 and opened == ["http://127.0.0.1:8000"]


def test_another_program_on_the_port_is_reported(monkeypatch, capsys):
    monkeypatch.setattr(server, "Manager", lambda s: pytest.fail("a crawler was started"))
    with socket.create_server(("127.0.0.1", 0)) as busy:
        monkeypatch.setattr(server, "already_running", lambda port: False)
        assert server.serve(Settings("unused", ui_port=busy.getsockname()[1])) == 1
    assert "UI_PORT" in capsys.readouterr().out
