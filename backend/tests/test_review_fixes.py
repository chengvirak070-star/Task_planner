"""Tests for the milestone 1 review fixes (items 1, 2, 4, 6, 7, 8)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT, get_settings, origin_of, resolve_repo_path
from app.crud import get_or_create_user, insert_or_fetch_user
from app.db import postgres_connect_args
from app.main import create_app
from app.models import User
from tests.conftest import TEST_MINIAPP_URL


# 1: no silent SQLite fallback
def test_startup_fails_without_database_url() -> None:
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        with TestClient(create_app()):
            pass


# 8: health reports an unreachable database instead of crashing
def test_health_reports_unreachable_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'missing' / 'x.db').as_posix()}")
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        resp = c.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "error"}


# 2: Supabase pooler compatibility
def test_psycopg_disables_prepared_statements() -> None:
    assert postgres_connect_args("postgresql+psycopg://u:p@h:6543/db") == {"prepare_threshold": None}
    assert postgres_connect_args("sqlite:///x.db") == {}


# 4: weights path works from any working directory
def test_relative_weights_path_resolves_from_repo_root() -> None:
    assert Path(resolve_repo_path("backend/weights/detect.pt")) == REPO_ROOT / "backend/weights/detect.pt"
    absolute = str(Path(REPO_ROOT.anchor) / "models" / "d.pt")
    assert resolve_repo_path(absolute) == absolute


# 6: CORS lets the Mini App's origin in, and nobody else
def test_origin_of() -> None:
    assert origin_of("https://x.app/planner?a=1") == "https://x.app"
    assert origin_of("") is None


def test_cors_allows_miniapp_origin_only(client: TestClient) -> None:
    allowed = origin_of(TEST_MINIAPP_URL)
    ok = client.options(
        "/health", headers={"Origin": allowed, "Access-Control-Request-Method": "GET"}
    )
    assert ok.headers.get("access-control-allow-origin") == allowed
    bad = client.options(
        "/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in bad.headers


# 7: two /start requests racing for the same new user
def test_insert_or_fetch_returns_existing_user_on_conflict(engine: Engine) -> None:
    with Session(engine) as db:
        first = get_or_create_user(db, 777, "Vanna")
    with Session(engine) as db:  # simulates the request that lost the race
        second = insert_or_fetch_user(db, 777, "Vanna")
        count = db.scalar(select(func.count()).select_from(User))
    assert second.id == first.id
    assert count == 1
