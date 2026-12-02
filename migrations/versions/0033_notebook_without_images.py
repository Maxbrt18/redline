"""The notebook keeps reviews and strength sessions as text: no card image remains.

An entry that only held an image (a plan or repetitions card, an imported review without
its text) has nothing left to show and is removed with the image columns.

Revision ID: 0033
Revises: 0032
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

TABLE = "notebook_entries"
SCHEMA = "redline"
IMAGE_MAX_BYTES = 12582912


def upgrade() -> None:
    op.execute(f"DELETE FROM {SCHEMA}.{TABLE} "
               "WHERE kind = 'other' OR (body = '' AND snapshot IS NULL)")
    op.drop_constraint("ck_notebook_entries_image", TABLE, schema=SCHEMA)
    op.drop_constraint("ck_notebook_entries_kind", TABLE, schema=SCHEMA)
    op.create_check_constraint("ck_notebook_entries_kind", TABLE,
                               "kind IN ('weekly','monthly','strength')", schema=SCHEMA)
    for column in ("image", "image_type", "image_hash"):
        op.drop_column(TABLE, column, schema=SCHEMA)


def downgrade() -> None:
    # The columns come back empty: the removed images and entries are not restored.
    op.add_column(TABLE, sa.Column("image", sa.LargeBinary), schema=SCHEMA)
    op.add_column(TABLE, sa.Column("image_type", sa.Text, nullable=False,
                                   server_default="image/png"), schema=SCHEMA)
    op.add_column(TABLE, sa.Column("image_hash", sa.Text, nullable=False,
                                   server_default=""), schema=SCHEMA)
    op.drop_constraint("ck_notebook_entries_kind", TABLE, schema=SCHEMA)
    op.create_check_constraint("ck_notebook_entries_kind", TABLE,
                               "kind IN ('weekly','monthly','strength','other')", schema=SCHEMA)
    op.create_check_constraint("ck_notebook_entries_image", TABLE,
                               f"image IS NULL OR octet_length(image) <= {IMAGE_MAX_BYTES}",
                               schema=SCHEMA)
