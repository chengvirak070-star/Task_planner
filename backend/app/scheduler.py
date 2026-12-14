"""APScheduler jobs, inside the backend process (CLAUDE.md section 2):

- FR-14 reminders: every minute, tasks whose reminder time has come get one message.
- FR-15 daily summary: at 20:00 local time, the list of tomorrow's tasks.
- NFR-07 cleanup: daily, imports (and their files) older than 7 days are deleted.

The job bodies are plain functions that take a session, a sender and "now", so tests run them
directly. Messages go straight to the Telegram Bot API; the bot process isn't involved.
Run one backend worker only, or reminders would be sent once per worker.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from html import escape
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import messages
from app.config import get_settings
from app.models import Import, Task, User
from app.timeutil import as_utc, user_zone, utcnow

log = logging.getLogger(__name__)

MAX_REMIND_MIN = 7 * 24 * 60
SUMMARY_HOUR = 20
SUMMARY_WINDOW = timedelta(hours=1)  # if the server was asleep at 20:00, still send until 21:00
IMPORT_MAX_AGE = timedelta(days=7)


# ---- sending ------------------------------------------------------------------------------
class Sender(Protocol):
    def __call__(self, chat_id: int, text: str) -> bool:
        """True when finished with this message (sent, or refused for good, e.g. bot blocked).
        False when worth retrying later (network error, Telegram overloaded)."""
        ...


@dataclass
class TelegramSender:
    token: str
    timeout: float = 10.0

    def __call__(self, chat_id: int, text: str) -> bool:
        body = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode()
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout):
                return True
        except urllib.error.HTTPError as err:
            # 400/403: chat gone or bot blocked -> don't retry. 429/5xx -> retry next run.
            log.warning("telegram refused message to %s: HTTP %s", chat_id, err.code)
            return err.code < 500 and err.code != 429
        except Exception as err:  # never log the URL: it contains the bot token
            log.warning("could not reach telegram: %s", type(err).__name__)
            return False


def local(dt: datetime, tz_name: str) -> datetime:
    return as_utc(dt).astimezone(user_zone(tz_name))


def format_due(dt: datetime, tz_name: str) -> str:
    return local(dt, tz_name).strftime("%a %d %b, %H:%M")


# ---- FR-14 reminders ------------------------------------------------------------------------
def reminder_due(task: Task, now: datetime) -> bool:
    if task.status != "todo" or task.due_at is None or task.remind_before_min is None:
        return False
    due = as_utc(task.due_at)
    window_start = due - timedelta(minutes=task.remind_before_min)
    if not (window_start <= now < due):
        return False
    # Already reminded for this due date? (Moving the due date later opens a new window.)
    return task.reminded_at is None or as_utc(task.reminded_at) < window_start


def send_reminders(db: Session, send: Sender, now: datetime | None = None) -> int:
    now = as_utc(now or utcnow())
    rows = db.execute(
        select(Task, User)
        .join(User, Task.user_id == User.id)
        .where(
            Task.status == "todo",
            Task.remind_before_min.is_not(None),
            Task.due_at > now,
            Task.due_at <= now + timedelta(minutes=MAX_REMIND_MIN),
        )
    ).all()
    sent = 0
    for task, user in rows:
        if not reminder_due(task, now):
            continue
        text = messages.REMINDER.format(title=escape(task.title), due=format_due(task.due_at, user.timezone))
        if send(user.telegram_id, text):
            task.reminded_at = now
            sent += 1
    db.commit()
    return sent


# ---- FR-15 daily summary -------------------------------------------------------------------
def summary_text(tasks: list[Task], tz_name: str) -> str:
    lines = [messages.SUMMARY_HEADER]
    for task in tasks:
        when = local(task.due_at, tz_name).strftime("%H:%M") if task.due_at else ""
        subject = f" ({escape(task.subject.name)})" if task.subject else ""
        lines.append(messages.SUMMARY_LINE.format(time=when, title=escape(task.title), subject=subject))
    return "\n".join(lines)


def tomorrow_bounds(tz_name: str, today: date) -> tuple[datetime, datetime]:
    zone = user_zone(tz_name)
    start = datetime.combine(today + timedelta(days=1), time(0), tzinfo=zone)
    return as_utc(start), as_utc(start + timedelta(days=1))


def send_daily_summaries(db: Session, send: Sender, now: datetime | None = None) -> int:
    """Each user once per local day, between 20:00 and 21:00. Users with nothing due
    tomorrow get no message (marked done for the day all the same)."""
    now = as_utc(now or utcnow())
    sent = 0
    for user in db.scalars(select(User).where(User.daily_summary_on.is_(True))):
        local_now = now.astimezone(user_zone(user.timezone))
        start = datetime.combine(local_now.date(), time(SUMMARY_HOUR), tzinfo=local_now.tzinfo)
        if not (start <= local_now < start + SUMMARY_WINDOW) or user.summary_sent_on == local_now.date():
            continue
        begin, end = tomorrow_bounds(user.timezone, local_now.date())
        tasks = list(
            db.scalars(
                select(Task)
                .where(Task.user_id == user.id, Task.status == "todo", Task.due_at >= begin, Task.due_at < end)
                .order_by(Task.due_at)
            ).unique()
        )
        if tasks and not send(user.telegram_id, summary_text(tasks, user.timezone)):
            continue  # retry on the next run inside the window
        user.summary_sent_on = local_now.date()
        sent += 1 if tasks else 0
    db.commit()
    return sent


# ---- NFR-07 cleanup ------------------------------------------------------------------------
def delete_nothing(_file_url: str) -> None:
    """Uploads aren't kept in Storage yet (see PROGRESS.md), so there are no files to delete."""


def cleanup_imports(
    db: Session, now: datetime | None = None, delete_file: Callable[[str], None] = delete_nothing
) -> int:
    cutoff = as_utc(now or utcnow()) - IMPORT_MAX_AGE
    old = list(db.scalars(select(Import).where(Import.created_at < cutoff)))
    for imp in old:
        if imp.file_url:
            try:
                delete_file(imp.file_url)
            except Exception:
                log.exception("could not delete file of import %s; keeping the row to retry", imp.id)
                continue
        db.execute(delete(Import).where(Import.id == imp.id))
    db.commit()
    return len(old)


# ---- wiring ----------------------------------------------------------------------------------
def run_job(job: Callable[[Session], int], name: str) -> None:
    from app.db import get_sessionmaker

    try:
        with get_sessionmaker()() as db:
            count = job(db)
        if count:
            log.info("%s: %s", name, count)
    except Exception:
        log.exception("scheduler job %s failed", name)


def start_scheduler():  # -> BackgroundScheduler
    from apscheduler.schedulers.background import BackgroundScheduler

    settings = get_settings()
    send = TelegramSender(settings.telegram_bot_token)
    scheduler = BackgroundScheduler(timezone=settings.default_tz)
    scheduler.add_job(run_job, "interval", minutes=1, args=[lambda db: send_reminders(db, send), "reminders"])
    scheduler.add_job(
        run_job, "interval", minutes=5, args=[lambda db: send_daily_summaries(db, send), "daily summary"]
    )
    scheduler.add_job(run_job, "cron", hour=3, minute=0, args=[cleanup_imports, "cleanup"])
    scheduler.start()
    return scheduler
