"""Freezes with each cycle version the generation of the plan engine that wrote its trame;
a version written before reads as generation 0.

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cycle_versions", sa.Column("generation", sa.SmallInteger, nullable=False,
                                              server_default="0"), schema="redline")
    op.create_check_constraint("ck_cycle_versions_generation", "cycle_versions",
                               "generation >= 0", schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_cycle_versions_generation", "cycle_versions", schema="redline")
    op.drop_column("cycle_versions", "generation", schema="redline")
