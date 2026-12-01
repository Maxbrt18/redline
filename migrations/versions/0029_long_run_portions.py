"""Says the effort a long run's portion runs at, and whether it rises to it, on a cycle
week and on a planned long run. A portion written before ran at the goal pace, the only
one the templates gave, or at the first threshold its reference names.

Revision ID: 0029
Revises: 0028
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

DOMAINS = ("'steady','first_threshold','effort_marathon','effort_half','effort_10k',"
           "'effort_5k','effort_3k','goal_pace','by_duration','sprint'")


def upgrade() -> None:
    op.add_column("cycle_weeks", sa.Column("segment_domain", sa.Text), schema="redline")
    op.add_column("cycle_weeks", sa.Column("segment_rising", sa.Boolean, nullable=False,
                                           server_default=sa.false()), schema="redline")
    op.execute("UPDATE redline.cycle_weeks SET segment_domain = segment_ref "
               "WHERE segment_km IS NOT NULL AND segment_ref IN ('goal_pace', 'first_threshold')")
    op.create_check_constraint(
        "ck_cycle_weeks_segment_domain", "cycle_weeks",
        f"(segment_domain IS NULL) = (segment_km IS NULL) AND (segment_domain IS NULL OR "
        f"segment_domain IN ({DOMAINS})) AND (NOT segment_rising OR segment_km IS NOT NULL)",
        schema="redline")
    op.add_column("planned_sessions", sa.Column("portion_km", sa.Numeric(5, 1)),
                  schema="redline")
    op.add_column("planned_sessions", sa.Column("portion_domain", sa.Text), schema="redline")
    op.add_column("planned_sessions", sa.Column("portion_rising", sa.Boolean),
                  schema="redline")
    op.create_check_constraint(
        "ck_planned_sessions_portion", "planned_sessions",
        f"(portion_km IS NULL) = (portion_domain IS NULL) AND (portion_domain IS NULL OR "
        f"(workout = 'long' AND portion_km > 0 AND portion_domain IN ({DOMAINS}))) AND "
        f"(portion_rising IS NULL OR portion_km IS NOT NULL)",
        schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_planned_sessions_portion", "planned_sessions", schema="redline")
    op.drop_column("planned_sessions", "portion_rising", schema="redline")
    op.drop_column("planned_sessions", "portion_domain", schema="redline")
    op.drop_column("planned_sessions", "portion_km", schema="redline")
    op.drop_constraint("ck_cycle_weeks_segment_domain", "cycle_weeks", schema="redline")
    op.drop_column("cycle_weeks", "segment_rising", schema="redline")
    op.drop_column("cycle_weeks", "segment_domain", schema="redline")
