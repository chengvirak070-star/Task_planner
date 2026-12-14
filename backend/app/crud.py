"""Shared database helpers used by several routers."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User


def _find_user(db: Session, telegram_id: int) -> User | None:
    return db.scalar(select(User).where(User.telegram_id == telegram_id))


def insert_or_fetch_user(db: Session, telegram_id: int, name: str) -> User:
    """Insert the user; if another request inserted them first, return that row."""
    user = User(telegram_id=telegram_id, name=name, timezone=get_settings().default_tz)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_user(db, telegram_id)
        if existing is None:
            raise
        return existing
    db.refresh(user)
    return user


def get_or_create_user(db: Session, telegram_id: int, name: str) -> User:
    """Used by the bot (/start) and, from milestone 2, by Mini App sign-in."""
    user = _find_user(db, telegram_id)
    if user is None:
        return insert_or_fetch_user(db, telegram_id, name)
    if name and user.name != name:
        user.name = name
        db.commit()
        db.refresh(user)
    return user
