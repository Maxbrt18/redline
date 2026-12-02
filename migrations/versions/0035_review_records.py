"""Records every weekly and monthly review the engine applied or refused, with what the
model read and returned, so that a review can be replayed and a later one sees what an
earlier one quoted.

Revision ID: 0035
Revises: 0034
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

# The service writes a review once and never rewrites it. The grant is explicit: default
# privileges only apply when the migration runs as `redline_owner`.
PRIVILEGES = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'redline_app') THEN
    GRANT SELECT, INSERT ON redline.review_records TO redline_app;
    REVOKE UPDATE, DELETE ON redline.review_records FROM redline_app;
  END IF;
END $$
"""


def upgrade() -> None:
    op.create_table(
        "review_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"),
                  nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("period", sa.Text, nullable=False),
        sa.Column("dossier", sa.Text, nullable=False),
        sa.Column("output", postgresql.JSONB),
        sa.Column("refusals", postgresql.JSONB, nullable=False),
        sa.Column("outcome", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("timezone('utc', now())")),
        sa.CheckConstraint("kind IN ('weekly','monthly')", name="ck_review_records_kind"),
        sa.CheckConstraint("outcome IN ('applied','refused','failed')",
                           name="ck_review_records_outcome"),
        sa.CheckConstraint("period <> ''", name="ck_review_records_period"),
        schema="redline",
    )
    op.create_index("ix_review_records_kind_created_at", "review_records",
                    ["athlete_id", "kind", "created_at"], schema="redline")
    op.execute(PRIVILEGES)


def downgrade() -> None:
    op.drop_index("ix_review_records_kind_created_at", "review_records", schema="redline")
    op.drop_table("review_records", schema="redline")
