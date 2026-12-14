"""Calls from the bot to the backend API, signed with the bot secret."""
from __future__ import annotations

import hashlib
import os
from typing import Any

import aiohttp

# Render's free tier can take about a minute to wake up.
TIMEOUT = aiohttp.ClientTimeout(total=60)


class BackendError(Exception):
    """status 0 = the backend could not be reached."""

    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(f"{status} {detail}")
        self.status = status
        self.detail = detail


def bot_secret(bot_token: str) -> str:
    """Must match backend/app/auth.py:bot_secret."""
    return hashlib.sha256(f"study-planner-bot:{bot_token}".encode()).hexdigest()


def _base_url() -> str:
    return os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")


async def _post(
    path: str,
    body: dict[str, Any] | None = None,
    *,
    data: bytes | None = None,
    content_type: str | None = None,
    params: dict[str, Any] | None = None,
) -> Any:
    headers = {"X-Bot-Secret": bot_secret(os.environ["TELEGRAM_BOT_TOKEN"])}
    if content_type:
        headers["Content-Type"] = content_type
    try:
        async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
            async with session.post(
                _base_url() + path, json=body, data=data, params=params, headers=headers
            ) as resp:
                if resp.status >= 400:
                    raise BackendError(resp.status, await resp.text())
                return None if resp.status == 204 else await resp.json()
    except BackendError:
        raise
    except Exception as exc:  # network error, timeout, bad JSON
        raise BackendError(0, str(exc)) from exc


async def register_user(telegram_id: int, name: str) -> None:
    await _post("/bot/users", {"telegram_id": telegram_id, "name": name})


async def import_text(telegram_id: int, name: str, text: str) -> dict[str, Any]:
    """FR-08: returns the task card (ImportOut). Raises BackendError(429) past 10 an hour."""
    return await _post("/bot/imports/text", {"telegram_id": telegram_id, "name": name, "text": text})


async def import_image(telegram_id: int, name: str, data: bytes, content_type: str) -> dict[str, Any]:
    """FR-09 / FR-11: the image is the request body. 413 = over 20 MB, 415 = not an image."""
    params = {"telegram_id": telegram_id, "name": name}
    return await _post("/bot/imports/image", data=data, content_type=content_type, params=params)


async def import_pdf(telegram_id: int, name: str, data: bytes) -> dict[str, Any]:
    """FR-10: the PDF is the request body."""
    params = {"telegram_id": telegram_id, "name": name}
    return await _post("/bot/imports/pdf", data=data, content_type="application/pdf", params=params)


async def save_import(import_id: int, telegram_id: int) -> dict[str, Any]:
    """FR-12 Save: returns the new task. 409 = already handled, 422 = no title."""
    return await _post(f"/bot/imports/{import_id}/save", {"telegram_id": telegram_id})


async def cancel_import(import_id: int, telegram_id: int) -> None:
    await _post(f"/bot/imports/{import_id}/cancel", {"telegram_id": telegram_id})
