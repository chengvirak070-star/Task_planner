"""POST /bot/imports/image (FR-09, FR-13, NFR-10, section 7 size limit)."""
from __future__ import annotations

import io
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.auth import bot_secret
from app.ml import ocr
from app.routers import imports
from tests.conftest import TEST_TOKEN
from tests.test_image_pipeline import FakeOcr, TEAMS_LINES, screenshot

BOT = {"X-Bot-Secret": bot_secret(TEST_TOKEN)}
DARA = 1001


@pytest.fixture(autouse=True)
def fake_ocr() -> Iterator[None]:
    ocr.set_printed_ocr(FakeOcr(TEAMS_LINES))
    yield
    ocr.reset_printed_ocr()


def jpeg_bytes(img: Image.Image | None = None) -> bytes:
    buf = io.BytesIO()
    (img or screenshot()).save(buf, "JPEG", quality=85)
    return buf.getvalue()


def post_image(client: TestClient, data: bytes, content_type: str = "image/jpeg", headers: dict | None = None):
    return client.post(
        "/bot/imports/image",
        params={"telegram_id": DARA, "name": "Dara"},
        content=data,
        headers={**BOT, "Content-Type": content_type, **(headers or {})},
    )


def test_FR09_screenshot_returns_card_without_saving_task(client: TestClient, me: dict) -> None:
    subject = client.post("/subjects", json={"name": "Database Systems"}, headers=me).json()
    res = post_image(client, jpeg_bytes())
    assert res.status_code == 201
    card = res.json()
    assert card["ok"] and card["kind"] == "screenshot"
    assert card["title"] == "Assignment 2 - Normalisation"
    assert card["subject"]["id"] == subject["id"]
    assert card["steps"] == ["Normalise the tables to 3NF", "Draw the final ER diagram"]
    assert client.get("/tasks", headers=me).json() == []  # NFR-03: nothing saved yet


def test_FR09_save_creates_screenshot_task(client: TestClient, me: dict) -> None:
    card = post_image(client, jpeg_bytes()).json()
    task = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT).json()
    assert task["source"] == "screenshot" and task["steps_total"] == 2


def test_FR13_turned_in_screenshot_saved_as_done(client: TestClient) -> None:
    ocr.set_printed_ocr(FakeOcr(["Assignments", "Lab 1 - Subnetting", "Turned in"]))
    card = post_image(client, jpeg_bytes()).json()
    assert card["status"] == "done"
    task = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT).json()
    assert task["status"] == "done" and task["done_at"] is not None


def test_NFR10_unreadable_image_gives_empty_card(client: TestClient) -> None:
    ocr.set_printed_ocr(FakeOcr([]))
    card = post_image(client, jpeg_bytes(Image.new("RGB", (200, 200), "white"))).json()
    assert card["ok"] is False and card["title"] is None


def test_NFR10_broken_file_gives_empty_card(client: TestClient) -> None:
    card = post_image(client, b"not really a jpeg").json()
    assert card["ok"] is False


def test_file_over_20mb_is_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "MAX_FILE_BYTES", 1000)
    assert post_image(client, b"x" * 2000).status_code == 413


def test_only_images_are_accepted(client: TestClient) -> None:
    assert post_image(client, b"%PDF-1.7", content_type="application/pdf").status_code == 415


def test_image_import_needs_bot_secret(client: TestClient) -> None:
    res = client.post(
        "/bot/imports/image",
        params={"telegram_id": DARA},
        content=jpeg_bytes(),
        headers={"Content-Type": "image/jpeg", "X-Bot-Secret": "wrong"},
    )
    assert res.status_code in (401, 403)


def test_image_imports_share_the_hourly_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "MAX_IMPORTS_PER_HOUR", 2)
    data = jpeg_bytes()
    assert post_image(client, data).status_code == 201
    assert post_image(client, data).status_code == 201
    assert post_image(client, data).status_code == 429
