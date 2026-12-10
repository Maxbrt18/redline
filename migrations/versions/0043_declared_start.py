"""Keeps the start the coach declares for an athlete without a volume to start from, and
lets a turn stage it.

Revision ID: 0043
Revises: 0042
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

KINDS_BEFORE = (
    "observation.add", "activity.link", "measurement.complete", "measurement.hr_doubt",
    "exposure.upsert", "plan.revise", "daily.upsert", "capability.evaluate", "thread.upsert",
    "question.review", "question.ask", "deadline.upsert", "session.start", "session.match",
    "proactive.angle", "gear.upsert", "prediction.upsert", "correction.register",
    "permit.seal", "plan.propose", "effort.upsert", "break.upsert", "observation.remove",
    "cycle.propose", "cycle.level", "cycle.defer")
KINDS_AFTER = (*KINDS_BEFORE, "cycle.start")


def _kinds(kinds: tuple[str, ...]) -> None:
    op.drop_constraint("ck_turn_commands_kind", "turn_commands", schema="redline")
    op.create_check_constraint(
        "ck_turn_commands_kind", "turn_commands",
        "kind IN (" + ",".join(f"'{kind}'" for kind in kinds) + ") OR "
        "(kind = 'proactive_message.add' AND applied_at IS NOT NULL)", schema="redline")


def upgrade() -> None:
    op.create_table(
        "declared_starts",
        sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"),
                  primary_key=True),
        sa.Column("declared_on", sa.Date, primary_key=True),
        sa.Column("start_km", sa.Numeric(5, 1), nullable=False),
        sa.Column("start_long_km", sa.Numeric(5, 1), nullable=False),
        sa.Column("decision", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("timezone('utc', now())")),
        sa.CheckConstraint("start_km > 0 AND start_long_km > 0 AND start_long_km <= start_km",
                           name="ck_declared_starts_km"),
        schema="redline",
    )
    _kinds(KINDS_AFTER)


def downgrade() -> None:
    _kinds(KINDS_BEFORE)
    op.drop_table("declared_starts", schema="redline")
