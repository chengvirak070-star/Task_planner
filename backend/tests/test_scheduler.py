"""Scheduler jobs (milestone 9): FR-14 reminders, FR-15 daily summary, NFR-07 cleanup."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app import scheduler
from app.models import Import, Subject, Task, User

# Monday 14 Dec 2026, 10:00 UTC = 17:00 in Phnom Penh (UTC+7)
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


class Outbox:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.sent: list[tuple[int, str]] = []

    def __call__(self, chat_id: int, text: str) -> bool:
        self.sent.append((chat_id, text))
        return self.ok


@pytest.fixture()
def db(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


@pytest.fixture()
def dara(db: Session) -> User:
    user = User(telegram_id=1001, name="Dara")
    db.add(user)
    db.commit()
    return user


def add_task(db: Session, user: User, due: datetime | None, **kwargs: object) -> Task:
    task = Task(user_id=user.id, title=kwargs.pop("title", "Lab 3"), due_at=due, **kwargs)
    db.add(task)
    db.commit()
    return task


# ---- FR-14 ----------------------------------------------------------------------------------
def test_FR14_reminder_sent_once_inside_window(db: Session, dara: User) -> None:
    add_task(db, dara, NOW + timedelta(minutes=45), title="Lab <3>")  # default: 60 min before
    out = Outbox()
    assert scheduler.send_reminders(db, out, NOW) == 1
    chat, text = out.sent[0]
    assert chat == 1001 and "Lab &lt;3&gt;" in text and "Mon 14 Dec, 17:45" in text
    assert scheduler.send_reminders(db, out, NOW + timedelta(minutes=1)) == 0  # not twice


def test_FR14_no_reminder_before_window_or_after_due(db: Session, dara: User) -> None:
    add_task(db, dara, NOW + timedelta(minutes=90))  # window opens in 30 min
    add_task(db, dara, NOW - timedelta(minutes=5))  # already overdue
    out = Outbox()
    assert scheduler.send_reminders(db, out, NOW) == 0
    assert scheduler.send_reminders(db, out, NOW + timedelta(minutes=30)) == 1


def test_FR14_custom_reminder_time(db: Session, dara: User) -> None:
    add_task(db, dara, NOW + timedelta(hours=20), remind_before_min=24 * 60)
    assert scheduler.send_reminders(db, Outbox(), NOW) == 1


def test_FR14_reminder_off_done_or_undated_send_nothing(db: Session, dara: User) -> None:
    soon = NOW + timedelta(minutes=10)
    task = add_task(db, dara, soon)
    task.remind_before_min = None
    add_task(db, dara, soon, status="done")
    add_task(db, dara, None)
    db.commit()
    assert scheduler.send_reminders(db, Outbox(), NOW) == 0


def test_FR14_moved_due_date_reminds_again(db: Session, dara: User) -> None:
    task = add_task(db, dara, NOW + timedelta(minutes=30))
    scheduler.send_reminders(db, Outbox(), NOW)
    task.due_at = NOW + timedelta(days=2)
    db.commit()
    later = NOW + timedelta(days=2) - timedelta(minutes=30)
    assert scheduler.send_reminders(db, Outbox(), later) == 1


def test_FR14_failed_send_is_retried(db: Session, dara: User) -> None:
    add_task(db, dara, NOW + timedelta(minutes=30))
    assert scheduler.send_reminders(db, Outbox(ok=False), NOW) == 0
    assert scheduler.send_reminders(db, Outbox(), NOW + timedelta(minutes=1)) == 1


# ---- FR-15 ----------------------------------------------------------------------------------
AT_20 = datetime(2026, 12, 14, 13, 0, tzinfo=UTC)  # 20:00 Phnom Penh
TOMORROW_9 = datetime(2026, 12, 15, 2, 0, tzinfo=UTC)  # Tue 09:00 Phnom Penh


def test_FR15_summary_lists_tomorrows_tasks_at_20(db: Session, dara: User) -> None:
    subject = Subject(user_id=dara.id, name="Networking", color="#2563EB")
    db.add(subject)
    db.commit()
    add_task(db, dara, TOMORROW_9, title="Lab 3", subject_id=subject.id)
    add_task(db, dara, TOMORROW_9 + timedelta(days=1), title="Later")  # Wednesday
    add_task(db, dara, TOMORROW_9, title="Finished", status="done")
    out = Outbox()
    assert scheduler.send_daily_summaries(db, out, AT_20 + timedelta(minutes=3)) == 1
    text = out.sent[0][1]
    assert "09:00 Lab 3 (Networking)" in text
    assert "Later" not in text and "Finished" not in text
    assert db.scalar(select(User.summary_sent_on)) == date(2026, 12, 14)
    assert scheduler.send_daily_summaries(db, out, AT_20 + timedelta(minutes=8)) == 0  # once a day


def test_FR15_not_sent_outside_20_to_21(db: Session, dara: User) -> None:
    add_task(db, dara, TOMORROW_9)
    out = Outbox()
    scheduler.send_daily_summaries(db, out, AT_20 - timedelta(minutes=5))
    scheduler.send_daily_summaries(db, out, AT_20 + timedelta(hours=1, minutes=1))
    assert out.sent == []


def test_FR15_summary_off_or_nothing_due_sends_nothing(db: Session, dara: User) -> None:
    out = Outbox()
    scheduler.send_daily_summaries(db, out, AT_20)  # nothing due tomorrow
    other = User(telegram_id=2002, name="Sokha", daily_summary_on=False)
    db.add(other)
    db.commit()
    add_task(db, other, TOMORROW_9)
    scheduler.send_daily_summaries(db, out, AT_20 + timedelta(days=1))
    assert out.sent == []


# ---- NFR-07 ---------------------------------------------------------------------------------
def test_NFR07_cleanup_deletes_imports_older_than_7_days(db: Session, dara: User) -> None:
    db.add_all(
        [
            Import(user_id=dara.id, file_type="image", file_url="u/old.jpg", created_at=NOW - timedelta(days=8)),
            Import(user_id=dara.id, file_type="text", created_at=NOW - timedelta(days=6)),
        ]
    )
    db.commit()
    deleted: list[str] = []
    assert scheduler.cleanup_imports(db, NOW, deleted.append) == 1
    assert deleted == ["u/old.jpg"]
    assert [i.file_type for i in db.scalars(select(Import))] == ["text"]


def test_NFR07_file_delete_failure_keeps_row(db: Session, dara: User) -> None:
    db.add(Import(user_id=dara.id, file_type="pdf", file_url="u/x.pdf", created_at=NOW - timedelta(days=9)))
    db.commit()

    def broken(_url: str) -> None:
        raise OSError("storage down")

    scheduler.cleanup_imports(db, NOW, broken)
    assert db.scalar(select(Import.file_url)) == "u/x.pdf"


def test_telegram_sender_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("no network")

    monkeypatch.setattr(scheduler.urllib.request, "urlopen", boom)
    assert scheduler.TelegramSender("123:SECRET")(1001, "hi") is False
