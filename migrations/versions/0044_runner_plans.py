"""Keeps the plans written for runners the instance does not follow: one invitation each,
its answers and its page as written.

Revision ID: 0044
Revises: 0043
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runner_plans",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("link_hash", sa.Text, nullable=False),
        sa.Column("answers", JSONB(none_as_null=True)),
        sa.Column("page", JSONB(none_as_null=True)),
        sa.Column("written_on", sa.Date),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("timezone('utc', now())")),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("link_hash ~ '^[0-9a-f]{64}$'", name="ck_runner_plans_link_hash"),
        sa.CheckConstraint("label <> ''", name="ck_runner_plans_label"),
        sa.CheckConstraint("(answers IS NULL) = (page IS NULL) AND (page IS NULL) = "
                           "(written_on IS NULL)", name="ck_runner_plans_written"),
        sa.UniqueConstraint("link_hash", name="uq_runner_plans_link_hash"),
        sa.UniqueConstraint("athlete_id", "label", name="uq_runner_plans_label"),
        schema="redline",
    )


def downgrade() -> None:
    op.drop_table("runner_plans", schema="redline")
