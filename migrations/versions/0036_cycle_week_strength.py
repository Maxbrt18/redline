"""Says the strength of each week of a cycle's trame: its sessions, their dose, the traits
it leaves out, and how close to the race the last session may go. A week written before
has none, and its draft carries the strength of the week before, as it did.

Revision ID: 0036
Revises: 0035
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cycle_weeks", sa.Column("strength_sessions", sa.SmallInteger),
                  schema="redline")
    op.add_column("cycle_weeks", sa.Column("strength_dose", sa.Text), schema="redline")
    op.add_column("cycle_weeks", sa.Column("strength_drop_traits", sa.ARRAY(sa.Text)),
                  schema="redline")
    op.add_column("cycle_weeks", sa.Column("strength_last_days", sa.SmallInteger),
                  schema="redline")
    op.create_check_constraint(
        "ck_cycle_weeks_strength", "cycle_weeks",
        "(strength_sessions IS NULL) = (strength_dose IS NULL) AND (strength_sessions IS NULL "
        "OR strength_sessions BETWEEN 0 AND 4) AND (strength_dose IS NULL OR strength_dose IN "
        "('full','reduced','minimal')) AND (strength_drop_traits IS NULL OR "
        "strength_sessions IS NOT NULL) AND (strength_last_days IS NULL OR "
        "(strength_sessions IS NOT NULL AND strength_last_days BETWEEN 0 AND 14))",
        schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_cycle_weeks_strength", "cycle_weeks", schema="redline")
    op.drop_column("cycle_weeks", "strength_last_days", schema="redline")
    op.drop_column("cycle_weeks", "strength_drop_traits", schema="redline")
    op.drop_column("cycle_weeks", "strength_dose", schema="redline")
    op.drop_column("cycle_weeks", "strength_sessions", schema="redline")
