"""Settings from .env. Nothing else in the project reads environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
MAX_WORKERS = 2          # the site stalls at three connections


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str
    workers: int = 2
    delay_seconds: float = 1.0
    log_level: str = "INFO"
    log_dir: Path = ROOT / "logs"
    ui_port: int = 8000
    min_free_gb: float = 3.0      # the crawl pauses below this, because a full disk can stop Postgres


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "")
    if not url or "YOUR_PASSWORD" in url:
        raise ConfigError("DATABASE_URL is not set. Copy .env.example to .env and fill in your Postgres password.")
    try:
        return Settings(
            database_url=url,
            workers=min(MAX_WORKERS, max(1, int(os.environ.get("WORKERS", 2)))),
            delay_seconds=max(0.5, float(os.environ.get("DELAY_SECONDS", 1))),
            log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
            ui_port=int(os.environ.get("UI_PORT", 8000)),
            min_free_gb=float(os.environ.get("MIN_FREE_GB", 3)))
    except ValueError as e:
        raise ConfigError(f"A number in .env is not valid: {e}") from e
