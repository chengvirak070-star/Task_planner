"""SQLAlchemy models for the 5 tables in CLAUDE.md section 4."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Date,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

JsonB = JSON().with_variant(JSONB(), "postgresql")
TZDateTime = DateTime(timezone=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Asia/Phnom_Penh", server_default="Asia/Phnom_Penh"
    )
    daily_summary_on: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # Local date of the last 20:00 summary (FR-15), so a restart never sends it twice.
    summary_sent_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, server_default=func.now())


class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#2563EB", server_default="#2563EB")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("priority IN ('low','medium','high')", name="ck_tasks_priority"),
        CheckConstraint("status IN ('todo','done')", name="ck_tasks_status"),
        CheckConstraint(
            "source IN ('manual','text','screenshot','pdf','handwriting')", name="ck_tasks_source"
        ),
        Index("ix_tasks_user_status", "user_id", "status"),
        Index("ix_tasks_due_at", "due_at"),
        Index("ix_tasks_subject_id", "subject_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="medium", server_default="medium")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="todo", server_default="todo")
    done_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    # NULL = reminder switched off
    remind_before_min: Mapped[int | None] = mapped_column(Integer, nullable=True, default=60, server_default="60")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual", server_default="manual")
    # When the FR-14 reminder went out. A later due date opens a new reminder window.
    reminded_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    subject: Mapped[Subject | None] = relationship(lazy="joined")
    steps: Mapped[list[Step]] = relationship(
        back_populates="task", cascade="all, delete-orphan", passive_deletes=True, order_by="Step.position"
    )


class Step(Base):
    __tablename__ = "steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    task: Mapped[Task] = relationship(back_populates="steps")


class Import(Base):
    __tablename__ = "imports"
    __table_args__ = (
        CheckConstraint(
            "accepted IS NULL OR accepted IN ('yes','edited','cancelled')", name="ck_imports_accepted"
        ),
        Index("ix_imports_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)
    file_url: Mapped[str | None] = mapped_column(Text)
    raw_text: Mapped[str | None] = mapped_column(Text)
    fields_json: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    confidence: Mapped[float | None] = mapped_column(Float)
    accepted: Mapped[str | None] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, server_default=func.now())
