from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.config import get_settings
from app.db import make_engine, reset_db_caches
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_TOKEN = "123456:TEST-TOKEN"
TEST_MINIAPP_URL = "https://planner.example.com/app"


def alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test starts from known env vars and fresh caches."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("MINIAPP_URL", TEST_MINIAPP_URL)
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("ML_PRELOAD", "0")
    monkeypatch.setenv("SCHEDULER_ON", "0")  # scheduler jobs are tested by calling them directly  # tests that need real models load them themselves
    get_settings.cache_clear()
    reset_db_caches()
    yield
    get_settings.cache_clear()
    reset_db_caches()


@pytest.fixture()
def db_url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture()
def engine(db_url: str) -> Iterator[Engine]:
    command.upgrade(alembic_config(db_url), "head")
    eng = make_engine(db_url)
    yield eng
    eng.dispose()


@pytest.fixture()
def client(engine: Engine, db_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        yield c


def init_data_for(telegram_id: int, first_name: str = "Student", auth_date: int | None = None) -> str:
    import json
    import time

    from app.auth import sign_init_data

    fields = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAH-test",
        "signature": "test-signature",
        "user": json.dumps({"id": telegram_id, "first_name": first_name}, separators=(",", ":")),
    }
    return sign_init_data(fields, TEST_TOKEN)


def headers_for(telegram_id: int, first_name: str = "Student") -> dict[str, str]:
    return {"Authorization": f"tma {init_data_for(telegram_id, first_name)}"}


@pytest.fixture()
def me() -> dict[str, str]:
    """Auth headers for the main test student."""
    return headers_for(1001, "Dara")


@pytest.fixture()
def other() -> dict[str, str]:
    """Auth headers for a second student, to check isolation."""
    return headers_for(2002, "Sokha")
