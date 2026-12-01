"""Lets a recovery be lengthened by a version of its own: its cause says so.

Revision ID: 0031
Revises: 0030
"""

from __future__ import annotations

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

CAUSES_BEFORE = ("create", "replan", "transition", "level_change", "block_end", "migration")


def _listed(causes: tuple[str, ...]) -> str:
    return ",".join(f"'{cause}'" for cause in causes)


def _replace(causes: tuple[str, ...]) -> None:
    op.drop_constraint("ck_cycle_versions_cause", "cycle_versions", schema="redline")
    op.create_check_constraint("ck_cycle_versions_cause", "cycle_versions",
                               f"cause->>'kind' IN ({_listed(causes)})", schema="redline")


def upgrade() -> None:
    _replace((*CAUSES_BEFORE, "extension"))


def downgrade() -> None:
    _replace(CAUSES_BEFORE)
