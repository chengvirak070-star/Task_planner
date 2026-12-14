"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
)

from app.timeutil import as_utc

Priority = Literal["low", "medium", "high"]
Status = Literal["todo", "done"]
Tab = Literal["today", "upcoming", "done"]

# Inputs must carry a timezone; everything is stored and returned in UTC.
UtcIn = Annotated[AwareDatetime, AfterValidator(as_utc)]
UtcOut = Annotated[datetime, AfterValidator(as_utc)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
SubjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
StepText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Note = Annotated[str, StringConstraints(max_length=5000)]
# Minutes before due time; None = reminder off. Max one week.
RemindMin = Annotated[int, Field(ge=0, le=7 * 24 * 60)]


# ---- users -----------------------------------------------------------------
class BotUserIn(BaseModel):
    telegram_id: int
    name: str = Field(default="", max_length=255)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    telegram_id: int
    name: str
    timezone: str
    daily_summary_on: bool
    created_at: UtcOut


class HealthOut(BaseModel):
    status: str
    database: str


# ---- subjects ----------------------------------------------------------------
class SubjectIn(BaseModel):
    name: SubjectName
    color: Color = "#2563EB"


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    color: str


# ---- steps -------------------------------------------------------------------
class StepIn(BaseModel):
    text: StepText


class StepPatch(BaseModel):
    text: StepText | None = None
    done: bool | None = None


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    text: str
    done: bool
    position: int


# ---- tasks -------------------------------------------------------------------
class TaskCreate(BaseModel):
    title: Title
    subject_id: int | None = None
    due_at: UtcIn | None = None
    priority: Priority = "medium"
    note: Note | None = None
    remind_before_min: RemindMin | None = 60
    steps: list[StepText] = Field(default_factory=list, max_length=50)
    # Set when the student saves an import from the Mini App's Edit screen (FR-12).
    import_id: int | None = None
    # An import read as "Turned in" is created as done (FR-13).
    status: Status = "todo"


class TaskPatch(BaseModel):
    """Only the fields sent are changed. Send `null` to clear subject, due date, note or reminder."""

    title: Title | None = None
    subject_id: int | None = None
    due_at: UtcIn | None = None
    priority: Priority | None = None
    note: Note | None = None
    remind_before_min: RemindMin | None = None
    status: Status | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    subject: SubjectOut | None
    due_at: UtcOut | None
    priority: Priority
    status: Status
    done_at: UtcOut | None
    remind_before_min: int | None
    note: str | None
    source: str
    steps: list[StepOut]
    created_at: UtcOut
    updated_at: UtcOut

    @computed_field  # type: ignore[prop-decorator]
    @property
    def steps_done(self) -> int:
        return sum(1 for s in self.steps if s.done)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def steps_total(self) -> int:
        return len(self.steps)


class TaskCounts(BaseModel):
    today: int
    upcoming: int
    done: int
    done_today: int


# ---- imports (FR-08, FR-12) ----------------------------------------------------------
ImportText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class BotTextImportIn(BaseModel):
    telegram_id: int
    name: str = Field(default="", max_length=255)
    text: ImportText


class BotImportActionIn(BaseModel):
    telegram_id: int


class ImportOut(BaseModel):
    """A task card: what ML read, before anything is saved (NFR-03)."""

    id: int
    ok: bool  # False: nothing could be read ("Couldn't read this, tap Edit to type it")
    kind: str
    title: str | None
    subject: SubjectOut | None
    due_at: UtcOut | None
    status: Status
    steps: list[str]
    flagged: list[str]  # low-confidence fields, returned empty so the UI can highlight them
    confidence: dict[str, float]
    accepted: str | None
    timezone: str
