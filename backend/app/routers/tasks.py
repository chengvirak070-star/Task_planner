"""Tasks: tabs with counts (FR-02), add (FR-03), edit/delete (FR-04), done (FR-05), search (FR-16).

Tabs, in the user's timezone:
- today:    not done, due before the end of today (overdue included)
- upcoming: not done, due later, or no due date
- done:     done, newest first
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import ColumnElement, Select, and_, func, null, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import current_user
from app.db import get_db
from app.models import Step, Subject, Task, User
from app.routers.imports import claim_import, get_import_for
from app.schemas import Tab, TaskCounts, TaskCreate, TaskOut, TaskPatch
from app.timeutil import local_day_bounds, utcnow

router = APIRouter(prefix="/tasks", tags=["tasks"])


# ---- helpers ---------------------------------------------------------------------
def tab_filter(tab: Tab, end_of_today: datetime) -> ColumnElement[bool]:
    if tab == "done":
        return Task.status == "done"
    if tab == "today":
        return and_(Task.status == "todo", Task.due_at.is_not(None), Task.due_at < end_of_today)
    return and_(Task.status == "todo", or_(Task.due_at.is_(None), Task.due_at >= end_of_today))


def tab_order(tab: Tab) -> tuple[ColumnElement, ...]:
    if tab == "done":
        return (Task.done_at.desc(), Task.id.desc())
    return (Task.due_at.asc().nulls_last(), Task.id.asc())


def title_search(q: str) -> ColumnElement[bool]:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return Task.title.ilike(f"%{escaped}%", escape="\\")


def owned_task_query(user: User) -> Select[tuple[Task]]:
    return select(Task).where(Task.user_id == user.id).options(selectinload(Task.steps))


def get_owned_task(db: Session, user: User, task_id: int) -> Task:
    task = db.scalar(owned_task_query(user).where(Task.id == task_id))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found")
    return task


def check_subject(db: Session, user: User, subject_id: int | None) -> None:
    if subject_id is None:
        return
    owned = db.scalar(select(Subject.id).where(Subject.id == subject_id, Subject.user_id == user.id))
    if owned is None:
        raise HTTPException(422, "unknown subject")


def set_status(task: Task, new_status: str) -> None:
    """FR-05: done records done_at; back to todo clears it."""
    if new_status == "done" and task.status != "done":
        task.done_at = utcnow()
    elif new_status == "todo":
        task.done_at = None
    task.status = new_status


def count(db: Session, *conditions: ColumnElement[bool]) -> int:
    return db.scalar(select(func.count()).select_from(Task).where(*conditions)) or 0


# ---- routes ----------------------------------------------------------------------
@router.get("", response_model=list[TaskOut])
def list_tasks(
    tab: Tab | None = None,
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[Task]:
    query = owned_task_query(user)
    if tab is not None:
        _, end_of_today = local_day_bounds(user.timezone)
        query = query.where(tab_filter(tab, end_of_today)).order_by(*tab_order(tab))
    else:
        query = query.order_by(Task.id.desc())
    if q and q.strip():
        query = query.where(title_search(q.strip()))
    return list(db.scalars(query))


@router.get("/counts", response_model=TaskCounts)
def task_counts(user: User = Depends(current_user), db: Session = Depends(get_db)) -> TaskCounts:
    start, end = local_day_bounds(user.timezone)
    mine = Task.user_id == user.id
    return TaskCounts(
        today=count(db, mine, tab_filter("today", end)),
        upcoming=count(db, mine, tab_filter("upcoming", end)),
        done=count(db, mine, tab_filter("done", end)),
        done_today=count(db, mine, Task.status == "done", Task.done_at >= start),
    )


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def add_task(body: TaskCreate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Task:
    check_subject(db, user, body.subject_id)
    source = "manual"
    if body.import_id is not None:  # FR-12 Edit: saved from the pre-filled form
        imp = get_import_for(db, body.import_id, user)
        source = (imp.fields_json or {}).get("kind", "text")
        claim_import(db, imp, "edited")
    task = Task(
        user_id=user.id,
        subject_id=body.subject_id,
        title=body.title,
        note=body.note,
        due_at=body.due_at,
        priority=body.priority,
        # null() forces NULL (reminder off); a plain None would get the DB default of 60
        remind_before_min=null() if body.remind_before_min is None else body.remind_before_min,
        source=source,
        status=body.status,
        done_at=utcnow() if body.status == "done" else None,
        steps=[Step(text=text, position=i) for i, text in enumerate(body.steps)],
    )
    db.add(task)
    db.commit()
    return get_owned_task(db, user, task.id)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Task:
    return get_owned_task(db, user, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
def edit_task(
    task_id: int, body: TaskPatch, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Task:
    task = get_owned_task(db, user, task_id)
    changes = body.model_dump(exclude_unset=True)
    for field in ("title", "priority", "status"):
        if field in changes and changes[field] is None:
            raise HTTPException(422, f"{field} cannot be null")
    if "subject_id" in changes:
        check_subject(db, user, changes["subject_id"])
    new_status = changes.pop("status", None)
    for field, value in changes.items():
        setattr(task, field, value)
    if new_status is not None:
        set_status(task, new_status)
    db.commit()
    db.expire_all()
    return get_owned_task(db, user, task_id)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    """FR-04. The confirmation prompt lives in the Mini App; the API deletes at once."""
    db.delete(get_owned_task(db, user, task_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
