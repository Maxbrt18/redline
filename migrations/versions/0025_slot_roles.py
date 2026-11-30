"""Lets a key session say what it is to its week: the hard quality, the easier threshold,
or the reminder an easy run carries.

Revision ID: 0025
Revises: 0024
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

ROLES = ("hard", "moderate", "reminder")


def upgrade() -> None:
    op.add_column("cycle_key_sessions", sa.Column("slot_role", sa.Text), schema="redline")
    listed = ",".join(f"'{role}'" for role in ROLES)
    op.create_check_constraint(
        "ck_cycle_key_sessions_slot_role", "cycle_key_sessions",
        f"slot_role IS NULL OR (session_type IS NOT NULL AND slot_role IN ({listed}))",
        schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_cycle_key_sessions_slot_role", "cycle_key_sessions",
                       schema="redline")
    op.drop_column("cycle_key_sessions", "slot_role", schema="redline")
