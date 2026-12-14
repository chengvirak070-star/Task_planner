"""Bot image flow (FR-09, FR-11 path, section 7 size limit) with a fake backend and Telegram."""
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
from test_cards import CARD, FakeMessage

SCREENSHOT_CARD = {**CARD, "kind": "screenshot"}


class FakeBot:
    def __init__(self, data: bytes = b"\xff\xd8jpeg") -> None:
        self.data = data
        self.downloaded: list[Any] = []

    async def download(self, file: Any, destination: Any) -> None:
        self.downloaded.append(file)
        destination.write(self.data)


def photo_message(size: int = 50_000) -> FakeMessage:
    msg = FakeMessage()
    small = SimpleNamespace(file_id="small", file_size=1_000)
    large = SimpleNamespace(file_id="large", file_size=size)
    msg.photo = [small, large]
    msg.document = None
    return msg


def document_message(mime: str, size: int = 50_000) -> FakeMessage:
    msg = FakeMessage()
    msg.photo = None
    msg.document = SimpleNamespace(file_id="doc", file_size=size, mime_type=mime)
    return msg


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIAPP_URL", "https://planner.example.com/app")


def test_FR09_photo_replies_reading_then_card(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[bytes, str]] = []

    async def fake_import(telegram_id: int, name: str, data: bytes, content_type: str) -> dict[str, Any]:
        sent.append((data, content_type))
        return SCREENSHOT_CARD

    monkeypatch.setattr(api_client, "import_image", fake_import)
    msg, fake_bot = photo_message(), FakeBot()
    asyncio.run(bot.on_image(msg, fake_bot))
    (reading,) = msg.sent
    assert reading.text == strings.READING
    assert reading.edits[0]["text"] == cards.card_text(SCREENSHOT_CARD)
    assert fake_bot.downloaded[0].file_id == "large"  # the biggest size reads best
    assert sent == [(b"\xff\xd8jpeg", "image/jpeg")]


def test_FR09_image_document_keeps_its_type(monkeypatch: pytest.MonkeyPatch) -> None:
    types: list[str] = []

    async def fake_import(telegram_id: int, name: str, data: bytes, content_type: str) -> dict[str, Any]:
        types.append(content_type)
        return SCREENSHOT_CARD

    monkeypatch.setattr(api_client, "import_image", fake_import)
    asyncio.run(bot.on_image(document_message("image/png"), FakeBot()))
    assert types == ["image/png"]


def test_file_over_20mb_is_refused_before_download(monkeypatch: pytest.MonkeyPatch) -> None:
    msg, fake_bot = photo_message(size=21 * 1024 * 1024), FakeBot()
    asyncio.run(bot.on_image(msg, fake_bot))
    assert msg.sent[0].text == strings.TOO_LARGE
    assert fake_bot.downloaded == []


def test_unsupported_image_type_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    msg, fake_bot = document_message("image/heic"), FakeBot()
    asyncio.run(bot.on_image(msg, fake_bot))
    assert msg.sent[0].text == strings.UNSUPPORTED_IMAGE
    assert fake_bot.downloaded == []


@pytest.mark.parametrize(
    ("status", "reply"),
    [(429, strings.TOO_MANY), (413, strings.TOO_LARGE), (415, strings.UNSUPPORTED_IMAGE), (0, strings.BACKEND_DOWN)],
)
def test_image_import_errors(monkeypatch: pytest.MonkeyPatch, status: int, reply: str) -> None:
    async def failing(*_args: Any) -> None:
        raise BackendError(status)

    monkeypatch.setattr(api_client, "import_image", failing)
    msg = photo_message()
    asyncio.run(bot.on_image(msg, FakeBot()))
    assert msg.sent[0].edits[0]["text"] == reply


def test_telegram_download_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenBot(FakeBot):
        async def download(self, file: Any, destination: Any) -> None:
            raise RuntimeError("telegram timeout")

    msg = photo_message()
    asyncio.run(bot.on_image(msg, BrokenBot()))
    assert msg.sent[0].edits[0]["text"] == strings.BACKEND_DOWN


# ---- FR-10: PDFs ------------------------------------------------------------------------
def test_FR10_pdf_replies_reading_then_card(monkeypatch: pytest.MonkeyPatch) -> None:
    got: list[bytes] = []

    async def fake_pdf(telegram_id: int, name: str, data: bytes) -> dict[str, Any]:
        got.append(data)
        return {**CARD, "kind": "pdf"}

    monkeypatch.setattr(api_client, "import_pdf", fake_pdf)
    msg = document_message("application/pdf")
    asyncio.run(bot.on_pdf(msg, FakeBot(b"%PDF-1.7")))
    assert msg.sent[0].text == strings.READING
    assert got == [b"%PDF-1.7"]
    assert msg.sent[0].edits[0]["text"] == cards.card_text({**CARD, "kind": "pdf"})


def test_FR10_pdf_over_20mb_is_refused() -> None:
    msg, fake_bot = document_message("application/pdf", size=21 * 1024 * 1024), FakeBot()
    asyncio.run(bot.on_pdf(msg, fake_bot))
    assert msg.sent[0].text == strings.TOO_LARGE and fake_bot.downloaded == []
