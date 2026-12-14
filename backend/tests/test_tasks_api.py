"""Tasks, subjects and steps API: FR-02 to FR-07 and FR-16."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.timeutil import local_day_bounds

H = dict[str, str]


def iso(dt: datetime) -> str:
    return dt.isoformat()


def add_task(client: TestClient, headers: H, **fields: Any) -> dict[str, Any]:
    resp = client.post("/tasks", json={"title": "Task", **fields}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def add_subject(client: TestClient, headers: H, name: str) -> dict[str, Any]:
    resp = client.post("/subjects", json={"name": name}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def titles(client: TestClient, headers: H, **params: str) -> list[str]:
    resp = client.get("/tasks", params=params, headers=headers)
    assert resp.status_code == 200, resp.text
    return [t["title"] for t in resp.json()]


# ---- FR-02 tabs and counts -----------------------------------------------------
def test_FR02_tabs_split_tasks_and_show_counts(client: TestClient, me: H) -> None:
    start, end = local_day_bounds("Asia/Phnom_Penh")
    add_task(client, me, title="overdue", due_at=iso(start - timedelta(hours=1)))
    add_task(client, me, title="today", due_at=iso(end - timedelta(minutes=1)))
    add_task(client, me, title="tomorrow", due_at=iso(end + timedelta(hours=2)))
    add_task(client, me, title="no date")
    done = add_task(client, me, title="finished", due_at=iso(end - timedelta(minutes=5)))
    client.patch(f"/tasks/{done['id']}", json={"status": "done"}, headers=me)

    assert titles(client, me, tab="today") == ["overdue", "today"]
    assert titles(client, me, tab="upcoming") == ["tomorrow", "no date"]
    assert titles(client, me, tab="done") == ["finished"]
    counts = client.get("/tasks/counts", headers=me).json()
    assert counts == {"today": 2, "upcoming": 2, "done": 1, "done_today": 1}


def test_FR02_today_uses_phnom_penh_day() -> None:
    # 18:30 UTC on 14 Dec is 01:30 on 15 Dec in Phnom Penh (UTC+7)
    start, end = local_day_bounds("Asia/Phnom_Penh", datetime(2026, 12, 14, 18, 30, tzinfo=UTC))
    assert start == datetime(2026, 12, 14, 17, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 15, 17, 0, tzinfo=UTC)


# ---- FR-03 add ---------------------------------------------------------------------
def test_FR03_add_task_with_all_fields(client: TestClient, me: H) -> None:
    subject = add_subject(client, me, "Database")
    task = add_task(
        client,
        me,
        title="  ER diagram  ",
        subject_id=subject["id"],
        due_at="2026-12-20T23:59:00+07:00",
        priority="high",
        note="Use crow's foot",
        remind_before_min=120,
        steps=["Entities", "Relations", "Draw"],
    )
    assert task["title"] == "ER diagram"
    assert task["subject"] == {"id": subject["id"], "name": "Database", "color": "#2563EB"}
    assert task["due_at"].startswith("2026-12-20T16:59:00")  # stored in UTC
    assert task["priority"] == "high" and task["status"] == "todo"
    assert task["remind_before_min"] == 120 and task["source"] == "manual"
    assert [s["text"] for s in task["steps"]] == ["Entities", "Relations", "Draw"]
    assert (task["steps_done"], task["steps_total"]) == (0, 3)


def test_FR03_defaults_and_reminder_off(client: TestClient, me: H) -> None:
    default = add_task(client, me)
    assert default["priority"] == "medium" and default["remind_before_min"] == 60
    off = add_task(client, me, remind_before_min=None)
    assert off["remind_before_min"] is None


def test_FR03_title_is_required(client: TestClient, me: H) -> None:
    assert client.post("/tasks", json={}, headers=me).status_code == 422
    assert client.post("/tasks", json={"title": "   "}, headers=me).status_code == 422


def test_FR03_rejects_bad_values(client: TestClient, me: H) -> None:
    bad = [
        {"title": "x", "due_at": "2026-12-20T10:00:00"},  # no timezone
        {"title": "x", "priority": "urgent"},
        {"title": "x", "subject_id": 999},
        {"title": "x", "remind_before_min": -5},
    ]
    for body in bad:
        assert client.post("/tasks", json=body, headers=me).status_code == 422, body


def test_FR03_cannot_use_another_students_subject(client: TestClient, me: H, other: H) -> None:
    theirs = add_subject(client, other, "Theirs")
    resp = client.post("/tasks", json={"title": "x", "subject_id": theirs["id"]}, headers=me)
    assert resp.status_code == 422


# ---- FR-04 edit and delete -----------------------------------------------------
def test_FR04_edit_task_fields(client: TestClient, me: H) -> None:
    subject = add_subject(client, me, "Math")
    task = add_task(client, me, subject_id=subject["id"], note="old", due_at="2026-12-20T10:00:00+00:00")
    resp = client.patch(
        f"/tasks/{task['id']}",
        json={"title": "New title", "priority": "low", "subject_id": None, "due_at": None, "note": None},
        headers=me,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "New title" and body["priority"] == "low"
    assert body["subject"] is None and body["due_at"] is None and body["note"] is None


def test_FR04_edit_leaves_unsent_fields_alone(client: TestClient, me: H) -> None:
    task = add_task(client, me, note="keep me", priority="high")
    body = client.patch(f"/tasks/{task['id']}", json={"title": "Renamed"}, headers=me).json()
    assert body["note"] == "keep me" and body["priority"] == "high"


def test_FR04_title_cannot_be_cleared(client: TestClient, me: H) -> None:
    task = add_task(client, me)
    assert client.patch(f"/tasks/{task['id']}", json={"title": None}, headers=me).status_code == 422


def test_FR04_delete_task_and_its_steps(client: TestClient, me: H) -> None:
    task = add_task(client, me, steps=["a", "b"])
    step_id = task["steps"][0]["id"]
    assert client.delete(f"/tasks/{task['id']}", headers=me).status_code == 204
    assert client.get(f"/tasks/{task['id']}", headers=me).status_code == 404
    assert client.patch(f"/steps/{step_id}", json={"done": True}, headers=me).status_code == 404


# ---- FR-05 mark done -------------------------------------------------------------
def test_FR05_mark_done_records_done_at_and_moves_tab(client: TestClient, me: H) -> None:
    task = add_task(client, me, title="Lab 3")
    done = client.patch(f"/tasks/{task['id']}", json={"status": "done"}, headers=me).json()
    assert done["status"] == "done" and done["done_at"] is not None
    assert titles(client, me, tab="done") == ["Lab 3"]
    assert titles(client, me, tab="upcoming") == []

    again = client.patch(f"/tasks/{task['id']}", json={"status": "done"}, headers=me).json()
    assert again["done_at"] == done["done_at"]  # marking twice keeps the first time

    undone = client.patch(f"/tasks/{task['id']}", json={"status": "todo"}, headers=me).json()
    assert undone["status"] == "todo" and undone["done_at"] is None


# ---- FR-06 steps -----------------------------------------------------------------
def test_FR06_add_tick_remove_steps_with_progress(client: TestClient, me: H) -> None:
    task = add_task(client, me, steps=["Read", "Outline"])
    third = client.post(f"/tasks/{task['id']}/steps", json={"text": "Draft"}, headers=me).json()
    fourth = client.post(f"/tasks/{task['id']}/steps", json={"text": "Submit"}, headers=me).json()
    assert (third["position"], fourth["position"]) == (2, 3)

    for step in (task["steps"][0], third):
        resp = client.patch(f"/steps/{step['id']}", json={"done": True}, headers=me)
        assert resp.status_code == 200 and resp.json()["done"] is True

    body = client.get(f"/tasks/{task['id']}", headers=me).json()
    assert (body["steps_done"], body["steps_total"]) == (2, 4)  # "2 of 4"

    assert client.delete(f"/steps/{fourth['id']}", headers=me).status_code == 204
    body = client.get(f"/tasks/{task['id']}", headers=me).json()
    assert [s["text"] for s in body["steps"]] == ["Read", "Outline", "Draft"]
    assert (body["steps_done"], body["steps_total"]) == (2, 3)


def test_FR06_rename_step_and_reject_empty(client: TestClient, me: H) -> None:
    task = add_task(client, me, steps=["Old"])
    step_id = task["steps"][0]["id"]
    assert client.patch(f"/steps/{step_id}", json={"text": "New"}, headers=me).json()["text"] == "New"
    assert client.patch(f"/steps/{step_id}", json={"text": " "}, headers=me).status_code == 422
    assert client.post(f"/tasks/{task['id']}/steps", json={"text": ""}, headers=me).status_code == 422


# ---- FR-07 subjects --------------------------------------------------------------
def test_FR07_add_list_and_reject_duplicate_subject(client: TestClient, me: H) -> None:
    add_subject(client, me, "Networking")
    add_subject(client, me, "AI")
    assert client.post("/subjects", json={"name": "networking"}, headers=me).status_code == 409
    names = [s["name"] for s in client.get("/subjects", headers=me).json()]
    assert names == ["AI", "Networking"]


def test_FR07_delete_subject_moves_tasks_to_no_subject(client: TestClient, me: H) -> None:
    subject = add_subject(client, me, "Web Dev")
    task = add_task(client, me, subject_id=subject["id"])
    assert client.delete(f"/subjects/{subject['id']}", headers=me).status_code == 204
    after = client.get(f"/tasks/{task['id']}", headers=me)
    assert after.status_code == 200  # the task survives
    assert after.json()["subject"] is None  # the UI shows "No subject"
    assert client.get("/subjects", headers=me).json() == []


def test_FR07_subject_color_must_be_hex(client: TestClient, me: H) -> None:
    resp = client.post("/subjects", json={"name": "Art", "color": "red"}, headers=me)
    assert resp.status_code == 422


# ---- FR-16 search -----------------------------------------------------------------
def test_FR16_search_tasks_by_title(client: TestClient, me: H) -> None:
    for title in ("Database lab", "Network quiz", "database report", "100% done?"):
        add_task(client, me, title=title)
    assert sorted(titles(client, me, q="database")) == ["Database lab", "database report"]
    assert titles(client, me, q="%") == ["100% done?"]  # % is literal, not a wildcard
    assert titles(client, me, q="zzz") == []


# ---- isolation between students ----------------------------------------------------
def test_students_cannot_see_or_change_each_others_data(client: TestClient, me: H, other: H) -> None:
    task = add_task(client, me, steps=["secret step"])
    subject = add_subject(client, me, "Mine")
    step_id = task["steps"][0]["id"]

    assert titles(client, other) == []
    assert client.get(f"/tasks/{task['id']}", headers=other).status_code == 404
    assert client.patch(f"/tasks/{task['id']}", json={"title": "x"}, headers=other).status_code == 404
    assert client.delete(f"/tasks/{task['id']}", headers=other).status_code == 404
    assert client.post(f"/tasks/{task['id']}/steps", json={"text": "x"}, headers=other).status_code == 404
    assert client.patch(f"/steps/{step_id}", json={"done": True}, headers=other).status_code == 404
    assert client.delete(f"/steps/{step_id}", headers=other).status_code == 404
    assert client.delete(f"/subjects/{subject['id']}", headers=other).status_code == 404
    assert client.get("/tasks/counts", headers=other).json()["upcoming"] == 0
