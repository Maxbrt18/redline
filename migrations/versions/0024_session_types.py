"""Lets a key session be a session type served at its intent's level, and a planned
session name the type and the level its dose is served at.

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

INTENTS = ("first_threshold", "threshold", "race_pace", "mixed", "speed", "vo2", "hills")


def upgrade() -> None:
    for name, kind in (("intent", sa.Text), ("session_type", sa.Text),
                       ("level", sa.SmallInteger), ("size", sa.Integer)):
        op.add_column("cycle_key_sessions", sa.Column(name, kind), schema="redline")
    op.create_check_constraint(
        "ck_cycle_key_sessions_session_type", "cycle_key_sessions",
        "(intent IS NULL) = (session_type IS NULL) AND (session_type IS NULL) = "
        "(level IS NULL) AND (level IS NULL) = (size IS NULL) AND (level IS NULL OR "
        "level >= 0)", schema="redline")
    listed = ",".join(f"'{intent}'" for intent in INTENTS)
    op.create_check_constraint("ck_cycle_key_sessions_intent", "cycle_key_sessions",
                               f"intent IS NULL OR intent IN ({listed})", schema="redline")
    op.add_column("planned_sessions", sa.Column("session_type", sa.Text), schema="redline")
    op.add_column("planned_sessions", sa.Column("level", sa.SmallInteger), schema="redline")
    op.create_check_constraint(
        "ck_planned_sessions_session_type", "planned_sessions",
        "(session_type IS NULL) = (level IS NULL) AND (session_type IS NULL OR "
        "(reps IS NOT NULL AND level >= 0))", schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_planned_sessions_session_type", "planned_sessions",
                       schema="redline")
    op.drop_column("planned_sessions", "level", schema="redline")
    op.drop_column("planned_sessions", "session_type", schema="redline")
    op.drop_constraint("ck_cycle_key_sessions_intent", "cycle_key_sessions", schema="redline")
    op.drop_constraint("ck_cycle_key_sessions_session_type", "cycle_key_sessions",
                       schema="redline")
    for name in ("size", "level", "session_type", "intent"):
        op.drop_column("cycle_key_sessions", name, schema="redline")
