"""Local web server. It listens on this PC only and has no login, so keep it that way."""
from __future__ import annotations

import logging
import mimetypes
import socket
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..config import Settings
from ..crawler.manager import Manager
from ..log import events, recent
from ..storage import database, sections

log = logging.getLogger("myneta.ui")
STATIC = Path(__file__).with_name("static")
APP_NAME = "myneta-crawler"
mimetypes.add_type("text/javascript", ".js")          # some Windows PCs call it text/plain, which browsers won't run


class Action(BaseModel):
    action: Literal["resume", "run_next", "run_now", "pause", "retry", "retry_missing", "delete_raw"]
    keys: list[str] = Field(min_length=1, max_length=1000)


class WholeCrawl(BaseModel):
    action: Literal["pause_all", "resume_all"]


class FreshFiles(StaticFiles):
    """The browser checks for a newer copy each time, so an update never needs a hard refresh."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(manager: Manager) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        manager.start()
        yield
        log.info("Closing: finishing the page in progress")
        manager.close()

    app = FastAPI(title="MyNeta crawler", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    # Both checks stop other websites open in the browser from controlling the crawler.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/ping")
    def ping():
        return {"app": APP_NAME}

    @app.get("/api/state")
    def state():
        return {**manager.snapshot(), "pages": list(recent)[-80:], "events": list(events)[-80:]}

    @app.get("/api/sections/{key}")
    def section(key: str):
        with database.connect(manager.settings.database_url) as conn:
            found = sections.detail(conn, key)
        if found is None:
            raise HTTPException(404, "No such section")
        return found

    @app.post("/api/action")
    def act(body: Action | WholeCrawl, x_myneta: str | None = Header(default=None)):
        if x_myneta != "1":
            raise HTTPException(403, "Missing X-MyNeta header")
        act = getattr(manager, body.action)
        return {"changed": act(body.keys) if isinstance(body, Action) else act()}

    app.mount("/static", FreshFiles(directory=STATIC), name="static")
    return app


def already_running(port: int) -> bool:
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/ping", timeout=5, trust_env=False)
        return r.json().get("app") == APP_NAME
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def port_is_free(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(("127.0.0.1", port)) != 0


def serve(settings: Settings, open_browser: bool = True) -> int:
    """Run the app, or just open its page if it is already running. A second copy would pause the first one's queue."""
    url = f"http://127.0.0.1:{settings.ui_port}"
    if already_running(settings.ui_port):
        print(f"The crawler is already running. Opening {url}")
        if open_browser:
            webbrowser.open(url)
        return 0
    if not port_is_free(settings.ui_port):
        print(f"Another program is using port {settings.ui_port}. Set a different UI_PORT in .env, then try again.")
        return 1
    log.info("UI at %s (Ctrl+C to close)", url)
    if open_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(create_app(Manager(settings)), host="127.0.0.1", port=settings.ui_port, log_level="warning")
    return 0
