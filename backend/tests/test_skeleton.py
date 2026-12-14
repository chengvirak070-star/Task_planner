"""Milestone 1: health route, migrations, and the bot's user endpoint."""
from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect

from app.auth import bot_secret
from app.config import normalize_db_url
from app.db import Base
from tests.conftest import TEST_TOKEN, alembic_config

AUTH = {"X-Bot-Secret": bot_secret(TEST_TOKEN)}


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "ok"}


def test_migration_creates_five_tables(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    assert tables == {"users", "subjects", "tasks", "steps", "imports"}


def test_migration_matches_models(engine: Engine) -> None:
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_migration_downgrade_to_base(engine: Engine, db_url: str) -> None:
    command.downgrade(alembic_config(db_url), "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}


def test_FR07_subject_fk_sets_null_on_delete(engine: Engine) -> None:
    fks = inspect(engine).get_foreign_keys("tasks")
    subject_fk = next(fk for fk in fks if fk["referred_table"] == "subjects")
    assert subject_fk["options"].get("ondelete") == "SET NULL"


def test_steps_cascade_with_task(engine: Engine) -> None:
    fk = inspect(engine).get_foreign_keys("steps")[0]
    assert fk["options"].get("ondelete") == "CASCADE"


def test_FR01_start_creates_user_once(client: TestClient) -> None:
    body = {"telegram_id": 555, "name": "Dara"}
    first = client.post("/bot/users", json=body, headers=AUTH)
    second = client.post("/bot/users", json={**body, "name": "Dara S."}, headers=AUTH)
    assert first.status_code == second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert second.json()["name"] == "Dara S."
    assert second.json()["timezone"] == "Asia/Phnom_Penh"
    assert second.json()["daily_summary_on"] is True


def test_bot_endpoint_rejects_wrong_secret(client: TestClient) -> None:
    resp = client.post("/bot/users", json={"telegram_id": 1}, headers={"X-Bot-Secret": "nope"})
    assert resp.status_code == 401
    assert client.post("/bot/users", json={"telegram_id": 1}).status_code == 401


def test_normalize_db_url() -> None:
    assert normalize_db_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_db_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_db_url("sqlite:///x.db") == "sqlite:///x.db"
