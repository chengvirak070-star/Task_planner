"""Text import flow: FR-08, FR-12, FR-13, NFR-03, NFR-10 and the hourly limit."""
from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.auth import bot_secret
from app.ml import pipeline
from tests.conftest import TEST_TOKEN, headers_for

BOT = {"X-Bot-Secret": bot_secret(TEST_TOKEN)}
DARA = 1001  # same telegram_id as the `me` fixture
H = dict[str, str]

SAMPLE = """Database Systems
Assignment 2 - Normalisation
Due tomorrow at 11:59 PM
1. Normalise the tables to 3NF
2. Draw the final ER diagram"""


def send_text(client: TestClient, text: str = SAMPLE, telegram_id: int = DARA) -> dict[str, Any]:
    resp = client.post("/bot/imports/text", json={"telegram_id": telegram_id, "text": text}, headers=BOT)
    assert resp.status_code == 201, resp.text
    return resp.json()


def tasks_of(client: TestClient, headers: H) -> list[dict[str, Any]]:
    return client.get("/tasks", headers=headers).json()


def test_FR08_text_message_returns_task_card(client: TestClient, me: H) -> None:
    client.post("/subjects", json={"name": "Database Systems"}, headers=me)
    card = send_text(client)
    assert card["ok"] is True and card["kind"] == "text"
    assert card["title"] == "Assignment 2 - Normalisation"
    assert card["subject"]["name"] == "Database Systems"
    assert card["due_at"] is not None and card["status"] == "todo"
    assert card["steps"] == ["Normalise the tables to 3NF", "Draw the final ER diagram"]
    assert card["accepted"] is None and card["timezone"] == "Asia/Phnom_Penh"


def test_NFR03_nothing_saved_before_save(client: TestClient, me: H) -> None:
    send_text(client)
    assert tasks_of(client, me) == []


def test_FR12_save_creates_task_and_marks_import_yes(client: TestClient, me: H) -> None:
    card = send_text(client)
    resp = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT)
    assert resp.status_code == 200
    task = resp.json()
    assert task["title"] == card["title"] and task["source"] == "text"
    assert [s["text"] for s in task["steps"]] == card["steps"]
    assert client.get(f"/imports/{card['id']}", headers=me).json()["accepted"] == "yes"
    assert len(tasks_of(client, me)) == 1


def test_FR12_double_save_makes_one_task(client: TestClient, me: H) -> None:
    card = send_text(client)
    url = f"/bot/imports/{card['id']}/save"
    assert client.post(url, json={"telegram_id": DARA}, headers=BOT).status_code == 200
    assert client.post(url, json={"telegram_id": DARA}, headers=BOT).status_code == 409
    assert len(tasks_of(client, me)) == 1


def test_FR12_cancel_marks_import_and_blocks_save(client: TestClient, me: H) -> None:
    card = send_text(client)
    cancel = client.post(f"/bot/imports/{card['id']}/cancel", json={"telegram_id": DARA}, headers=BOT)
    assert cancel.status_code == 204
    assert client.get(f"/imports/{card['id']}", headers=me).json()["accepted"] == "cancelled"
    save = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT)
    assert save.status_code == 409
    assert tasks_of(client, me) == []


def test_FR12_edit_in_mini_app_saves_as_edited(client: TestClient, me: H) -> None:
    card = send_text(client)
    prefill = client.get(f"/imports/{card['id']}", headers=me).json()
    body = {"title": prefill["title"] + " (fixed)", "due_at": prefill["due_at"], "import_id": card["id"]}
    created = client.post("/tasks", json=body, headers=me)
    assert created.status_code == 201
    assert created.json()["source"] == "text"
    assert client.get(f"/imports/{card['id']}", headers=me).json()["accepted"] == "edited"
    # the bot's Save button no longer works for this import
    save = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT)
    assert save.status_code == 409
    again = client.post("/tasks", json=body, headers=me)
    assert again.status_code == 409


def test_FR12_save_without_title_asks_for_edit(client: TestClient) -> None:
    card = send_text(client, "1. Read\n2. Summarise")
    assert card["title"] is None and "title" in card["flagged"]
    resp = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT)
    assert resp.status_code == 422


def test_FR13_turned_in_is_saved_as_done(client: TestClient, me: H) -> None:
    card = send_text(client, "Lab 1\nTurned in")
    assert card["status"] == "done"
    task = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT).json()
    assert task["status"] == "done" and task["done_at"] is not None


def test_FR07_deleted_subject_is_dropped_from_import(client: TestClient, me: H) -> None:
    subject = client.post("/subjects", json={"name": "Database Systems"}, headers=me).json()
    card = send_text(client)
    client.delete(f"/subjects/{subject['id']}", headers=me)
    task = client.post(f"/bot/imports/{card['id']}/save", json={"telegram_id": DARA}, headers=BOT).json()
    assert task["subject"] is None


def test_NFR10_pipeline_error_returns_empty_card(client: TestClient, monkeypatch) -> None:
    def boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("model crashed")

    monkeypatch.setattr(pipeline, "extract", boom)
    card = send_text(client)
    assert card["ok"] is False
    assert card["title"] is None and card["due_at"] is None and card["steps"] == []


def test_imports_are_private(client: TestClient, me: H, other: H) -> None:
    card = send_text(client)
    assert client.get(f"/imports/{card['id']}", headers=other).status_code == 404
    other_body = {"title": "x", "import_id": card["id"]}
    client.get("/me", headers=other)  # make sure the other student exists
    assert client.post("/tasks", json=other_body, headers=other).status_code == 404
    for action in ("save", "cancel"):
        resp = client.post(f"/bot/imports/{card['id']}/{action}", json={"telegram_id": 2002}, headers=BOT)
        assert resp.status_code == 404


def test_bot_import_endpoints_need_bot_secret(client: TestClient) -> None:
    resp = client.post("/bot/imports/text", json={"telegram_id": DARA, "text": "hi"})
    assert resp.status_code == 401


def test_at_most_10_imports_per_hour(client: TestClient) -> None:
    for _ in range(10):
        send_text(client, "Lab\nDue Friday")
    resp = client.post("/bot/imports/text", json={"telegram_id": DARA, "text": "one more"}, headers=BOT)
    assert resp.status_code == 429
    other = client.post("/bot/imports/text", json={"telegram_id": 2002, "text": "Lab"}, headers=BOT)
    assert other.status_code == 201  # the limit is per student


def test_first_import_creates_the_user(client: TestClient) -> None:
    send_text(client, "Lab\nDue Friday", telegram_id=3003)
    assert client.get("/me", headers=headers_for(3003)).json()["telegram_id"] == 3003


def test_FR13_edited_turned_in_import_stays_done(client: TestClient, me: H) -> None:
    card = send_text(client, "Lab 1\nTurned in")
    body = {"title": "Lab 1 (edited)", "status": card["status"], "import_id": card["id"]}
    task = client.post("/tasks", json=body, headers=me).json()
    assert task["status"] == "done" and task["done_at"] is not None
