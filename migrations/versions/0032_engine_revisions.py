"""Lets the engine write a week's first revision, its draft, when the week starts without
one: its decision says so.

Revision ID: 0032
Revises: 0031
"""

from __future__ import annotations

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

DECIDERS_BEFORE = ("rule", "judgment", "request")


def _listed(deciders: tuple[str, ...]) -> str:
    return ",".join(f"'{decider}'" for decider in deciders)


def _replace(deciders: tuple[str, ...]) -> None:
    op.drop_constraint("ck_plan_revisions_decision", "plan_revisions", schema="redline")
    op.create_check_constraint("ck_plan_revisions_decision", "plan_revisions",
                               f"decision IS NULL OR decision->>'by' IN ({_listed(deciders)})",
                               schema="redline")


def upgrade() -> None:
    _replace((*DECIDERS_BEFORE, "engine"))


def downgrade() -> None:
    # Refused while a revision the engine wrote remains: the constraint would not hold.
    _replace(DECIDERS_BEFORE)
