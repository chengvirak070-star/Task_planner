"""tasks.reminded_at, users.summary_sent_on: so reminders and summaries are sent once

Revision ID: 0003_scheduler_marks
Revises: 0002_reminder_optional
Create Date: 2026-12-14
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_scheduler_marks"
down_revision: str | None = "0002_reminder_optional"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("summary_sent_on", sa.Date, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("summary_sent_on")
    with op.batch_alter_table("tasks") as batch:
        batch.drop_column("reminded_at")
