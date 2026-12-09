"""Lets a run record the calibration test: the test is a run, and the activity of its day
fulfils it instead of arriving as an unplanned run.

Revision ID: 0040
Revises: 0039
"""

from __future__ import annotations

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

RECORDED_BEFORE = ("easy", "long", "threshold", "hills", "race-pace", "mixed", "vo2", "strides",
                   "cadence", "race", "hike", "bike", "strength", "wake-trace",
                   "rest-reading", "instruments", "palpation")


def _with_test(kinds: tuple[str, ...]) -> tuple[str, ...]:
    index = kinds.index("strength") + 1
    return (*kinds[:index], "test", *kinds[index:])


def _listed(kinds: tuple[str, ...]) -> str:
    return ",".join(f"'{kind}'" for kind in kinds)


def _replace(condition: str) -> None:
    op.drop_constraint("ck_observations_kind", "observations", schema="redline")
    op.create_check_constraint("ck_observations_kind", "observations", condition,
                               schema="redline")


def upgrade() -> None:
    _replace(f"kind IN ({_listed(_with_test(RECORDED_BEFORE))})")


def downgrade() -> None:
    _replace(f"kind IN ({_listed(RECORDED_BEFORE)})")
