"""Lets the planner keep the cycles to come as forecast versions, never in force: what each
was written from, and the forecast a version was put in force in place of.

Revision ID: 0039
Revises: 0038
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

STATES_BEFORE = ("proposed", "active", "superseded", "expired", "closed")


def _listed(states: tuple[str, ...]) -> str:
    return ",".join(f"'{state}'" for state in states)


def _states(states: tuple[str, ...]) -> None:
    op.drop_constraint("ck_cycle_versions_state", "cycle_versions", schema="redline")
    op.create_check_constraint("ck_cycle_versions_state", "cycle_versions",
                               f"state IN ({_listed(states)})", schema="redline")


def _moves(forecast: bool) -> None:
    """The moves a version's state may make; a forecast only ever gives way."""
    extra = "OR (OLD.state = 'forecast' AND NEW.state = 'superseded')" if forecast else ""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION redline.protect_cycle_version() RETURNS trigger
            LANGUAGE plpgsql
            AS $$ BEGIN
                    IF TG_OP = 'DELETE' THEN
                      RAISE EXCEPTION 'a cycle version is never deleted';
                    END IF;
                    IF (to_jsonb(NEW) - 'state' - 'taken_at' - 'settled_at')
                       <> (to_jsonb(OLD) - 'state' - 'taken_at' - 'settled_at') THEN
                      RAISE EXCEPTION 'a cycle version changes only by its state';
                    END IF;
                    IF NEW.state <> OLD.state AND NOT (
                         (OLD.state = 'proposed'
                          AND NEW.state IN ('active', 'expired', 'superseded'))
                         OR (OLD.state = 'active' AND NEW.state IN ('superseded', 'closed'))
                         {extra})
                    THEN
                      RAISE EXCEPTION 'a cycle version does not move from % to %',
                        OLD.state, NEW.state;
                    END IF;
                    RETURN NEW;
                  END; $$""")


def upgrade() -> None:
    op.add_column("cycle_versions", sa.Column("forecast_anchor", sa.Text), schema="redline")
    op.add_column("cycle_versions",
                  sa.Column("forecast_id", UUID(as_uuid=True),
                            sa.ForeignKey("redline.cycle_versions.id")),
                  schema="redline")
    _states((*STATES_BEFORE, "forecast"))
    op.create_check_constraint("ck_cycle_versions_forecast", "cycle_versions",
                               "state <> 'forecast' OR forecast_anchor IS NOT NULL",
                               schema="redline")
    _moves(forecast=True)


def downgrade() -> None:
    op.execute("UPDATE redline.cycle_versions SET state = 'superseded' "
               "WHERE state = 'forecast'")
    _moves(forecast=False)
    op.drop_constraint("ck_cycle_versions_forecast", "cycle_versions", schema="redline")
    _states(STATES_BEFORE)
    op.drop_column("cycle_versions", "forecast_id", schema="redline")
    op.drop_column("cycle_versions", "forecast_anchor", schema="redline")
