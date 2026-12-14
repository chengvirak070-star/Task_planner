"""Imports (FR-08, FR-12): ML reads the homework, the student checks a card, and only
Save (or saving the Mini App's pre-filled form) creates a task (NFR-03).

Bot endpoints (bot secret):  POST /bot/imports/text, POST /bot/imports/image, POST /bot/imports/pdf,
                             POST /bot/imports/{id}/save|cancel
Mini App endpoint (initData): GET /imports/{id}  -> pre-fills the Add Task screen
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth import current_user, require_bot
from app.config import get_settings
from app.crud import get_or_create_user
from app.db import get_db
from app.ml.extract import SubjectRef
from app.ml.pipeline import ImportResult, run_image_import, run_pdf_import, run_text_import
from app.models import Import, Step, Subject, Task, User
from app.schemas import BotImportActionIn, BotTextImportIn, ImportOut, SubjectOut, TaskOut
from app.timeutil import as_utc, utcnow

MAX_IMPORTS_PER_HOUR = 10
MAX_FILE_BYTES = 20 * 1024 * 1024  # section 7: files over 20 MB are refused
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
PDF_TYPES = {"application/pdf": ".pdf"}

bot_router = APIRouter(prefix="/bot/imports", tags=["imports"], dependencies=[Depends(require_bot)])
router = APIRouter(prefix="/imports", tags=["imports"])


# ---- storage helpers ------------------------------------------------------------------
def result_to_json(result: ImportResult) -> dict[str, Any]:
    return {
        "ok": result.ok,
        "kind": result.kind,
        "title": result.title,
        "subject_id": result.subject.id if result.subject else None,
        "due_at": result.due_at.isoformat() if result.due_at else None,
        "status": result.status,
        "steps": result.steps,
        "flagged": result.flagged,
        "confidence": result.confidence,
    }


def import_out(db: Session, imp: Import, user: User) -> ImportOut:
    fields = imp.fields_json or {}
    subject = owned_subject(db, user, fields.get("subject_id"))
    due = fields.get("due_at")
    return ImportOut(
        id=imp.id,
        ok=bool(fields.get("ok")),
        kind=fields.get("kind", imp.file_type),
        title=fields.get("title"),
        subject=SubjectOut.model_validate(subject) if subject else None,
        due_at=as_utc(datetime.fromisoformat(due)) if due else None,
        status=fields.get("status", "todo"),
        steps=list(fields.get("steps", [])),
        flagged=list(fields.get("flagged", [])),
        confidence=dict(fields.get("confidence", {})),
        accepted=imp.accepted,
        timezone=user.timezone,
    )


def owned_subject(db: Session, user: User, subject_id: int | None) -> Subject | None:
    """The import's subject, unless it was deleted since the import was read."""
    if not subject_id:
        return None
    return db.scalar(select(Subject).where(Subject.id == subject_id, Subject.user_id == user.id))


def check_rate_limit(db: Session, user: User) -> None:
    since = utcnow() - timedelta(hours=1)
    recent = db.scalar(
        select(func.count()).select_from(Import).where(Import.user_id == user.id, Import.created_at >= since)
    )
    if (recent or 0) >= MAX_IMPORTS_PER_HOUR:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many imports this hour")


def get_import_for(db: Session, import_id: int, user: User) -> Import:
    imp = db.scalar(select(Import).where(Import.id == import_id, Import.user_id == user.id))
    if imp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "import not found")
    return imp


def user_by_telegram_id(db: Session, telegram_id: int) -> User:
    user = db.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "import not found")
    return user


def claim_import(db: Session, imp: Import, accepted: str) -> None:
    """Mark the import once. A second Save/Edit/Cancel gets 409, so no duplicate tasks."""
    claimed = db.execute(
        update(Import).where(Import.id == imp.id, Import.accepted.is_(None)).values(accepted=accepted)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "import already handled")


def task_from_import(db: Session, imp: Import, user: User) -> Task:
    fields = imp.fields_json or {}
    if not fields.get("title"):
        raise HTTPException(422, "import has no title; edit it first")
    done = fields.get("status") == "done"  # FR-13: "Turned in" is saved as done
    subject = owned_subject(db, user, fields.get("subject_id"))
    return Task(
        user_id=user.id,
        subject_id=subject.id if subject else None,
        title=fields["title"][:300],
        due_at=datetime.fromisoformat(fields["due_at"]) if fields.get("due_at") else None,
        status="done" if done else "todo",
        done_at=utcnow() if done else None,
        source=fields.get("kind", "text"),
        steps=[Step(text=text[:500], position=i) for i, text in enumerate(fields.get("steps", [])[:50])],
    )


def subject_refs(db: Session, user: User) -> list[SubjectRef]:
    return [SubjectRef(s.id, s.name) for s in db.scalars(select(Subject).where(Subject.user_id == user.id))]


def store_import(db: Session, user: User, file_type: str, result: ImportResult) -> ImportOut:
    """Keep what ML read (imports table only: never tasks, NFR-03) and return the card."""
    imp = Import(
        user_id=user.id,
        file_type=file_type,
        raw_text=result.raw_text,
        fields_json=result_to_json(result),
        confidence=result.overall_confidence,
        created_at=utcnow(),
    )
    db.add(imp)
    db.commit()
    return import_out(db, imp, user)


# ---- bot endpoints ---------------------------------------------------------------------
@bot_router.post("/text", response_model=ImportOut, status_code=status.HTTP_201_CREATED)
def import_text(body: BotTextImportIn, db: Session = Depends(get_db)) -> ImportOut:
    """FR-08: a typed or forwarded message becomes a task card. Nothing is saved to tasks."""
    user = get_or_create_user(db, body.telegram_id, body.name)
    check_rate_limit(db, user)
    result = run_text_import(body.text, subjects=subject_refs(db, user), timezone=user.timezone)
    return store_import(db, user, "text", result)


async def read_file_body(request: Request, allowed: dict[str, str]) -> tuple[bytes, str]:
    """The raw file bytes (the bot posts the file as the body), refusing anything over 20 MB."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in allowed:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"expected one of {sorted(allowed)}")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_FILE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "file is over 20 MB")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "file is over 20 MB")
    if not data:
        raise HTTPException(422, "empty file")
    return bytes(data), allowed[content_type]


def import_file_sync(
    db: Session, telegram_id: int, name: str, data: bytes, suffix: str, file_type: str
) -> ImportOut:
    """Write the upload to a temp file, run the pipeline on it, keep the card."""
    user = get_or_create_user(db, telegram_id, name)
    check_rate_limit(db, user)
    run = run_pdf_import if file_type == "pdf" else run_image_import
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        result = run(
            path,
            subjects=subject_refs(db, user),
            timezone=user.timezone,
            weights_path=get_settings().detect_weights,
        )
    finally:
        os.unlink(path)
    return store_import(db, user, file_type, result)


@bot_router.post("/image", response_model=ImportOut, status_code=status.HTTP_201_CREATED)
async def import_image(
    request: Request,
    telegram_id: int = Query(..., gt=0),
    name: str = Query("", max_length=200),
    db: Session = Depends(get_db),
) -> ImportOut:
    """FR-09 / FR-11: a screenshot or photo is read by ML and becomes a task card."""
    data, suffix = await read_file_body(request, IMAGE_TYPES)
    # OCR takes seconds of CPU: run it off the event loop so other requests keep flowing.
    return await run_in_threadpool(import_file_sync, db, telegram_id, name, data, suffix, "image")


@bot_router.post("/pdf", response_model=ImportOut, status_code=status.HTTP_201_CREATED)
async def import_pdf(
    request: Request,
    telegram_id: int = Query(..., gt=0),
    name: str = Query("", max_length=200),
    db: Session = Depends(get_db),
) -> ImportOut:
    """FR-10: a PDF gives title, due date and numbered parts as steps."""
    data, suffix = await read_file_body(request, PDF_TYPES)
    return await run_in_threadpool(import_file_sync, db, telegram_id, name, data, suffix, "pdf")


@bot_router.post("/{import_id}/save", response_model=TaskOut)
def save_import(import_id: int, body: BotImportActionIn, db: Session = Depends(get_db)) -> Task:
    """FR-12 Save: create the task and set imports.accepted = 'yes'."""
    user = user_by_telegram_id(db, body.telegram_id)
    imp = get_import_for(db, import_id, user)
    task = task_from_import(db, imp, user)
    claim_import(db, imp, "yes")
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


@bot_router.post("/{import_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_import(import_id: int, body: BotImportActionIn, db: Session = Depends(get_db)) -> None:
    """FR-12 Cancel: set imports.accepted = 'cancelled'."""
    user = user_by_telegram_id(db, body.telegram_id)
    claim_import(db, get_import_for(db, import_id, user), "cancelled")
    db.commit()


# ---- Mini App endpoint -----------------------------------------------------------------
@router.get("/{import_id}", response_model=ImportOut)
def read_import(import_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ImportOut:
    """FR-12 Edit: the Add Task screen opens pre-filled from this."""
    return import_out(db, get_import_for(db, import_id, user), user)
