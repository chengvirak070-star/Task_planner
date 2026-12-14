"""Reads settings from environment variables (and a local .env file in dev)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def normalize_db_url(url: str) -> str:
    """Supabase gives postgres:// or postgresql://; SQLAlchemy needs the psycopg driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def resolve_repo_path(value: str) -> str:
    """Relative paths in env vars are relative to the repo root, wherever the process runs."""
    path = Path(value)
    return str(path if path.is_absolute() else REPO_ROOT / path)


def origin_of(url: str) -> str | None:
    """'https://x.app/planner?a=1' -> 'https://x.app' (what browsers send as Origin)."""
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    miniapp_url: str
    supabase_url: str
    supabase_service_key: str
    database_url: str  # empty when not configured; see require_database_url()
    detect_weights: str
    trocr_model: str
    default_tz: str
    trocr_url: str = ""  # handwriting service (handwriting_service/); empty = not used
    handwriting_token: str = ""
    trocr_local: bool = False  # dev only: run TrOCR inside the backend process

    def require_database_url(self) -> str:
        if not self.database_url:
            raise RuntimeError(
                "DATABASE_URL is not set. Use your Supabase Postgres URL, "
                "or sqlite:///./dev.db for local development."
            )
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(REPO_ROOT / ".env")
    env = os.environ.get
    return Settings(
        telegram_bot_token=env("TELEGRAM_BOT_TOKEN", ""),
        miniapp_url=env("MINIAPP_URL", ""),
        supabase_url=env("SUPABASE_URL", ""),
        supabase_service_key=env("SUPABASE_SERVICE_KEY", ""),
        database_url=normalize_db_url(env("DATABASE_URL", "")),
        detect_weights=resolve_repo_path(env("DETECT_WEIGHTS", "backend/weights/detect.pt")),
        trocr_model=env("TROCR_MODEL", "microsoft/trocr-base-handwritten"),
        default_tz=env("DEFAULT_TZ", "Asia/Phnom_Penh"),
        trocr_url=env("TROCR_URL", "").rstrip("/"),
        handwriting_token=env("HANDWRITING_TOKEN", ""),
        trocr_local=env("TROCR_LOCAL", "0") == "1",
    )
