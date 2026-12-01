"""Lets a session be planned and run as a VO2 session: repetitions at 5 km to 3 km effort,
the hard session a development may serve in turn with the mixed one.

Revision ID: 0030
Revises: 0029
"""

from __future__ import annotations

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

RECORDED_BEFORE = ("easy", "long", "threshold", "hills", "race-pace", "mixed", "strides",
                   "cadence", "race", "hike", "bike", "strength", "wake-trace",
                   "rest-reading", "instruments", "palpation")
PLANNED_BEFORE = ("easy", "long", "threshold", "hills", "race-pace", "mixed", "strides",
                  "cadence", "race", "hike", "bike", "strength", "test", "rest")


def _with_vo2(kinds: tuple[str, ...]) -> tuple[str, ...]:
    index = kinds.index("mixed") + 1
    return (*kinds[:index], "vo2", *kinds[index:])


def _listed(kinds: tuple[str, ...]) -> str:
    return ",".join(f"'{kind}'" for kind in kinds)


def _replace(table: str, name: str, condition: str) -> None:
    op.drop_constraint(name, table, schema="redline")
    op.create_check_constraint(name, table, condition, schema="redline")


def upgrade() -> None:
    _replace("observations", "ck_observations_kind",
             f"kind IN ({_listed(_with_vo2(RECORDED_BEFORE))})")
    _replace("planned_sessions", "ck_planned_sessions_workout",
             f"workout IN ({_listed(_with_vo2(PLANNED_BEFORE))})")


def downgrade() -> None:
    _replace("planned_sessions", "ck_planned_sessions_workout",
             f"workout IN ({_listed(PLANNED_BEFORE)})")
    _replace("observations", "ck_observations_kind", f"kind IN ({_listed(RECORDED_BEFORE)})")
