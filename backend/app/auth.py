"""Authentication.

- Mini App -> backend (NFR-08): every request carries Telegram initData in
  `Authorization: tma <initData>`. We check its HMAC-SHA256 signature with the bot token
  and reject it if it is older than 24 h. The bot token never reaches the frontend.
- Bot -> backend: the bot sends a secret derived from the bot token, so no extra env var
  is needed and the token itself never travels over the network.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crud import get_or_create_user
from app.db import get_db
from app.models import User

BOT_SECRET_HEADER = "X-Bot-Secret"
INIT_DATA_MAX_AGE_S = 24 * 60 * 60
CLOCK_SKEW_S = 60


class InitDataError(ValueError):
    """initData is missing, forged, expired or malformed."""


@dataclass(frozen=True)
class TelegramUser:
    id: int
    name: str
    start_param: str | None


def _signature(data_check_string: str, bot_token: str) -> str:
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    return hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    """Build a signed initData string, as Telegram does. Used by tests and local dev."""
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    return urlencode({**fields, "hash": _signature(data_check_string, bot_token)})


def _check_age(fields: dict[str, str], now: float, max_age_s: int) -> None:
    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, ValueError) as exc:
        raise InitDataError("auth_date missing") from exc
    if now - auth_date > max_age_s:
        raise InitDataError("initData expired")
    if auth_date - now > CLOCK_SKEW_S:
        raise InitDataError("auth_date is in the future")


def _parse_user(fields: dict[str, str]) -> TelegramUser:
    try:
        raw = json.loads(fields["user"])
        user_id = int(raw["id"])
    except (KeyError, ValueError, TypeError) as exc:
        raise InitDataError("user missing") from exc
    name = " ".join(p for p in (raw.get("first_name"), raw.get("last_name")) if p)
    return TelegramUser(id=user_id, name=name, start_param=fields.get("start_param"))


def verify_init_data(
    init_data: str, bot_token: str, *, now: float | None = None, max_age_s: int = INIT_DATA_MAX_AGE_S
) -> TelegramUser:
    """Return the Telegram user if initData is genuine and fresh, else raise InitDataError."""
    if not init_data or not bot_token:
        raise InitDataError("initData missing")
    fields = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received = fields.pop("hash", "")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    if not received or not hmac.compare_digest(received, _signature(data_check_string, bot_token)):
        raise InitDataError("bad signature")
    _check_age(fields, time.time() if now is None else now, max_age_s)
    return _parse_user(fields)


def _init_data_from_header(authorization: str) -> str:
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "tma" or not value:
        raise InitDataError("expected 'Authorization: tma <initData>'")
    return value.strip()


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    """FastAPI dependency: the signed-in student. Creates them on first open (FR-01)."""
    try:
        tg = verify_init_data(_init_data_from_header(authorization), get_settings().telegram_bot_token)
    except InitDataError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return get_or_create_user(db, tg.id, tg.name)


def bot_secret(bot_token: str) -> str:
    return hashlib.sha256(f"study-planner-bot:{bot_token}".encode()).hexdigest()


def require_bot(x_bot_secret: str = Header(default="")) -> None:
    token = get_settings().telegram_bot_token
    if not token or not hmac.compare_digest(x_bot_secret, bot_secret(token)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid bot secret")
