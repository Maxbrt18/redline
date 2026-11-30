"""Keeps the week the athlete declares: the runs a week and the long run's weekdays.

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "week_settings",
        sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"),
                  primary_key=True),
        sa.Column("starts_on", sa.Date, primary_key=True),
        sa.Column("runs_per_week", sa.SmallInteger),
        sa.Column("long_run_weekdays", sa.ARRAY(sa.SmallInteger)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("timezone('utc', now())")),
        sa.CheckConstraint("runs_per_week IS NULL OR runs_per_week BETWEEN 1 AND 7",
                           name="ck_week_settings_runs"),
        sa.CheckConstraint(
            "long_run_weekdays IS NULL OR (cardinality(long_run_weekdays) BETWEEN 1 AND 7 AND "
            "1 <= ALL(long_run_weekdays) AND 7 >= ALL(long_run_weekdays))",
            name="ck_week_settings_long_run_weekdays"),
        schema="redline",
    )


def downgrade() -> None:
    op.drop_table("week_settings", schema="redline")
