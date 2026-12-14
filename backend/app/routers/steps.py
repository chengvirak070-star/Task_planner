"""Steps inside a task (FR-06): add, tick, rename, remove. Progress is on TaskOut."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.models import Step, Task, User
from app.routers.tasks import get_owned_task
from app.schemas import StepIn, StepOut, StepPatch

router = APIRouter(tags=["steps"])


def get_owned_step(db: Session, user: User, step_id: int) -> Step:
    step = db.scalar(
        select(Step).join(Task, Step.task_id == Task.id).where(Step.id == step_id, Task.user_id == user.id)
    )
    if step is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "step not found")
    return step


@router.post("/tasks/{task_id}/steps", response_model=StepOut, status_code=status.HTTP_201_CREATED)
def add_step(
    task_id: int, body: StepIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Step:
    task = get_owned_task(db, user, task_id)
    last = db.scalar(select(func.max(Step.position)).where(Step.task_id == task.id))
    step = Step(task_id=task.id, text=body.text, position=(last + 1) if last is not None else 0)
    db.add(step)
    db.commit()
    db.refresh(step)
    return step


@router.patch("/steps/{step_id}", response_model=StepOut)
def edit_step(
    step_id: int, body: StepPatch, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Step:
    step = get_owned_step(db, user, step_id)
    if body.text is not None:
        step.text = body.text
    if body.done is not None:
        step.done = body.done
    db.commit()
    db.refresh(step)
    return step


@router.delete("/steps/{step_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_step(step_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    db.delete(get_owned_step(db, user, step_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
