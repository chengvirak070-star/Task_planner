"""Telegram bot (aiogram 3). Handlers stay thin: the backend does the work."""
from __future__ import annotations

import asyncio
import io
import logging
import os
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    Document,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    PhotoSize,
    WebAppInfo,
)

import api_client
import strings
from api_client import BackendError
from cards import ImportAction, card_keyboard, card_text

log = logging.getLogger("bot")
router = Router()


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def miniapp_url() -> str:
    return os.environ.get("MINIAPP_URL", "")


def planner_keyboard(url: str) -> InlineKeyboardMarkup | None:
    """Telegram only accepts https Web App URLs; without one we send no button."""
    if not url.startswith("https://"):
        return None
    button = InlineKeyboardButton(text=strings.OPEN_PLANNER, web_app=WebAppInfo(url=url))
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def welcome_text(first_name: str | None, has_button: bool) -> str:
    text = strings.WELCOME.format(name=first_name or "there")
    return text if has_button else f"{text}\n\n{strings.NO_MINIAPP_URL}"


async def register_user(telegram_id: int, name: str) -> None:
    """Create the user in the backend. A failure is logged, never shown to the student."""
    try:
        await api_client.register_user(telegram_id, name)
    except BackendError:
        log.exception("could not register user %s", telegram_id)


# ---- /start --------------------------------------------------------------------------
@router.message(CommandStart())
async def on_start(message: Message) -> None:
    """Reply first, register second: a sleeping backend must not delay the welcome."""
    user = message.from_user
    keyboard = planner_keyboard(miniapp_url())
    first_name = user.first_name if user else None
    await message.answer(welcome_text(first_name, keyboard is not None), reply_markup=keyboard)
    if user is not None:
        await register_user(user.id, user.full_name)


# ---- FR-08: a text message becomes a task card ----------------------------------------
MAX_FILE_BYTES = 20 * 1024 * 1024
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")


def import_error_text(err: BackendError) -> str:
    return {429: strings.TOO_MANY, 413: strings.TOO_LARGE, 415: strings.UNSUPPORTED_IMAGE}.get(
        err.status, strings.BACKEND_DOWN
    )


async def show_card(reading: Message, card: dict) -> None:
    await reading.edit_text(
        card_text(card), parse_mode=ParseMode.HTML, reply_markup=card_keyboard(card, miniapp_url())
    )


@router.message(F.text & ~F.text.startswith("/"))
async def on_text(message: Message) -> None:
    user = message.from_user
    if user is None or not message.text:
        return
    reading = await message.answer(strings.READING)  # within 1 s, before any slow work
    try:
        card = await api_client.import_text(user.id, user.full_name, message.text)
    except BackendError as err:
        log.warning("text import failed: %s", err)
        await reading.edit_text(import_error_text(err))
        return
    await show_card(reading, card)


# ---- FR-09 / FR-11: a screenshot or photo becomes a task card --------------------------
def image_to_read(message: Message) -> tuple[PhotoSize | Document, str] | None:
    """The photo (largest size; Telegram sends photos as JPEG) or image file, with its type."""
    if message.photo:
        return message.photo[-1], "image/jpeg"
    doc = message.document
    if doc is not None and (doc.mime_type or "").startswith("image/"):
        return doc, doc.mime_type or ""
    return None


@router.message(F.photo | F.document.mime_type.startswith("image/"))
async def on_image(message: Message, bot: Bot) -> None:
    user = message.from_user
    found = image_to_read(message)
    if user is None or found is None:
        return
    file, content_type = found
    if (file.file_size or 0) > MAX_FILE_BYTES:
        await message.answer(strings.TOO_LARGE)
        return
    if content_type not in IMAGE_TYPES:
        await message.answer(strings.UNSUPPORTED_IMAGE)
        return
    reading = await message.answer(strings.READING)  # within 1 s, before the download and OCR
    try:
        buffer = io.BytesIO()
        await bot.download(file, destination=buffer)
        card = await api_client.import_image(user.id, user.full_name, buffer.getvalue(), content_type)
    except BackendError as err:
        log.warning("image import failed: %s", err)
        await reading.edit_text(import_error_text(err))
        return
    except Exception:
        log.exception("could not download image from Telegram")
        await reading.edit_text(strings.BACKEND_DOWN)
        return
    await show_card(reading, card)


# ---- FR-10: a PDF becomes a task card --------------------------------------------------
@router.message(F.document.mime_type == "application/pdf")
async def on_pdf(message: Message, bot: Bot) -> None:
    user = message.from_user
    doc = message.document
    if user is None or doc is None:
        return
    if (doc.file_size or 0) > MAX_FILE_BYTES:
        await message.answer(strings.TOO_LARGE)
        return
    reading = await message.answer(strings.READING)
    try:
        buffer = io.BytesIO()
        await bot.download(doc, destination=buffer)
        card = await api_client.import_pdf(user.id, user.full_name, buffer.getvalue())
    except BackendError as err:
        log.warning("pdf import failed: %s", err)
        await reading.edit_text(import_error_text(err))
        return
    except Exception:
        log.exception("could not download PDF from Telegram")
        await reading.edit_text(strings.BACKEND_DOWN)
        return
    await show_card(reading, card)


# ---- FR-12: Save / Cancel buttons (Edit opens the Mini App directly) -------------------
async def _finish_card(query: CallbackQuery, footer: str) -> None:
    """Replace the card's last line with the outcome and remove the buttons."""
    if isinstance(query.message, Message):
        body = (query.message.html_text or "").rsplit("\n\n", 1)[0]
        await query.message.edit_text(f"{body}\n\n{footer}", parse_mode=ParseMode.HTML, reply_markup=None)


@router.callback_query(ImportAction.filter())
async def on_import_action(query: CallbackQuery, callback_data: ImportAction) -> None:
    try:
        if callback_data.action == "save":
            await api_client.save_import(callback_data.id, query.from_user.id)
            await _finish_card(query, strings.SAVED)
            await query.answer(strings.SAVED_SHORT)
        else:
            await api_client.cancel_import(callback_data.id, query.from_user.id)
            await _finish_card(query, strings.CANCELLED)
            await query.answer()
    except BackendError as err:
        if err.status == 422:
            await query.answer(strings.NEEDS_TITLE, show_alert=True)
        elif err.status in (404, 409):
            await _finish_card(query, strings.ALREADY_HANDLED)
            await query.answer()
        else:
            log.warning("import action failed: %s", err)
            await query.answer(strings.BACKEND_DOWN, show_alert=True)


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(Bot(token))


if __name__ == "__main__":
    asyncio.run(main())
