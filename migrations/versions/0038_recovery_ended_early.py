"""Lets a recovery end before its planned weeks when every signal is clean: the general
preparation that follows says so by its cause.

Revision ID: 0038
Revises: 0037
"""

from __future__ import annotations

from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

CAUSES_BEFORE = ("create", "replan", "transition", "level_change", "block_end", "migration",
                 "extension")


def _listed(causes: tuple[str, ...]) -> str:
    return ",".join(f"'{cause}'" for cause in causes)


def _replace(causes: tuple[str, ...]) -> None:
    op.drop_constraint("ck_cycle_versions_cause", "cycle_versions", schema="redline")
    op.create_check_constraint("ck_cycle_versions_cause", "cycle_versions",
                               f"cause->>'kind' IN ({_listed(causes)})", schema="redline")


def upgrade() -> None:
    _replace((*CAUSES_BEFORE, "recovered"))


def downgrade() -> None:
    _replace(CAUSES_BEFORE)
