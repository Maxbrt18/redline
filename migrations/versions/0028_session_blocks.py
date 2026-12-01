"""Lets a session be planned and run as a mixed session, and a key session or a planned
session be served in blocks: a type of several segments, of metres, of floated recoveries,
or a fixed form, frozen as the engine expanded it, with its size when it has one.

Revision ID: 0028
Revises: 0027
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None

RECORDED_BEFORE = ("easy", "long", "threshold", "hills", "race-pace", "strides", "cadence",
                   "race", "hike", "bike", "strength", "wake-trace", "rest-reading",
                   "instruments", "palpation")
PLANNED_BEFORE = ("easy", "long", "threshold", "hills", "race-pace", "strides", "cadence",
                  "race", "hike", "bike", "strength", "test", "rest")
OVERRIDE_REASONS = "'tolerated_more','race_demand','athlete_choice'"

SESSION_TYPE_BEFORE = ("(session_type IS NULL) = (level IS NULL) AND (session_type IS NULL "
                       "OR (reps IS NOT NULL AND level >= 0))")
SESSION_TYPE_AFTER = ("(session_type IS NULL) = (level IS NULL) AND (session_type IS NULL OR "
                      "((reps IS NOT NULL) <> (blocks IS NOT NULL) AND level >= 0))")
KEY_TYPE_BEFORE = ("(intent IS NULL) = (session_type IS NULL) AND (session_type IS NULL) = "
                   "(level IS NULL) AND (level IS NULL) = (size IS NULL) AND (level IS NULL "
                   "OR level >= 0)")
KEY_TYPE_AFTER = ("(intent IS NULL) = (session_type IS NULL) AND (session_type IS NULL) = "
                  "(level IS NULL) AND (size IS NULL OR level IS NOT NULL) AND (level IS NULL "
                  "OR level >= 0)")


def _with_mixed(kinds: tuple[str, ...]) -> tuple[str, ...]:
    index = kinds.index("race-pace") + 1
    return (*kinds[:index], "mixed", *kinds[index:])


def _listed(kinds: tuple[str, ...]) -> str:
    return ",".join(f"'{kind}'" for kind in kinds)


def _replace(table: str, name: str, condition: str) -> None:
    op.drop_constraint(name, table, schema="redline")
    op.create_check_constraint(name, table, condition, schema="redline")


def _override(reps: str) -> str:
    return ("(override_reason IS NULL) = (override_prediction IS NULL) AND (override_reason "
            f"IS NULL OR ({reps} AND override_reason IN ({OVERRIDE_REASONS})))")


def upgrade() -> None:
    _replace("observations", "ck_observations_kind",
             f"kind IN ({_listed(_with_mixed(RECORDED_BEFORE))})")
    _replace("planned_sessions", "ck_planned_sessions_workout",
             f"workout IN ({_listed(_with_mixed(PLANNED_BEFORE))})")
    op.add_column("planned_sessions", sa.Column("size", sa.Integer), schema="redline")
    op.add_column("planned_sessions", sa.Column("blocks", JSONB(none_as_null=True)),
                  schema="redline")
    _replace("planned_sessions", "ck_planned_sessions_override",
             _override("(reps IS NOT NULL OR blocks IS NOT NULL)"))
    _replace("planned_sessions", "ck_planned_sessions_session_type", SESSION_TYPE_AFTER)
    op.create_check_constraint(
        "ck_planned_sessions_blocks", "planned_sessions",
        "(blocks IS NULL OR (session_type IS NOT NULL AND jsonb_typeof(blocks) = 'array')) "
        "AND (size IS NULL OR (blocks IS NOT NULL AND size > 0))", schema="redline")
    op.add_column("cycle_key_sessions", sa.Column("blocks", JSONB(none_as_null=True)),
                  schema="redline")
    _replace("cycle_key_sessions", "ck_cycle_key_sessions_session_type", KEY_TYPE_AFTER)
    op.create_check_constraint(
        "ck_cycle_key_sessions_blocks", "cycle_key_sessions",
        "blocks IS NULL OR (session_type IS NOT NULL AND jsonb_typeof(blocks) = 'array')",
        schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_cycle_key_sessions_blocks", "cycle_key_sessions", schema="redline")
    _replace("cycle_key_sessions", "ck_cycle_key_sessions_session_type", KEY_TYPE_BEFORE)
    op.drop_column("cycle_key_sessions", "blocks", schema="redline")
    op.drop_constraint("ck_planned_sessions_blocks", "planned_sessions", schema="redline")
    _replace("planned_sessions", "ck_planned_sessions_session_type", SESSION_TYPE_BEFORE)
    _replace("planned_sessions", "ck_planned_sessions_override", _override("reps IS NOT NULL"))
    op.drop_column("planned_sessions", "blocks", schema="redline")
    op.drop_column("planned_sessions", "size", schema="redline")
    _replace("planned_sessions", "ck_planned_sessions_workout",
             f"workout IN ({_listed(PLANNED_BEFORE)})")
    _replace("observations", "ck_observations_kind", f"kind IN ({_listed(RECORDED_BEFORE)})")
