"""Records the calibration tests of past plans in the run family: the family `test` no
longer exists, and a plan holding it could no longer be read. What else a past session
says, its demanding flag included, stays as it was written.

Revision ID: 0042
Revises: 0041
"""

from __future__ import annotations

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

KINDS_AFTER = ("run", "hike", "bike", "strength", "rest")
KINDS_BEFORE = ("run", "hike", "bike", "strength", "test", "rest")


def _kinds(kinds: tuple[str, ...]) -> None:
    op.drop_constraint("ck_planned_sessions_kind", "planned_sessions", schema="redline")
    op.create_check_constraint("ck_planned_sessions_kind", "planned_sessions",
                               "kind IN (" + ",".join(f"'{kind}'" for kind in kinds) + ")",
                               schema="redline")


def upgrade() -> None:
    op.execute("UPDATE redline.planned_sessions SET kind = 'run' WHERE workout = 'test'")
    _kinds(KINDS_AFTER)


def downgrade() -> None:
    _kinds(KINDS_BEFORE)
    op.execute("UPDATE redline.planned_sessions SET kind = 'test' WHERE workout = 'test'")
