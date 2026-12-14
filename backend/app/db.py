"""Database engine and session dependency."""
from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record) -> None:  # SQLite needs FKs switched on
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        return engine
    return create_engine(
        url, pool_pre_ping=True, pool_size=5, max_overflow=5, connect_args=postgres_connect_args(url)
    )


def postgres_connect_args(url: str) -> dict[str, object]:
    if url.startswith("postgresql+psycopg"):
        # Supabase's transaction pooler (pgbouncer) can't keep prepared statements
        # between transactions; psycopg would start preparing after 5 runs and fail.
        return {"prepare_threshold": None}
    return {}


@lru_cache
def get_engine() -> Engine:
    return make_engine(get_settings().require_database_url())


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


def reset_db_caches() -> None:
    """For tests: forget the engine so a new DATABASE_URL takes effect."""
    get_sessionmaker.cache_clear()
    get_engine.cache_clear()
