"""Records how many model requests each provider call made: each request rereads the whole
context, so their count is what a long turn costs.

Revision ID: 0034
Revises: 0033
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_calls", sa.Column("requests", sa.Integer), schema="redline")
    op.create_check_constraint("ck_agent_calls_requests", "agent_calls",
                               "requests IS NULL OR requests >= 0", schema="redline")


def downgrade() -> None:
    op.drop_constraint("ck_agent_calls_requests", "agent_calls", schema="redline")
    op.drop_column("agent_calls", "requests", schema="redline")
