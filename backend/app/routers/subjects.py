"""Subjects (FR-07). Deleting a subject leaves its tasks with no subject (DB: ON DELETE SET NULL)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.models import Subject, User
from app.schemas import SubjectIn, SubjectOut

router = APIRouter(prefix="/subjects", tags=["subjects"])


@router.get("", response_model=list[SubjectOut])
def list_subjects(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[Subject]:
    return list(db.scalars(select(Subject).where(Subject.user_id == user.id).order_by(Subject.name)))


@router.post("", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def add_subject(
    body: SubjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Subject:
    duplicate = db.scalar(
        select(Subject.id).where(Subject.user_id == user.id, func.lower(Subject.name) == body.name.lower())
    )
    if duplicate is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "subject already exists")
    subject = Subject(user_id=user.id, name=body.name, color=body.color)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(
    subject_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Response:
    subject = db.scalar(select(Subject).where(Subject.id == subject_id, Subject.user_id == user.id))
    if subject is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "subject not found")
    db.delete(subject)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
