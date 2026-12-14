"""Bot import flow (FR-08, FR-12, NFR-10) with a fake backend."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

import api_client
import bot
import cards
import strings
from api_client import BackendError

MINIAPP = "https://planner.example.com/app"

CARD: dict[str, Any] = {
    "id": 7,
    "ok": True,
    "kind": "text",
    "title": "Lab <3>",
    "subject": {"id": 1, "name": "Networking", "color": "#2563EB"},
    "due_at": "2026-12-18T04:30:00+00:00",  # Fri 18 Dec, 11:30 in Phnom Penh
    "status": "todo",
    "steps": ["Wire the LAN", "Ping test"],
    "flagged": [],
    "confidence": {},
    "accepted": None,
    "timezone": "Asia/Phnom_Penh",
}


def buttons(markup) -> list[Any]:
    return [b for row in markup.inline_keyboard for b in row]


# ---- card text and buttons ----------------------------------------------------------
def test_FR12_card_shows_fields_in_local_time_and_escapes_html() -> None:
    text = cards.card_text(CARD)
    assert "<b>Lab &lt;3&gt;</b>" in text
    assert "Subject: Networking" in text
    assert "Due: Fri 18 Dec, 11:30" in text
    assert "Status: To do" in text
    assert "1. Wire the LAN\n2. Ping test" in text
    assert strings.LOOKS_RIGHT in text


def test_FR12_card_names_flagged_fields() -> None:
    text = cards.card_text({**CARD, "title": None, "due_at": None, "flagged": ["title", "due_at"]})
    assert strings.NO_TITLE in text and strings.NO_DUE in text
    assert strings.PLEASE_CHECK.format(fields="title, due date") in text


def test_FR12_card_has_save_edit_cancel() -> None:
    save, edit, cancel = buttons(cards.card_keyboard(CARD, MINIAPP))
    assert (save.text, edit.text, cancel.text) == (strings.SAVE, strings.EDIT, strings.CANCEL)
    assert cards.ImportAction.unpack(save.callback_data) == cards.ImportAction(action="save", id=7)
    assert cards.ImportAction.unpack(cancel.callback_data) == cards.ImportAction(action="cancel", id=7)
    assert edit.web_app.url == "https://planner.example.com/app?startapp=import_7"


def test_edit_url_keeps_existing_query_and_needs_https() -> None:
    assert cards.edit_url("https://x.app/?v=2", 3) == "https://x.app/?v=2&startapp=import_3"
    assert cards.edit_url("http://localhost:5173", 3) is None


def test_NFR10_unreadable_card_offers_only_edit() -> None:
    empty = {**CARD, "ok": False}
    assert cards.card_text(empty) == strings.COULD_NOT_READ
    (only,) = buttons(cards.card_keyboard(empty, MINIAPP))
    assert only.text == strings.EDIT


# ---- handlers --------------------------------------------------------------------------
class FakeMessage:
    def __init__(self, text: str = "", html_text: str = "") -> None:
        self.text = text
        self.html_text = html_text
        self.from_user = SimpleNamespace(id=1001, first_name="Dara", full_name="Dara S")
        self.sent: list[FakeMessage] = []
        self.edits: list[dict[str, Any]] = []

    async def answer(self, text: str, **kwargs: Any) -> FakeMessage:
        reply = FakeMessage(text)
        self.sent.append(reply)
        return reply

    async def edit_text(self, text: str, **kwargs: Any) -> None:
        self.edits.append({"text": text, **kwargs})


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIAPP_URL", MINIAPP)


def test_FR08_text_replies_reading_then_card(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_import(telegram_id: int, name: str, text: str) -> dict[str, Any]:
        assert (telegram_id, text) == (1001, "Lab 3 due Friday")
        return CARD

    monkeypatch.setattr(api_client, "import_text", fake_import)
    msg = FakeMessage("Lab 3 due Friday")
    asyncio.run(bot.on_text(msg))
    (reading,) = msg.sent
    assert reading.text == strings.READING
    assert reading.edits[0]["text"] == cards.card_text(CARD)
    assert reading.edits[0]["reply_markup"] is not None


@pytest.mark.parametrize(("status", "reply"), [(429, strings.TOO_MANY), (0, strings.BACKEND_DOWN)])
def test_text_import_errors(monkeypatch: pytest.MonkeyPatch, status: int, reply: str) -> None:
    async def failing(*_args: Any) -> None:
        raise BackendError(status)

    monkeypatch.setattr(api_client, "import_text", failing)
    msg = FakeMessage("anything")
    asyncio.run(bot.on_text(msg))
    assert msg.sent[0].edits[0]["text"] == reply


class FakeQuery:
    def __init__(self, card_html: str) -> None:
        self.message = FakeMessage(html_text=card_html)
        self.from_user = SimpleNamespace(id=1001)
        self.answers: list[tuple[str | None, bool]] = []

    async def answer(self, text: str | None = None, show_alert: bool = False) -> None:
        self.answers.append((text, show_alert))


@pytest.fixture()
def as_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let FakeMessage pass the handler's isinstance(Message) check."""
    monkeypatch.setattr(bot, "Message", FakeMessage)


def run_action(action: str, query: FakeQuery) -> None:
    asyncio.run(bot.on_import_action(query, cards.ImportAction(action=action, id=7)))


def test_FR12_save_marks_card_saved(monkeypatch: pytest.MonkeyPatch, as_message: None) -> None:
    calls: list[tuple[int, int]] = []

    async def fake_save(import_id: int, telegram_id: int) -> dict[str, Any]:
        calls.append((import_id, telegram_id))
        return {"id": 1}

    monkeypatch.setattr(api_client, "save_import", fake_save)
    query = FakeQuery(cards.card_text(CARD))
    run_action("save", query)
    assert calls == [(7, 1001)]
    edit = query.message.edits[0]
    assert edit["text"].endswith(strings.SAVED) and strings.LOOKS_RIGHT not in edit["text"]
    assert edit["reply_markup"] is None


def test_FR12_cancel_marks_card_cancelled(monkeypatch: pytest.MonkeyPatch, as_message: None) -> None:
    async def fake_cancel(import_id: int, telegram_id: int) -> None:
        return None

    monkeypatch.setattr(api_client, "cancel_import", fake_cancel)
    query = FakeQuery(cards.card_text(CARD))
    run_action("cancel", query)
    assert query.message.edits[0]["text"].endswith(strings.CANCELLED)


def test_FR12_save_without_title_alerts(monkeypatch: pytest.MonkeyPatch, as_message: None) -> None:
    async def no_title(*_args: Any) -> None:
        raise BackendError(422)

    monkeypatch.setattr(api_client, "save_import", no_title)
    query = FakeQuery(cards.card_text(CARD))
    run_action("save", query)
    assert query.answers == [(strings.NEEDS_TITLE, True)]
    assert query.message.edits == []  # the card and its buttons stay


def test_FR12_second_tap_says_already_handled(monkeypatch: pytest.MonkeyPatch, as_message: None) -> None:
    async def conflict(*_args: Any) -> None:
        raise BackendError(409)

    monkeypatch.setattr(api_client, "save_import", conflict)
    query = FakeQuery(cards.card_text(CARD))
    run_action("save", query)
    assert query.message.edits[0]["text"].endswith(strings.ALREADY_HANDLED)
