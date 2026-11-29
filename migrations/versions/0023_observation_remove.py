"""Lets a turn remove an observation, and accepts the cycle commands a turn may stage.

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

KINDS_BEFORE = (
    "observation.add", "activity.link", "measurement.complete", "measurement.hr_doubt",
    "exposure.upsert", "plan.revise", "daily.upsert", "capability.evaluate", "thread.upsert",
    "question.review", "question.ask", "deadline.upsert", "session.start", "session.match",
    "proactive.angle", "gear.upsert", "prediction.upsert", "correction.register",
    "permit.seal", "plan.propose", "effort.upsert", "break.upsert")
KINDS_AFTER = (*KINDS_BEFORE, "observation.remove", "cycle.propose", "cycle.level")


def _kinds(kinds: tuple[str, ...]) -> str:
    return ("kind IN (" + ",".join(f"'{kind}'" for kind in kinds) + ") OR "
            "(kind = 'proactive_message.add' AND applied_at IS NOT NULL)")


def upgrade() -> None:
    op.drop_constraint("ck_turn_commands_kind", "turn_commands", schema="redline")
    op.create_check_constraint("ck_turn_commands_kind", "turn_commands", _kinds(KINDS_AFTER),
                               schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_turn_commands_kind", "turn_commands", schema="redline")
    op.create_check_constraint("ck_turn_commands_kind", "turn_commands", _kinds(KINDS_BEFORE),
                               schema="redline")
