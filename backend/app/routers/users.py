"""Endpoints the bot calls (authenticated with the bot secret)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import require_bot
from app.crud import get_or_create_user
from app.db import get_db
from app.models import User
from app.schemas import BotUserIn, UserOut

router = APIRouter(prefix="/bot", tags=["bot"], dependencies=[Depends(require_bot)])


@router.post("/users", response_model=UserOut)
def upsert_user(body: BotUserIn, db: Session = Depends(get_db)) -> User:
    """Create the user on /start, or refresh their display name."""
    return get_or_create_user(db, body.telegram_id, body.name)
