"""Says the longest run of a recovery week, in km at the easy pace: a recovery week has no
long run, only easy runs. Every other week, and a recovery written before, has none.

Revision ID: 0037
Revises: 0036
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cycle_weeks", sa.Column("run_km_max", sa.Numeric(5, 1)), schema="redline")
    op.create_check_constraint(
        "ck_cycle_weeks_run_max", "cycle_weeks",
        "run_km_max IS NULL OR (phase = 'recovery' AND run_km_max > 0)", schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_cycle_weeks_run_max", "cycle_weeks", schema="redline")
    op.drop_column("cycle_weeks", "run_km_max", schema="redline")
