from __future__ import annotations

import bot
import strings


def test_FR01_open_planner_button_uses_web_app() -> None:
    kb = bot.planner_keyboard("https://planner.example.com")
    assert kb is not None
    button = kb.inline_keyboard[0][0]
    assert button.text == strings.OPEN_PLANNER
    assert button.web_app is not None and button.web_app.url == "https://planner.example.com"


def test_no_button_without_https_url() -> None:
    assert bot.planner_keyboard("") is None
    assert bot.planner_keyboard("http://localhost:5173") is None


def test_welcome_text_mentions_name_and_missing_link() -> None:
    assert "Sokha" in bot.welcome_text("Sokha", has_button=True)
    assert strings.NO_MINIAPP_URL in bot.welcome_text(None, has_button=False)


def test_bot_secret_matches_backend() -> None:
    from app.auth import bot_secret as backend_secret

    import api_client

    assert api_client.bot_secret("abc") == backend_secret("abc")


def test_start_replies_before_registering(monkeypatch) -> None:
    """Review item 3: a slow or sleeping backend must not delay the welcome."""
    import asyncio
    from types import SimpleNamespace

    events: list[str] = []

    async def fake_register(telegram_id: int, name: str) -> None:
        events.append("register")

    async def fake_answer(text: str, reply_markup=None) -> None:
        events.append("reply")

    monkeypatch.setattr(bot, "register_user", fake_register)
    monkeypatch.setenv("MINIAPP_URL", "https://planner.example.com")
    user = SimpleNamespace(id=1, first_name="Dara", full_name="Dara S")
    message = SimpleNamespace(from_user=user, answer=fake_answer)

    asyncio.run(bot.on_start(message))
    assert events == ["reply", "register"]
