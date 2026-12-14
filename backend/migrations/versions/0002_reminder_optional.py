"""tasks: reminder can be switched off (NULL), index subject_id

Revision ID: 0002_reminder_optional
Revises: 0001_initial
Create Date: 2026-12-14
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_reminder_optional"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.alter_column(
            "remind_before_min", existing_type=sa.Integer, nullable=True, existing_server_default="60"
        )
    op.create_index("ix_tasks_subject_id", "tasks", ["subject_id"])


def downgrade() -> None:
    op.drop_index("ix_tasks_subject_id", table_name="tasks")
    op.execute("UPDATE tasks SET remind_before_min = 60 WHERE remind_before_min IS NULL")
    with op.batch_alter_table("tasks") as batch:
        batch.alter_column(
            "remind_before_min", existing_type=sa.Integer, nullable=False, existing_server_default="60"
        )
