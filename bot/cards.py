"""Task card text and buttons (FR-12). Pure functions, so they are easy to test."""
from __future__ import annotations

import html
from datetime import datetime
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import strings


class ImportAction(CallbackData, prefix="imp"):
    action: str  # "save" | "cancel"
    id: int


def edit_url(miniapp_url: str, import_id: int) -> str | None:
    """Mini App link that opens Add Task pre-filled (startapp=import_<id>). Needs https."""
    if not miniapp_url.startswith("https://"):
        return None
    parts = urlsplit(miniapp_url)
    query = "&".join(q for q in (parts.query, urlencode({"startapp": f"import_{import_id}"})) if q)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def format_due(iso: str, timezone: str) -> str:
    local = datetime.fromisoformat(iso).astimezone(ZoneInfo(timezone))
    return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}"


def card_text(card: dict[str, Any]) -> str:
    """HTML for a task card: title, subject, due date, status and steps."""
    if not card["ok"]:
        return strings.COULD_NOT_READ
    flagged = set(card.get("flagged", []))
    esc = html.escape
    title = f"<b>{esc(card['title'])}</b>" if card.get("title") else f"<i>{strings.NO_TITLE}</i>"
    subject = esc(card["subject"]["name"]) if card.get("subject") else strings.NO_SUBJECT
    due = format_due(card["due_at"], card["timezone"]) if card.get("due_at") else strings.NO_DUE
    lines = [
        title,
        "",
        f"{strings.SUBJECT}: {subject}",
        f"{strings.DUE}: {due}",
        f"{strings.STATUS}: {strings.STATUS_DONE if card['status'] == 'done' else strings.STATUS_TODO}",
    ]
    if card.get("steps"):
        lines += ["", f"{strings.STEPS}:"] + [f"{i}. {esc(s)}" for i, s in enumerate(card["steps"], 1)]
    check = [strings.FIELD_NAMES[f] for f in ("title", "due_at", "subject", "steps") if f in flagged]
    lines += ["", strings.PLEASE_CHECK.format(fields=", ".join(check)) if check else strings.LOOKS_RIGHT]
    return "\n".join(lines)


def card_keyboard(card: dict[str, Any], miniapp_url: str) -> InlineKeyboardMarkup | None:
    """Save / Edit / Cancel. A card ML couldn't read only offers Edit (NFR-10)."""
    url = edit_url(miniapp_url, card["id"])
    edit = [InlineKeyboardButton(text=strings.EDIT, web_app=WebAppInfo(url=url))] if url else []
    if not card["ok"]:
        return InlineKeyboardMarkup(inline_keyboard=[edit]) if edit else None
    save = InlineKeyboardButton(text=strings.SAVE, callback_data=ImportAction(action="save", id=card["id"]).pack())
    cancel = InlineKeyboardButton(
        text=strings.CANCEL, callback_data=ImportAction(action="cancel", id=card["id"]).pack()
    )
    return InlineKeyboardMarkup(inline_keyboard=[[save, *edit, cancel]])
