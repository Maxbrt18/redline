"""Canonical relational schema.

CHECKs protect a row; UNIQUE/FK protect relationships. Rules that span several rows
stay as tested business transactions, in line with PostgreSQL guarantees.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from redline.model import commands, session_kinds
from redline.model import predictions as prediction_model
from redline.model import vocabulary as voc

NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
}
def _listed(values) -> str:
    return ",".join(f"'{value}'" for value in values)


def _slug(column: str) -> str:
    return f"{column} ~ '^[a-z0-9][a-z0-9-]{{0,39}}$'"


metadata = sa.MetaData(schema="redline", naming_convention=NAMING_CONVENTION)

UUID_PK = UUID(as_uuid=True)
UTC_NOW = sa.text("timezone('utc', now())")


def _id() -> sa.Column:
    return sa.Column("id", UUID_PK, primary_key=True)


athletes = sa.Table(
    "athletes", metadata,
    sa.Column("id", sa.Text, primary_key=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("id ~ '^[a-z][a-z0-9-]{1,63}$'", name="ck_athletes_id"),
)


observations = sa.Table(
    "observations", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("occurred_on", sa.Date, nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True)),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("routine", sa.Text),
    sa.Column("idempotency_key", sa.Text, nullable=False),
    sa.Column("strava_activity_id", sa.BigInteger),
    sa.Column("gear_id", sa.Text),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("source", sa.Text, nullable=False, server_default="application"),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("supersedes_id", UUID_PK, sa.ForeignKey("redline.observations.id")),
    sa.CheckConstraint(f"kind IN ({_listed(session_kinds.RECORDED)})",
                       name="ck_observations_kind"),
    sa.CheckConstraint(
        f"routine IS NULL OR (kind = '{session_kinds.STRENGTH}' AND {_slug('routine')})",
        name="ck_observations_routine"),
    sa.CheckConstraint("idempotency_key <> ''", name="ck_observations_idempotency_key"),
    sa.CheckConstraint("strava_activity_id IS NULL OR strava_activity_id > 0",
                       name="ck_observations_strava_positive"),
    sa.CheckConstraint("supersedes_id IS NULL OR supersedes_id <> id",
                       name="ck_observations_not_self_superseding"),
    sa.UniqueConstraint("athlete_id", "strava_activity_id", name="uq_observations_strava"),
    sa.UniqueConstraint("athlete_id", "idempotency_key", name="uq_observations_idempotency"),
)

strava_activity_intakes = sa.Table(
    "strava_activity_intakes", metadata,
    sa.Column("activity_id", sa.BigInteger, primary_key=True),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True)),
    sa.Column("sport", sa.Text, nullable=False),
    sa.Column("distilled", JSONB, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("candidate_session_keys", JSONB, nullable=False,
              server_default=sa.text("'[]'::jsonb")),
    sa.Column("observation_id", UUID_PK, sa.ForeignKey("redline.observations.id")),
    sa.Column("error", sa.Text, nullable=False, server_default=""),
    sa.Column("elevation_loss_state", sa.Text, nullable=False, server_default="pending"),
    sa.Column("elevation_loss_value", sa.Integer),
    sa.Column("elevation_loss_attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("elevation_loss_error", sa.Text, nullable=False, server_default=""),
    sa.Column("wbgt_state", sa.Text, nullable=False, server_default="pending"),
    sa.Column("wbgt_value", sa.Numeric(4, 1)),
    sa.Column("wbgt_attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("wbgt_error", sa.Text, nullable=False, server_default=""),
    # Session-detail data the logbook shows and the capture does not keep: the light
    # streams (time, HR, altitude, distance, speed, cadence) and the hourly weather at the
    # start. Provider data fetched once, on first display; never read by the coach.
    sa.Column("streams", JSONB),
    sa.Column("weather", JSONB),
    # The service's verdict on the run's execution against its typed prescription, ruled
    # before the coach writes (`redline.analysis.execution`): kept so that unjustified
    # reproaches can be counted against it.
    sa.Column("debrief_verdict", sa.Text),
    sa.Column("debrief_findings", JSONB(none_as_null=True)),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.CheckConstraint("activity_id > 0", name="ck_strava_activity_intakes_id"),
    sa.CheckConstraint(
        f"status IN ({voc.sql_values(voc.IntakeStatus)})",
        name="ck_strava_activity_intakes_status"),
    sa.CheckConstraint("sport <> ''", name="ck_strava_activity_intakes_sport"),
    sa.CheckConstraint(
        f"debrief_verdict IS NULL OR debrief_verdict IN ({voc.sql_values(voc.DebriefVerdict)})",
        name="ck_strava_activity_intakes_debrief_verdict"),
    sa.CheckConstraint(
        "(debrief_verdict IS NULL) = (debrief_findings IS NULL) AND (debrief_findings IS "
        "NULL OR jsonb_typeof(debrief_findings) = 'array')",
        name="ck_strava_activity_intakes_debrief_findings"),
    sa.CheckConstraint(
        f"elevation_loss_state IN ({voc.sql_values(voc.EnrichmentState)})",
        name="ck_strava_activity_intakes_elevation_loss_state"),
    sa.CheckConstraint(
        f"wbgt_state IN ({voc.sql_values(voc.EnrichmentState)})",
        name="ck_strava_activity_intakes_wbgt_state"),
    sa.CheckConstraint("elevation_loss_attempts >= 0",
                       name="ck_strava_activity_intakes_elevation_loss_attempts"),
    sa.CheckConstraint("wbgt_attempts >= 0",
                       name="ck_strava_activity_intakes_wbgt_attempts"),
    sa.CheckConstraint(
        "(elevation_loss_state = 'known' AND elevation_loss_value IS NOT NULL) OR "
        "(elevation_loss_state <> 'known' AND elevation_loss_value IS NULL)",
        name="ck_strava_activity_intakes_elevation_loss_value"),
    sa.CheckConstraint(
        "(wbgt_state = 'known' AND wbgt_value IS NOT NULL) OR "
        "(wbgt_state <> 'known' AND wbgt_value IS NULL)",
        name="ck_strava_activity_intakes_wbgt_value"),
    sa.UniqueConstraint("observation_id", name="uq_strava_activity_intakes_observation_id"),
)


MEASUREMENT_STATES = f"({voc.sql_values(voc.MeasurementState)})"
MEASUREMENT_DEFINITIONS: dict[str, tuple[Any, str]] = {
    "distance_km": (sa.Numeric(7, 3), "value >= 0 AND value <= 1000"),
    "duration_s": (sa.Integer, "value >= 0 AND value <= 604800"),
    "pace_s_per_km": (sa.Integer, "value BETWEEN 60 AND 3600"),
    "hr_avg_bpm": (sa.SmallInteger, "value BETWEEN 20 AND 250"),
    "hr_max_bpm": (sa.SmallInteger, "value BETWEEN 20 AND 250"),
    "cadence_spm": (sa.SmallInteger, "value BETWEEN 0 AND 300"),
    "elevation_gain_m": (sa.Integer, "value BETWEEN 0 AND 20000"),
    "elevation_loss_m": (sa.Integer, "value BETWEEN 0 AND 20000"),
    "wbgt_c": (sa.Numeric(4, 1), "value BETWEEN -50 AND 60"),
    "rpe": (sa.Numeric(3, 1), "value BETWEEN 0 AND 10"),
    "enjoyment": (sa.Numeric(3, 1), "value BETWEEN 0 AND 10"),
    "carbs_g_h": (sa.Numeric(5, 1), "value BETWEEN 0 AND 200"),
    "gut_symptoms": (sa.Numeric(3, 1), "value BETWEEN 0 AND 10"),
    # The fuel registry of a session that tested a carbohydrate target: what it came in,
    # the sugars it was taken as, and, when the gut complained, how and from which minute.
    "fuel_formats": (sa.ARRAY(sa.Text), "cardinality(value) > 0 AND "
                     f"value <@ ARRAY[{voc.sql_values(voc.FuelFormat)}]::text[]"),
    "fuel_mix": (sa.Text, f"value IN ({voc.sql_values(voc.CarbMix)})"),
    "gut_symptom_kinds": (sa.ARRAY(sa.Text), "cardinality(value) > 0 AND "
                          f"value <@ ARRAY[{voc.sql_values(voc.GutSymptom)}]::text[]"),
    "gut_onset_min": (sa.SmallInteger, "value BETWEEN 0 AND 1440"),
    # Reserve of a quality session: whole repetitions still possible at the same effort,
    # declared in the logbook.
    "reps_in_reserve": (sa.SmallInteger, "value BETWEEN 0 AND 5"),
}


def _measurement_columns() -> list[Any]:
    items: list[Any] = []
    for metric, (column_type, known_range) in MEASUREMENT_DEFINITIONS.items():
        state = f"{metric}_state"
        items.extend((
            sa.Column(metric, column_type),
            sa.Column(state, sa.Text, nullable=False),
            sa.CheckConstraint(f"{state} IN {MEASUREMENT_STATES}",
                               name=f"ck_observation_metrics_{metric}_state"),
            sa.CheckConstraint(
                f"({state} = 'known' AND {metric} IS NOT NULL AND "
                f"({known_range.replace('value', metric)})) OR "
                f"({state} <> 'known' AND {metric} IS NULL)",
                name=f"ck_observation_metrics_{metric}_value"),
        ))
    return items


observation_metrics = sa.Table(
    "observation_metrics", metadata,
    sa.Column("observation_id", UUID_PK,
              sa.ForeignKey("redline.observations.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    *_measurement_columns(),
    # Declared average HR flagged as doubtful: the measure stays immutable, the annotation
    # says what it is worth (`vocabulary.HrDoubt`).
    sa.Column("hr_doubt", sa.Text),
    sa.CheckConstraint(
        "hr_avg_bpm_state <> 'known' OR hr_max_bpm_state <> 'known' "
        "OR hr_avg_bpm <= hr_max_bpm", name="ck_observation_metrics_hr_order"),
    sa.CheckConstraint(
        f"hr_doubt IS NULL OR (hr_doubt IN ({voc.sql_values(voc.HrDoubt)}) "
        "AND hr_avg_bpm_state = 'known')", name="ck_observation_metrics_hr_doubt"),
)

# Zones the instance watches (`[[injuries]]` in redline.toml), synchronized at startup:
# the reference for pain readings. A zone removed from the config becomes inactive, never
# deleted -- its history stays readable and attached.
PAIN_ZONE_PATTERN = "^[a-z0-9][a-z0-9-]{0,39}$"
pain_zones = sa.Table(
    "pain_zones", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("slug", sa.Text, primary_key=True),
    sa.Column("label", sa.Text, nullable=False),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint(f"slug ~ '{PAIN_ZONE_PATTERN}'", name="ck_pain_zones_slug"),
    sa.CheckConstraint("label <> '' AND char_length(label) <= 40", name="ck_pain_zones_label"),
)

# Pain of an observation, ONE ROW PER ZONE: two zones never share a column, otherwise a
# rise in one zone would read as a rise in another. Same states and same immutability as
# the other measures (`observation_metrics`).
pain_readings = sa.Table(
    "pain_readings", metadata,
    sa.Column("observation_id", UUID_PK,
              sa.ForeignKey("redline.observations.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("zone", sa.Text, primary_key=True),
    sa.Column("athlete_id", sa.Text, nullable=False),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("value", sa.Numeric(3, 1)),
    sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.ForeignKeyConstraint(["athlete_id", "zone"],
                            ["redline.pain_zones.athlete_id", "redline.pain_zones.slug"],
                            name="fk_pain_readings_zone"),
    sa.CheckConstraint(f"state IN {MEASUREMENT_STATES}", name="ck_pain_readings_state"),
    sa.CheckConstraint(
        "(state = 'known' AND value IS NOT NULL AND value BETWEEN 0 AND 10) OR "
        "(state <> 'known' AND value IS NULL)", name="ck_pain_readings_value"),
)

# An exposure is a declared intention/dose, not a cause reconstructed from an average.
# `candidate` keeps a hypothesis out of the calculations until confirmed.
session_exposures = sa.Table(
    "session_exposures", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("observation_id", UUID_PK,
              sa.ForeignKey("redline.observations.id", ondelete="CASCADE"), nullable=False),
    sa.Column("exposure_key", sa.Text, nullable=False),
    sa.Column("exposure_type", sa.Text, nullable=False),
    sa.Column("origin", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("duration_min", sa.SmallInteger),
    sa.Column("target_value", sa.Numeric(8, 2)),
    sa.Column("target_unit", sa.Text),
    sa.Column("tolerance", sa.Text, nullable=False, server_default="unknown"),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.UniqueConstraint("athlete_id", "exposure_key", name="uq_session_exposures_key"),
    sa.CheckConstraint(
        f"exposure_type IN ({voc.sql_values(voc.Exposure)})",
        name="ck_session_exposures_type"),
    sa.CheckConstraint(f"origin IN ({voc.sql_values(voc.ExposureOrigin)})",
                       name="ck_session_exposures_origin"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.ExposureStatus)})",
                       name="ck_session_exposures_status"),
    sa.CheckConstraint("duration_min IS NULL OR duration_min BETWEEN 1 AND 1440",
                       name="ck_session_exposures_duration"),
    sa.CheckConstraint("target_value IS NULL OR target_value >= 0",
                       name="ck_session_exposures_target_value"),
    sa.CheckConstraint("(target_value IS NULL) = (target_unit IS NULL)",
                       name="ck_session_exposures_target_pair"),
    sa.CheckConstraint(f"tolerance IN ({voc.sql_values(voc.Tolerance)})",
                       name="ck_session_exposures_tolerance"),
    sa.CheckConstraint("exposure_key <> ''", name="ck_session_exposures_key"),
)

daily_checkins = sa.Table(
    "daily_checkins", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("checked_on", sa.Date, primary_key=True),
    sa.Column("sleep", sa.Text),
    sa.Column("life_load", sa.Text),
    sa.Column("desire", sa.Text),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint(f"sleep IS NULL OR sleep IN ({voc.sql_values(voc.Sleep)})",
                       name="ck_daily_checkins_sleep"),
    sa.CheckConstraint(f"life_load IS NULL OR life_load IN ({voc.sql_values(voc.LifeLoad)})",
                       name="ck_daily_checkins_life_load"),
    sa.CheckConstraint(f"desire IS NULL OR desire IN ({voc.sql_values(voc.Desire)})",
                       name="ck_daily_checkins_desire"),
)

weekly_instruments = sa.Table(
    "weekly_instruments", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("iso_week", sa.Text, primary_key=True),
    sa.Column("reviewed_on", sa.Date, nullable=False),
    sa.Column("cmj_cm", sa.Numeric(7, 2)),
    sa.Column("calf_right_straight", sa.SmallInteger),
    sa.Column("calf_left_straight", sa.SmallInteger),
    sa.Column("calf_right_bent", sa.SmallInteger),
    sa.Column("calf_left_bent", sa.SmallInteger),
    sa.Column("enjoyment", sa.Numeric(4, 1)),
    sa.Column("canary_pain", sa.Numeric(4, 1)),
    sa.Column("pain_calibration_gap", sa.Numeric(5, 2)),
    sa.Column("hr_calibration_gap", sa.Numeric(7, 2)),
    sa.Column("sleep", sa.Text),
    sa.Column("life_load", sa.Text),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("iso_week ~ '^20[0-9]{2}-W(0[1-9]|[1-4][0-9]|5[0-3])$'",
                       name="ck_weekly_instruments_week"),
    sa.CheckConstraint(f"sleep IS NULL OR sleep IN ({voc.sql_values(voc.WeekSleep)})",
                       name="ck_weekly_instruments_sleep"),
    sa.CheckConstraint(f"life_load IS NULL OR life_load IN ({voc.sql_values(voc.WeekLifeLoad)})",
                       name="ck_weekly_instruments_life_load"),
    sa.CheckConstraint("cmj_cm IS NULL OR cmj_cm BETWEEN 0 AND 100",
                       name="ck_weekly_instruments_cmj"),
    sa.CheckConstraint("calf_right_straight IS NULL OR calf_right_straight BETWEEN 0 AND 999",
                       name="ck_weekly_instruments_calf_right_straight"),
    sa.CheckConstraint("calf_left_straight IS NULL OR calf_left_straight BETWEEN 0 AND 999",
                       name="ck_weekly_instruments_calf_left_straight"),
    sa.CheckConstraint("calf_right_bent IS NULL OR calf_right_bent BETWEEN 0 AND 999",
                       name="ck_weekly_instruments_calf_right_bent"),
    sa.CheckConstraint("calf_left_bent IS NULL OR calf_left_bent BETWEEN 0 AND 999",
                       name="ck_weekly_instruments_calf_left_bent"),
    sa.CheckConstraint("enjoyment IS NULL OR enjoyment BETWEEN 0 AND 10",
                       name="ck_weekly_instruments_enjoyment"),
    sa.CheckConstraint("canary_pain IS NULL OR canary_pain BETWEEN 0 AND 10",
                       name="ck_weekly_instruments_canary_pain"),
)

strength_sessions = sa.Table(
    "strength_sessions", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("session_key", sa.Text, nullable=False),
    sa.Column("performed_on", sa.Date, nullable=False),
    sa.Column("workout", sa.Text),
    sa.Column("duration_minutes", sa.SmallInteger),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("prescription", JSONB(none_as_null=True)),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.UniqueConstraint("athlete_id", "session_key", name="uq_strength_sessions_key"),
    sa.CheckConstraint("session_key <> '' AND char_length(session_key) <= 64",
                       name="ck_strength_sessions_key"),
    sa.CheckConstraint(f"workout IS NULL OR {_slug('workout')}",
                       name="ck_strength_sessions_workout"),
    sa.CheckConstraint("duration_minutes IS NULL OR duration_minutes BETWEEN 0 AND 300",
                       name="ck_strength_sessions_duration"),
    sa.CheckConstraint("char_length(note) <= 300", name="ck_strength_sessions_note"),
)

# Pain of a strength session, before and after, per watched zone.
strength_pain_readings = sa.Table(
    "strength_pain_readings", metadata,
    sa.Column("strength_session_id", UUID_PK,
              sa.ForeignKey("redline.strength_sessions.id", ondelete="CASCADE"),
              primary_key=True),
    sa.Column("zone", sa.Text, primary_key=True),
    sa.Column("moment", sa.Text, primary_key=True),
    sa.Column("athlete_id", sa.Text, nullable=False),
    sa.Column("value", sa.SmallInteger, nullable=False),
    sa.ForeignKeyConstraint(["athlete_id", "zone"],
                            ["redline.pain_zones.athlete_id", "redline.pain_zones.slug"],
                            name="fk_strength_pain_readings_zone"),
    sa.CheckConstraint("moment IN ('before','after')", name="ck_strength_pain_readings_moment"),
    sa.CheckConstraint("value BETWEEN 0 AND 10", name="ck_strength_pain_readings_value"),
)

strength_results = sa.Table(
    "strength_results", metadata,
    _id(),
    sa.Column("session_id", UUID_PK,
              sa.ForeignKey("redline.strength_sessions.id", ondelete="CASCADE"), nullable=False),
    sa.Column("position", sa.SmallInteger, nullable=False),
    sa.Column("exercise_slug", sa.Text, nullable=False),
    sa.Column("difficulty", sa.SmallInteger),
    sa.Column("skipped", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("status", sa.Text),
    sa.Column("completed_slots", sa.SmallInteger),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.UniqueConstraint("session_id", "exercise_slug", name="uq_strength_results_exercise"),
    sa.UniqueConstraint("session_id", "position", name="uq_strength_results_position"),
    sa.CheckConstraint("position >= 1", name="ck_strength_results_position"),
    sa.CheckConstraint("difficulty IS NULL OR difficulty BETWEEN 0 AND 10",
                       name="ck_strength_results_difficulty"),
    sa.CheckConstraint("NOT skipped OR difficulty IS NULL", name="ck_strength_results_skipped"),
    sa.CheckConstraint("status IS NULL OR status IN ('completed','partial','skipped','gated','unknown')",
                       name="ck_strength_results_status"),
    sa.CheckConstraint("completed_slots IS NULL OR completed_slots BETWEEN 0 AND 24",
                       name="ck_strength_results_slots"),
    sa.CheckConstraint("char_length(note) <= 300", name="ck_strength_results_note"),
)

strength_sets = sa.Table(
    "strength_sets", metadata,
    sa.Column("result_id", UUID_PK,
              sa.ForeignKey("redline.strength_results.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("side", sa.Text, primary_key=True),
    sa.Column("set_index", sa.SmallInteger, primary_key=True),
    sa.Column("repetitions", sa.SmallInteger, nullable=False),
    sa.CheckConstraint("side IN ('both','right','left')", name="ck_strength_sets_side"),
    sa.CheckConstraint("set_index >= 1", name="ck_strength_sets_index"),
    sa.CheckConstraint("repetitions BETWEEN 0 AND 999", name="ck_strength_sets_repetitions"),
)

weekly_plans = sa.Table(
    "weekly_plans", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("iso_week", sa.Text, nullable=False),
    sa.UniqueConstraint("athlete_id", "iso_week", name="uq_weekly_plans_week"),
    sa.CheckConstraint("iso_week ~ '^20[0-9]{2}-W(0[1-9]|[1-4][0-9]|5[0-3])$'",
                       name="ck_weekly_plans_week"),
)

plan_revisions = sa.Table(
    "plan_revisions", metadata,
    _id(),
    sa.Column("plan_id", UUID_PK,
              sa.ForeignKey("redline.weekly_plans.id", ondelete="CASCADE"), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
    # Database clock, distinct from the producer-supplied `computed_at` of the plan. It is
    # the canonical watermark for whether an activity arrived AFTER the arbitration; a
    # fingerprint cannot tell a technical contract change from a new fact.
    sa.Column("persisted_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("evidence", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("constraints", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("changes", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("calibration_target", sa.SmallInteger),
    # Targeted running volume of the week: the intention, never the fact (the ledger).
    sa.Column("volume_target_km", sa.Numeric(5, 1)),
    # What settled the revision and the options it set aside (`weekly_plan.DECISION_SCHEMA`),
    # and what the engine measured at that instant (`analysis.decision_state`). Absent on
    # revisions written before the register.
    sa.Column("decision", JSONB),
    sa.Column("state_snapshot", JSONB),
    # The cycle version in force when the revision was written; absent before cycles.
    sa.Column("cycle_version_id", UUID_PK, sa.ForeignKey("redline.cycle_versions.id")),
    # One step beyond the week's version (`weekly_plan.CYCLE_OVERRIDE_SCHEMA`).
    sa.Column("cycle_overrides", JSONB),
    # The engine's draft a week's first revision was written against.
    sa.Column("draft", JSONB),
    sa.UniqueConstraint("plan_id", "revision", name="uq_plan_revisions_number"),
    sa.CheckConstraint("revision >= 1", name="ck_plan_revisions_number"),
    sa.CheckConstraint("calibration_target IS NULL OR calibration_target IN (0, 2, 3)",
                       name="ck_plan_revisions_calibration_target"),
    sa.CheckConstraint("volume_target_km IS NULL OR volume_target_km BETWEEN 1 AND 200",
                       name="ck_plan_revisions_volume_target"),
    sa.CheckConstraint(
        f"decision IS NULL OR decision->>'by' IN ({voc.sql_values(voc.Decider)})",
        name="ck_plan_revisions_decision"),
)

planned_sessions = sa.Table(
    "planned_sessions", metadata,
    _id(),
    sa.Column("revision_id", UUID_PK,
              sa.ForeignKey("redline.plan_revisions.id", ondelete="CASCADE"), nullable=False),
    sa.Column("logical_key", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("scheduled_on", sa.Date, nullable=False),
    sa.Column("start_time", sa.Time, nullable=True),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("workout", sa.Text, nullable=False),
    sa.Column("routine", sa.Text),
    #: The key session of the week's cycle version the session runs.
    sa.Column("key_session_id", UUID_PK, sa.ForeignKey("redline.cycle_key_sessions.id")),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("distance_target_km", sa.Numeric(7, 2)),
    sa.Column("distance_cap_km", sa.Numeric(7, 2)),
    sa.Column("duration_cap_min", sa.Integer),
    sa.Column("rpe_min", sa.SmallInteger),
    sa.Column("rpe_max", sa.SmallInteger),
    sa.Column("hr_zone", sa.Text),
    sa.Column("hr_cap_bpm", sa.SmallInteger),
    sa.Column("cadence_target", sa.SmallInteger),
    # The typed prescription of a run (`redline.model.prescription`).
    sa.Column("dplus_cap_m", sa.Integer),
    sa.Column("dplus_target_m", sa.Integer),
    sa.Column("dminus_cap_m", sa.Integer),
    sa.Column("climb_intent", sa.Text),
    sa.Column("power_hike_from_pct", sa.SmallInteger),
    sa.Column("descent_intent", sa.Text),
    sa.Column("structure", sa.Text),
    # The typed dose of a session of repetitions.
    sa.Column("reps", sa.SmallInteger),
    sa.Column("rep_seconds", sa.Integer),
    sa.Column("recovery_seconds", sa.Integer),
    sa.Column("rep_pace_s", sa.SmallInteger),
    sa.Column("override_reason", sa.Text),
    sa.Column("override_prediction", sa.Text),
    #: The session type of the catalogue the dose is served from, and its intent's level.
    sa.Column("session_type", sa.Text),
    sa.Column("level", sa.SmallInteger),
    #: A type served in blocks: its size (none for a fixed form), and its blocks expanded
    #: at it, frozen as the engine wrote them (`session_types.payload`).
    sa.Column("size", sa.Integer),
    sa.Column("blocks", JSONB(none_as_null=True)),
    #: The portion a long run ends on: its kilometres, its effort domain, whether it rises.
    sa.Column("portion_km", sa.Numeric(5, 1)),
    sa.Column("portion_domain", sa.Text),
    sa.Column("portion_rising", sa.Boolean),
    sa.Column("demanding", sa.Boolean, nullable=False),
    sa.Column("priority", sa.Text),
    # Typed guardrail: the kind that drops out of the last 30 days. NULL = known session.
    sa.Column("transition", sa.Text),
    sa.Column("calibration", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("location_label", sa.Text),
    sa.Column("carbs_target_g_h", sa.SmallInteger),
    sa.Column("carbs_mix", sa.Text),
    # For optional JSONB, a business absence is an SQL NULL. The SQLAlchemy JSONB default
    # otherwise turns Python None into JSON `null`: `IS NULL` becomes false and conditional
    # constraints take an absence for a present object. The PostgreSQL CI covers this
    # representation.
    sa.Column("strength_spec", JSONB(none_as_null=True)),
    sa.Column("note", sa.Text),
    sa.UniqueConstraint("revision_id", "logical_key", name="uq_planned_sessions_key"),
    sa.CheckConstraint("logical_key ~ '^[a-z0-9][a-z0-9-]*$'",
                       name="ck_planned_sessions_logical_key"),
    sa.CheckConstraint(
        f"kind IN ({_listed(dict.fromkeys(map(session_kinds.family, session_kinds.PLANNED)))})",
        name="ck_planned_sessions_kind"),
    sa.CheckConstraint(f"workout IN ({_listed(session_kinds.PLANNED)})",
                       name="ck_planned_sessions_workout"),
    sa.CheckConstraint(
        f"(workout = '{session_kinds.STRENGTH}') = (routine IS NOT NULL AND {_slug('routine')})",
        name="ck_planned_sessions_routine"),
    # The plan carries the intention. ``done`` belongs exclusively to
    # ``session_cycles.state`` and is only added in the read views.
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.INTENT_STATUSES)})",
                       name="ck_planned_sessions_status"),
    sa.CheckConstraint("rpe_min IS NULL OR rpe_min BETWEEN 0 AND 10",
                       name="ck_planned_sessions_rpe_min"),
    sa.CheckConstraint("rpe_max IS NULL OR rpe_max BETWEEN 0 AND 10",
                       name="ck_planned_sessions_rpe_max"),
    sa.CheckConstraint("rpe_min IS NULL OR rpe_max IS NULL OR rpe_min <= rpe_max",
                       name="ck_planned_sessions_rpe_order"),
    sa.CheckConstraint("distance_target_km IS NULL OR distance_cap_km IS NULL OR "
                       "distance_target_km <= distance_cap_km",
                       name="ck_planned_sessions_distance_order"),
    sa.CheckConstraint("distance_target_km IS NULL OR distance_target_km >= 0",
                       name="ck_planned_sessions_distance_target"),
    sa.CheckConstraint("distance_cap_km IS NULL OR distance_cap_km >= 0",
                       name="ck_planned_sessions_distance_cap"),
    sa.CheckConstraint("duration_cap_min IS NULL OR duration_cap_min >= 1",
                       name="ck_planned_sessions_duration_cap"),
    sa.CheckConstraint("cadence_target IS NULL OR cadence_target BETWEEN 120 AND 220",
                       name="ck_planned_sessions_cadence_target"),
    sa.CheckConstraint("hr_cap_bpm IS NULL OR hr_cap_bpm BETWEEN 80 AND 220",
                       name="ck_planned_sessions_hr_cap"),
    sa.CheckConstraint("carbs_target_g_h IS NULL OR carbs_target_g_h BETWEEN 0 AND 150",
                       name="ck_planned_sessions_carbs_target"),
    sa.CheckConstraint(
        f"carbs_mix IS NULL OR (carbs_target_g_h IS NOT NULL "
        f"AND carbs_mix IN ({voc.sql_values(voc.CarbMix)}))",
        name="ck_planned_sessions_carbs_mix"),
    sa.CheckConstraint(
        f"priority IS NULL OR priority IN ({voc.sql_values(voc.SessionPriority)})",
        name="ck_planned_sessions_priority"),
    sa.CheckConstraint(
        "(dplus_cap_m IS NULL OR dplus_cap_m >= 0) AND (dplus_target_m IS NULL OR "
        "dplus_target_m >= 0) AND (dminus_cap_m IS NULL OR dminus_cap_m >= 0)",
        name="ck_planned_sessions_relief"),
    sa.CheckConstraint(
        "dplus_target_m IS NULL OR dplus_cap_m IS NULL OR dplus_target_m <= dplus_cap_m",
        name="ck_planned_sessions_dplus_order"),
    sa.CheckConstraint(
        f"climb_intent IS NULL OR climb_intent IN ({voc.sql_values(voc.ClimbIntent)})",
        name="ck_planned_sessions_climb_intent"),
    sa.CheckConstraint(
        f"(climb_intent IS NOT DISTINCT FROM '{voc.ClimbIntent.POWER_HIKE}') = "
        "(power_hike_from_pct IS NOT NULL) AND (power_hike_from_pct IS NULL OR "
        "power_hike_from_pct BETWEEN 3 AND 40)",
        name="ck_planned_sessions_power_hike"),
    sa.CheckConstraint(
        f"descent_intent IS NULL OR descent_intent IN ({voc.sql_values(voc.DescentIntent)})",
        name="ck_planned_sessions_descent_intent"),
    sa.CheckConstraint(
        f"structure IS NULL OR structure IN ({voc.sql_values(voc.SessionStructure)})",
        name="ck_planned_sessions_structure"),
    sa.CheckConstraint(
        "(reps IS NULL) = (rep_seconds IS NULL) AND (reps IS NULL OR reps BETWEEN 1 AND 60) "
        "AND (rep_seconds IS NULL OR rep_seconds BETWEEN 10 AND 3600)",
        name="ck_planned_sessions_reps"),
    sa.CheckConstraint(
        "(recovery_seconds IS NULL OR (reps IS NOT NULL AND recovery_seconds BETWEEN 0 AND "
        "1800)) AND (rep_pace_s IS NULL OR (reps IS NOT NULL AND rep_pace_s BETWEEN 120 AND "
        "900))",
        name="ck_planned_sessions_rep_dose"),
    sa.CheckConstraint(
        "(override_reason IS NULL) = (override_prediction IS NULL) AND (override_reason IS "
        f"NULL OR ((reps IS NOT NULL OR blocks IS NOT NULL) AND override_reason IN "
        f"({voc.sql_values(voc.OverrideReason)})))",
        name="ck_planned_sessions_override"),
    sa.CheckConstraint(
        "(session_type IS NULL) = (level IS NULL) AND (session_type IS NULL OR "
        "((reps IS NOT NULL) <> (blocks IS NOT NULL) AND level >= 0))",
        name="ck_planned_sessions_session_type"),
    sa.CheckConstraint(
        "(blocks IS NULL OR (session_type IS NOT NULL AND jsonb_typeof(blocks) = 'array')) "
        "AND (size IS NULL OR (blocks IS NOT NULL AND size > 0))",
        name="ck_planned_sessions_blocks"),
    sa.CheckConstraint(
        "(portion_km IS NULL) = (portion_domain IS NULL) AND (portion_domain IS NULL OR "
        f"(workout = '{session_kinds.LONG}' AND portion_km > 0 AND portion_domain IN "
        f"({voc.sql_values(voc.PaceDomain)}))) AND (portion_rising IS NULL OR "
        "portion_km IS NOT NULL)",
        name="ck_planned_sessions_portion"),
    sa.CheckConstraint(
        "strength_spec IS NULL OR jsonb_typeof(strength_spec) = 'object'",
        name="ck_planned_sessions_strength_spec"),
    sa.CheckConstraint(
        f"(workout = '{session_kinds.STRENGTH}') = (strength_spec IS NOT NULL)",
        name="ck_planned_sessions_strength_owner"),
    # Possible kinds are those of the instance rulebook (`rulebook.toml`), checked when the
    # program is written: the database only keeps the shape.
    sa.CheckConstraint(
        "transition IS NULL OR transition ~ '^[a-z0-9][a-z0-9-]{0,39}$'",
        name="ck_planned_sessions_transition"),
)

session_cycles = sa.Table(
    "session_cycles", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("plan_id", UUID_PK,
              sa.ForeignKey("redline.weekly_plans.id", ondelete="CASCADE"), nullable=False),
    sa.Column("logical_key", sa.Text, nullable=False),
    sa.Column("source_session_id", UUID_PK,
              sa.ForeignKey("redline.planned_sessions.id", ondelete="CASCADE"), nullable=False),
    sa.Column("observation_id", UUID_PK,
              sa.ForeignKey("redline.observations.id"), unique=True),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("planned_for", sa.DateTime(timezone=True)),
    sa.Column("plan_digest", sa.Text, nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True)),
    sa.Column("declared_started_at", sa.DateTime(timezone=True)),
    sa.Column("observed_started_at", sa.DateTime(timezone=True)),
    sa.Column("completed_at", sa.DateTime(timezone=True)),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.UniqueConstraint("plan_id", "logical_key", name="uq_session_cycles_plan_key"),
    sa.CheckConstraint("logical_key ~ '^[a-z0-9][a-z0-9-]*$'",
                       name="ck_session_cycles_logical_key"),
    sa.CheckConstraint(
        f"state IN ({voc.sql_values(voc.CycleState)})", name="ck_session_cycles_state"),
    sa.CheckConstraint("plan_digest ~ '^[0-9a-f]{64}$'",
                       name="ck_session_cycles_plan_digest"),
)
sa.Index("ix_session_cycles_state_planned_for",
         session_cycles.c.state, session_cycles.c.planned_for)

session_predictions = sa.Table(
    "session_predictions", metadata,
    _id(),
    sa.Column("cycle_id", UUID_PK,
              sa.ForeignKey("redline.session_cycles.id", ondelete="CASCADE"),
              nullable=False, unique=True),
    sa.Column("predicted_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("predicted_pain", sa.Numeric(3, 1), nullable=False),
    sa.Column("predicted_morning_trace", sa.Text, nullable=False),
    sa.Column("predicted_hr", sa.SmallInteger, nullable=False),
    sa.Column("validity", sa.Text, nullable=False),
    sa.Column("source", sa.Text, nullable=False, server_default="messenger"),
    sa.CheckConstraint("predicted_pain BETWEEN 0 AND 10",
                       name="ck_session_predictions_pain"),
    sa.CheckConstraint("predicted_hr BETWEEN 20 AND 250",
                       name="ck_session_predictions_hr"),
    sa.CheckConstraint("predicted_morning_trace IN ('none','light','clear')",
                       name="ck_session_predictions_morning_trace"),
    sa.CheckConstraint("validity IN ('pending','valid','late')",
                       name="ck_session_predictions_validity"),
)

session_followups = sa.Table(
    "session_followups", metadata,
    _id(),
    sa.Column("cycle_id", UUID_PK,
              sa.ForeignKey("redline.session_cycles.id", ondelete="CASCADE"),
              nullable=False, unique=True),
    sa.Column("observation_id", UUID_PK,
              sa.ForeignKey("redline.observations.id"), nullable=True, unique=True),
    sa.Column("outcome", sa.Text, nullable=False, server_default="pending"),
    sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.Column("resolved_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("outcome IN ('pending','answered','unanswered')",
                       name="ck_session_followups_outcome"),
    sa.CheckConstraint(
        "(outcome = 'answered' AND observation_id IS NOT NULL AND resolved_at IS NOT NULL) OR "
        "(outcome = 'unanswered' AND observation_id IS NULL AND resolved_at IS NOT NULL) OR "
        "(outcome = 'pending' AND observation_id IS NULL AND resolved_at IS NULL)",
        name="ck_session_followups_resolution"),
)

planned_session_sources = sa.Table(
    "planned_session_sources", metadata,
    sa.Column("session_id", UUID_PK,
              sa.ForeignKey("redline.planned_sessions.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("position", sa.SmallInteger, primary_key=True),
    sa.Column("source", sa.Text, nullable=False),
    sa.CheckConstraint("position >= 1", name="ck_planned_session_sources_position"),
    sa.CheckConstraint("source <> ''", name="ck_planned_session_sources_source"),
)

# The two kinds of dated check. A PostgreSQL ENUM rather than free text: the value is
# closed in the model, so it must be closed here too.
gate_when = sa.Enum("before", "after", name="gate_when", schema="redline")

plan_gates = sa.Table(
    "plan_gates", metadata,
    _id(),
    sa.Column("revision_id", UUID_PK,
              sa.ForeignKey("redline.plan_revisions.id", ondelete="CASCADE"), nullable=False),
    sa.Column("logical_key", sa.Text, nullable=False),
    sa.Column("due_on", sa.Date, nullable=False),
    sa.Column("question", sa.Text, nullable=False),
    sa.Column("on_fail", sa.Text, nullable=False),
    # `when` and `holds` type the check: a precondition that holds named sessions back, or an
    # observation that holds nothing back. A relational store without a column silently drops
    # fields it does not know, so a revision would go in valid and come back mutilated.
    # `redline.gate_when` rather than a CHECK: the model has two values, so does the database.
    sa.Column("applies_when", gate_when, nullable=False),
    sa.Column("holds", JSONB(none_as_null=True), nullable=True),
    sa.UniqueConstraint("revision_id", "logical_key", name="uq_plan_gates_key"),
    sa.CheckConstraint("logical_key ~ '^[a-z0-9][a-z0-9-]*$'",
                       name="ck_plan_gates_logical_key"),
    sa.CheckConstraint("length(question) >= 10", name="ck_plan_gates_question"),
    sa.CheckConstraint("length(on_fail) >= 3", name="ck_plan_gates_on_fail"),
    sa.CheckConstraint(
        "(applies_when = 'before' AND jsonb_typeof(holds) = 'array' "
        "AND jsonb_array_length(holds) > 0) OR "
        "(applies_when = 'after' AND holds IS NULL)",
        name="ck_plan_gates_holds"),
)

capability_evaluations = sa.Table(
    "capability_evaluations", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("capability_number", sa.SmallInteger, nullable=False),
    sa.Column("slug", sa.Text, nullable=False),
    sa.Column("need", sa.Text, nullable=False),
    sa.Column("score", sa.SmallInteger, nullable=False),
    sa.Column("scale", sa.SmallInteger, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("evaluated_on", sa.Date, nullable=False),
    sa.Column("next_test", sa.Text),
    sa.Column("lock_reason", sa.Text),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.UniqueConstraint("athlete_id", "capability_number", "evaluated_on",
                        name="uq_capability_evaluations_day"),
    sa.CheckConstraint("score BETWEEN 0 AND scale", name="ck_capability_evaluations_score"),
    sa.CheckConstraint("capability_number BETWEEN 1 AND 9",
                       name="ck_capability_evaluations_number"),
    sa.CheckConstraint("scale BETWEEN 1 AND 9", name="ck_capability_evaluations_scale"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.CapabilityStatus)})",
                       name="ck_capability_evaluations_status"),
)

conversation_threads = sa.Table(
    "conversation_threads", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("thread_key", sa.Text, nullable=False),
    sa.Column("opened_on", sa.Date, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("follow_up_on", sa.Date),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("closed_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint(f"kind IN ({voc.sql_values(voc.ThreadKind)})",
                       name="ck_conversation_threads_kind"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.ThreadStatus)})",
                       name="ck_conversation_threads_status"),
    sa.CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)",
                       name="ck_conversation_threads_closed_at"),
    sa.UniqueConstraint("athlete_id", "thread_key", name="uq_conversation_threads_key"),
)

conversation_messages = sa.Table(
    "conversation_messages", metadata,
    _id(),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("role", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("source_key", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    # The model turn that wrote the message. Absent for the athlete, for a text the
    # service composes itself, and for messages older than the turn register.
    sa.Column("turn_id", UUID_PK,
              sa.ForeignKey("redline.agent_turns.turn_id",
                            name="fk_conversation_messages_turn_id_agent_turns")),
    sa.CheckConstraint("role IN ('athlete','coach','proactive')",
                       name="ck_conversation_messages_role"),
    sa.CheckConstraint("body <> ''", name="ck_conversation_messages_body"),
    sa.CheckConstraint("role <> 'athlete' OR turn_id IS NULL",
                       name="ck_conversation_messages_turn_id"),
    sa.UniqueConstraint("psid", "source_key", name="uq_conversation_messages_source"),
)

messenger_message_refs = sa.Table(
    "messenger_message_refs", metadata,
    sa.Column("message_id", sa.Text, primary_key=True),
    sa.Column("conversation_message_id", UUID_PK,
              sa.ForeignKey("redline.conversation_messages.id", ondelete="CASCADE",
                            name="fk_messenger_message_refs_conversation_message"),
              nullable=False),
    # A coach reply can be split into several Messenger texts. The exact body of each chunk
    # is kept here: replying to the second must not quote the whole burst indiscriminately.
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.CheckConstraint("message_id <> '' AND body <> ''",
                       name="ck_messenger_message_refs_identity"),
)

conversation_questions = sa.Table(
    "conversation_questions", metadata,
    _id(),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("fingerprint", sa.Text, nullable=False),
    sa.Column("question", sa.Text, nullable=False),
    sa.Column("source_message_id", UUID_PK,
              sa.ForeignKey("redline.conversation_messages.id", ondelete="CASCADE",
                            name="fk_conversation_questions_source_message"),
              nullable=False),
    sa.Column("source_platform_message_id", sa.Text,
              sa.ForeignKey("redline.messenger_message_refs.message_id",
                            ondelete="SET NULL",
                            name="fk_conversation_questions_source_platform")),
    sa.Column("status", sa.Text, nullable=False, server_default="open"),
    # Message explicitly examined by the coach; never a lexical match.
    sa.Column("candidate_answer_message_id", UUID_PK,
              sa.ForeignKey("redline.conversation_messages.id", ondelete="SET NULL",
                            name="fk_conversation_questions_candidate_answer")),
    sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("resolved_at", sa.DateTime(timezone=True)),
    sa.Column("review_note", sa.Text, nullable=False, server_default=""),
    sa.Column("follow_up_on", sa.Date),
    sa.CheckConstraint("length(review_note) <= 500", name="ck_conversation_questions_note"),
    sa.CheckConstraint("status = 'deferred' OR follow_up_on IS NULL",
                       name="ck_conversation_questions_follow_up"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.QuestionStatus)})",
                       name="ck_conversation_questions_status"),
    sa.CheckConstraint("(status IN ('open','deferred')) = (resolved_at IS NULL)",
                       name="ck_conversation_questions_resolution"),
)

deadlines = sa.Table(
    "deadlines", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("deadline_key", sa.Text, nullable=False),
    sa.Column("due_on", sa.Date, nullable=False),
    sa.Column("item", sa.Text, nullable=False),
    sa.Column("fact_owner", sa.Text, nullable=False),
    sa.Column("blocks", sa.Text),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("completed_on", sa.Date),
    sa.Column("kind", sa.Text, nullable=False, server_default="general"),
    sa.Column("starts_on", sa.Date),
    sa.Column("ends_on", sa.Date),
    sa.Column("context", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    # Present = an athlete action, shown in the logbook under this short label.
    # Absent = a coach working deadline, which never leaves the vault.
    sa.Column("athlete_label", sa.Text),
    sa.Column("priority", sa.Text),
    sa.Column("race_state", sa.Text),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.DeadlineStatus)})", name="ck_deadlines_status"),
    sa.CheckConstraint("athlete_label IS NULL OR char_length(athlete_label) BETWEEN 3 AND 80",
                       name="ck_deadlines_athlete_label"),
    sa.CheckConstraint("completed_on IS NULL OR status = 'done'",
                       name="ck_deadlines_completed_on"),
    sa.CheckConstraint(f"kind IN ({voc.sql_values(voc.DeadlineKind)})",
                       name="ck_deadlines_kind"),
    sa.CheckConstraint("starts_on IS NULL OR ends_on IS NULL OR starts_on <= ends_on",
                       name="ck_deadlines_range"),
    # A race, and only a race, has a priority and a state; its status follows its state.
    sa.CheckConstraint(f"priority IS NULL OR priority IN ({voc.sql_values(voc.RacePriority)})",
                       name="ck_deadlines_priority"),
    sa.CheckConstraint(
        f"race_state IS NULL OR race_state IN ({voc.sql_values(voc.RaceState)})",
        name="ck_deadlines_race_state"),
    sa.CheckConstraint(
        "(kind = 'race' AND priority IS NOT NULL AND race_state IS NOT NULL) OR "
        "(kind <> 'race' AND priority IS NULL AND race_state IS NULL)",
        name="ck_deadlines_race_fields"),
    sa.CheckConstraint(
        f"kind <> 'race' OR ((status = 'done') = "
        f"(race_state IN ({voc.sql_values(voc.CLOSED_RACE_STATES)})))",
        name="ck_deadlines_race_status"),
    sa.UniqueConstraint("athlete_id", "deadline_key", name="uq_deadlines_key"),
)
#: At most one goal: one race of priority A still active.
sa.Index("ix_deadlines_active_goal", deadlines.c.athlete_id, unique=True,
         postgresql_where=sa.text("priority = 'a' AND race_state = 'active'"))

#: An effort the athlete declared run all out: a race or a test. Declared, never inferred
#: from a session's kind or RPE; it may predate the ledger.
all_out_efforts = sa.Table(
    "all_out_efforts", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("effort_key", sa.Text, nullable=False),
    sa.Column("done_on", sa.Date, nullable=False),
    sa.Column("distance_km", sa.Numeric(7, 3), nullable=False),
    sa.Column("duration_s", sa.Numeric(8, 1), nullable=False),
    sa.Column("terrain", sa.Text, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("effort_key <> ''", name="ck_all_out_efforts_key"),
    sa.CheckConstraint("distance_km > 0", name="ck_all_out_efforts_distance"),
    sa.CheckConstraint("duration_s > 0", name="ck_all_out_efforts_duration"),
    sa.CheckConstraint(f"terrain IN ({voc.sql_values(voc.EffortTerrain)})",
                       name="ck_all_out_efforts_terrain"),
    sa.CheckConstraint(f"kind IN ({voc.sql_values(voc.EffortKind)})",
                       name="ck_all_out_efforts_kind"),
    sa.UniqueConstraint("athlete_id", "effort_key", name="uq_all_out_efforts_key"),
)

#: A calibration of the athlete's fitness, adopted on declared all-out efforts and never
#: changed: the next one is a new row, and the one in force is the latest adopted. Paces
#: are rendered from it, never stored.
fitness_calibrations = sa.Table(
    "fitness_calibrations", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("adopted_on", sa.Date, nullable=False),
    sa.Column("cs_mps", sa.Numeric(5, 3)),
    sa.Column("d_prime_m", sa.Numeric(6, 1)),
    #: Standard error of CS; NULL with two efforts, which leave no residual.
    sa.Column("cs_se_mps", sa.Numeric(5, 3)),
    sa.Column("vdot", sa.Numeric(5, 2)),
    sa.Column("vdot_sd", sa.Numeric(5, 2)),
    sa.Column("hr_first_threshold_bpm", sa.SmallInteger),
    sa.Column("hr_second_threshold_bpm", sa.SmallInteger),
    sa.Column("confidence", sa.Text, nullable=False),
    sa.Column("source", sa.Text, nullable=False),
    sa.Column("evidence", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("decided_by", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
              server_default=sa.text("timezone('utc', now())")),
    sa.CheckConstraint("cs_mps IS NOT NULL OR vdot IS NOT NULL",
                       name="ck_fitness_calibrations_reference"),
    sa.CheckConstraint("(cs_mps IS NULL) = (d_prime_m IS NULL)",
                       name="ck_fitness_calibrations_critical_speed"),
    sa.CheckConstraint("(vdot IS NULL) = (vdot_sd IS NULL)",
                       name="ck_fitness_calibrations_vdot"),
    sa.CheckConstraint(f"confidence IN ({voc.sql_values(voc.CalibrationConfidence)})",
                       name="ck_fitness_calibrations_confidence"),
    sa.CheckConstraint(f"source IN ({voc.sql_values(voc.CalibrationSource)})",
                       name="ck_fitness_calibrations_source"),
    sa.CheckConstraint(f"decided_by IN ({voc.sql_values(voc.CALIBRATION_DECIDERS)})",
                       name="ck_fitness_calibrations_decided_by"),
)

#: A stretch the athlete declared without training (injury, illness, life): an all-out
#: effort run before it is no more than an upper bound of the form after it.
training_breaks = sa.Table(
    "training_breaks", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("break_key", sa.Text, nullable=False),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date, nullable=False),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("break_key <> ''", name="ck_training_breaks_key"),
    sa.CheckConstraint("starts_on <= ends_on", name="ck_training_breaks_range"),
    sa.UniqueConstraint("athlete_id", "break_key", name="uq_training_breaks_key"),
)

#: A version of a training cycle (`redline.model.cycles`): its trame is written once, in
#: `cycle_weeks` and `cycle_key_sessions`, and only its state moves afterwards, by the
#: transitions a trigger allows. Versions of one cycle share its `cycle_key` and are
#: numbered from 1 without a gap.
cycle_versions = sa.Table(
    "cycle_versions", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("cycle_key", UUID_PK, nullable=False),
    sa.Column("version", sa.SmallInteger, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    #: The race a preparation is for, or the race a recovery follows.
    sa.Column("race_id", UUID_PK, sa.ForeignKey("redline.deadlines.id")),
    sa.Column("level", sa.Text),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date, nullable=False),
    sa.Column("template", sa.Text, nullable=False),
    sa.Column("candidate", sa.Text, nullable=False, server_default=""),
    sa.Column("levers", JSONB),
    sa.Column("goal", JSONB),
    #: The frozen inputs (`redline.model.cycles.hypotheses_of`).
    sa.Column("hypotheses", JSONB, nullable=False),
    #: The plan engine's generation that wrote the trame
    #: (`redline.model.plan_generator.PLAN_GENERATION`); 0 before it was frozen.
    sa.Column("generation", sa.SmallInteger, nullable=False, server_default="0"),
    sa.Column("risks", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("cause", JSONB, nullable=False),
    sa.Column("decision", JSONB),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("taken_at", sa.DateTime(timezone=True)),
    sa.Column("settled_at", sa.DateTime(timezone=True)),
    sa.Column("expires_at", sa.DateTime(timezone=True)),
    #: What a forecast was written from (`redline.analysis.plan_horizon.anchor`): the
    #: planner writes the forecasts anew when it changes.
    sa.Column("forecast_anchor", sa.Text),
    #: The forecast a version was put in force in place of: what it changes against it.
    sa.Column("forecast_id", UUID_PK, sa.ForeignKey("redline.cycle_versions.id")),
    sa.CheckConstraint("version >= 1", name="ck_cycle_versions_number"),
    sa.CheckConstraint("generation >= 0", name="ck_cycle_versions_generation"),
    sa.CheckConstraint(f"kind IN ({voc.sql_values(voc.CycleKind)})",
                       name="ck_cycle_versions_kind"),
    sa.CheckConstraint(f"state IN ({voc.sql_values(voc.CycleVersionState)})",
                       name="ck_cycle_versions_state"),
    sa.CheckConstraint(f"level IS NULL OR level IN ({voc.sql_values(voc.GeneralLevel)})",
                       name="ck_cycle_versions_level"),
    sa.CheckConstraint("(kind = 'general') = (level IS NOT NULL)",
                       name="ck_cycle_versions_general_level"),
    sa.CheckConstraint("kind <> 'preparation' OR race_id IS NOT NULL",
                       name="ck_cycle_versions_preparation_race"),
    sa.CheckConstraint("starts_on <= ends_on", name="ck_cycle_versions_range"),
    sa.CheckConstraint("extract(isodow FROM starts_on) = 1 AND extract(isodow FROM ends_on) = 7",
                       name="ck_cycle_versions_weeks"),
    sa.CheckConstraint(f"cause->>'kind' IN ({voc.sql_values(voc.CycleCause)})",
                       name="ck_cycle_versions_cause"),
    sa.CheckConstraint("state <> 'proposed' OR expires_at IS NOT NULL",
                       name="ck_cycle_versions_expiry"),
    sa.CheckConstraint("state <> 'forecast' OR forecast_anchor IS NOT NULL",
                       name="ck_cycle_versions_forecast"),
    sa.UniqueConstraint("cycle_key", "version", name="uq_cycle_versions_number"),
)

#: One week of a version's trame.
cycle_weeks = sa.Table(
    "cycle_weeks", metadata,
    sa.Column("cycle_version_id", UUID_PK,
              sa.ForeignKey("redline.cycle_versions.id"), primary_key=True),
    sa.Column("iso_week", sa.Text, primary_key=True),
    sa.Column("phase", sa.Text, nullable=False),
    sa.Column("deload", sa.Boolean, nullable=False),
    sa.Column("volume_km", sa.Numeric(5, 1), nullable=False),
    sa.Column("long_run_km", sa.Numeric(5, 1), nullable=False),
    sa.Column("qualities", sa.SmallInteger, nullable=False),
    #: The part of the long run run at an intensity, all four or none.
    sa.Column("segment_km", sa.Numeric(5, 1)),
    sa.Column("segment_ref", sa.Text),
    sa.Column("segment_low", sa.Numeric(5, 1)),
    sa.Column("segment_high", sa.Numeric(5, 1)),
    #: The portion's effort domain, and whether it rises from the easy pace to its band.
    sa.Column("segment_domain", sa.Text),
    sa.Column("segment_rising", sa.Boolean, nullable=False, server_default=sa.false()),
    #: The week's strength: its sessions and their dose, the traits it leaves out, how close
    #: to the race the last session may go; all NULL in a version generated before it.
    sa.Column("strength_sessions", sa.SmallInteger),
    sa.Column("strength_dose", sa.Text),
    sa.Column("strength_drop_traits", sa.ARRAY(sa.Text)),
    sa.Column("strength_last_days", sa.SmallInteger),
    #: The longest run of a recovery week; NULL in any other week.
    sa.Column("run_km_max", sa.Numeric(5, 1)),
    sa.CheckConstraint("iso_week ~ '^20[0-9]{2}-W(0[1-9]|[1-4][0-9]|5[0-3])$'",
                       name="ck_cycle_weeks_iso_week"),
    sa.CheckConstraint(f"phase IN ({voc.sql_values(voc.PlanPhase)})",
                       name="ck_cycle_weeks_phase"),
    sa.CheckConstraint("volume_km >= 0 AND long_run_km >= 0 AND qualities >= 0",
                       name="ck_cycle_weeks_figures"),
    sa.CheckConstraint("run_km_max IS NULL OR (phase = 'recovery' AND run_km_max > 0)",
                       name="ck_cycle_weeks_run_max"),
    sa.CheckConstraint(
        "(segment_km IS NULL) = (segment_ref IS NULL) AND (segment_ref IS NULL) = "
        "(segment_low IS NULL) AND (segment_low IS NULL) = (segment_high IS NULL)",
        name="ck_cycle_weeks_segment"),
    sa.CheckConstraint(f"segment_ref IS NULL OR segment_ref IN ({voc.sql_values(voc.IntensityRef)})",
                       name="ck_cycle_weeks_segment_ref"),
    sa.CheckConstraint(
        "(segment_domain IS NULL) = (segment_km IS NULL) AND (segment_domain IS NULL OR "
        f"segment_domain IN ({voc.sql_values(voc.PaceDomain)})) AND (NOT segment_rising OR "
        "segment_km IS NOT NULL)",
        name="ck_cycle_weeks_segment_domain"),
    sa.CheckConstraint(
        "(strength_sessions IS NULL) = (strength_dose IS NULL) AND (strength_sessions IS NULL "
        "OR strength_sessions BETWEEN 0 AND 4) AND (strength_dose IS NULL OR strength_dose IN "
        f"({voc.sql_values(voc.StrengthDose)})) AND (strength_drop_traits IS NULL OR "
        "strength_sessions IS NOT NULL) AND (strength_last_days IS NULL OR "
        "(strength_sessions IS NOT NULL AND strength_last_days BETWEEN 0 AND 14))",
        name="ck_cycle_weeks_strength"),
)

#: A key session of a version's trame, in its week.
cycle_key_sessions = sa.Table(
    "cycle_key_sessions", metadata,
    _id(),
    sa.Column("cycle_version_id", UUID_PK, nullable=False),
    sa.Column("iso_week", sa.Text, nullable=False),
    sa.Column("position", sa.SmallInteger, nullable=False),
    sa.Column("workout", sa.Text, nullable=False),
    sa.Column("role", sa.Text, nullable=False),
    #: The dose, `[[variable, value], ...]` in the ladder's order; NULL for a test.
    sa.Column("dose", JSONB),
    sa.Column("intensity_ref", sa.Text),
    sa.Column("intensity_low", sa.Numeric(5, 1)),
    sa.Column("intensity_high", sa.Numeric(5, 1)),
    #: The transition kind a first time stands for; NULL for any other role.
    sa.Column("transition", sa.Text),
    #: The session type served, at its intent's level and its size, all four or none:
    #: none for a test, a first time, or a key session written before the session types.
    sa.Column("intent", sa.Text),
    sa.Column("session_type", sa.Text),
    sa.Column("level", sa.SmallInteger),
    sa.Column("size", sa.Integer),
    #: What the key session is to its week; NULL for a test, a first time, or a key
    #: session of a version generated before the roles.
    sa.Column("slot_role", sa.Text),
    #: The type's blocks at its size when no dose carries them (`session_types.payload`).
    sa.Column("blocks", JSONB(none_as_null=True)),
    sa.ForeignKeyConstraint(["cycle_version_id", "iso_week"],
                            ["redline.cycle_weeks.cycle_version_id",
                             "redline.cycle_weeks.iso_week"],
                            name="fk_cycle_key_sessions_week"),
    sa.CheckConstraint(f"role IN ({voc.sql_values(voc.KeyRole)})",
                       name="ck_cycle_key_sessions_role"),
    sa.CheckConstraint(f"(role = '{voc.KeyRole.FIRST}') = (transition IS NOT NULL)",
                       name="ck_cycle_key_sessions_first"),
    sa.CheckConstraint(
        "(intensity_ref IS NULL) = (intensity_low IS NULL) AND "
        "(intensity_low IS NULL) = (intensity_high IS NULL)",
        name="ck_cycle_key_sessions_intensity"),
    sa.CheckConstraint(
        f"intensity_ref IS NULL OR intensity_ref IN ({voc.sql_values(voc.IntensityRef)})",
        name="ck_cycle_key_sessions_intensity_ref"),
    sa.CheckConstraint(
        "(intent IS NULL) = (session_type IS NULL) AND (session_type IS NULL) = "
        "(level IS NULL) AND (size IS NULL OR level IS NOT NULL) AND (level IS NULL OR "
        "level >= 0)",
        name="ck_cycle_key_sessions_session_type"),
    sa.CheckConstraint(
        "blocks IS NULL OR (session_type IS NOT NULL AND jsonb_typeof(blocks) = 'array')",
        name="ck_cycle_key_sessions_blocks"),
    sa.CheckConstraint(f"intent IS NULL OR intent IN ({voc.sql_values(voc.SessionIntent)})",
                       name="ck_cycle_key_sessions_intent"),
    sa.CheckConstraint(
        f"slot_role IS NULL OR (session_type IS NOT NULL AND slot_role IN "
        f"({voc.sql_values(voc.SlotRole)}))",
        name="ck_cycle_key_sessions_slot_role"),
    sa.UniqueConstraint("cycle_version_id", "iso_week", "position",
                        name="uq_cycle_key_sessions_position"),
)

def _day_state(table: str) -> list:
    """How a day presents itself (`redline.model.week_days`): the kind and its details."""
    return [
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("minutes", sa.SmallInteger),
        sa.Column("pace", sa.Text),
        sa.Column("required", sa.Boolean),
        sa.Column("sport", sa.Text),
        sa.Column("demanding", sa.Boolean),
        sa.Column("run_too", sa.Boolean),
        sa.CheckConstraint(f"kind IN ({voc.sql_values(voc.DayKind)})", name=f"ck_{table}_kind"),
        sa.CheckConstraint("minutes IS NULL OR minutes BETWEEN 10 AND 600",
                           name=f"ck_{table}_minutes"),
        sa.CheckConstraint(f"pace IS NULL OR pace IN ({voc.sql_values(voc.GroupPace)})",
                           name=f"ck_{table}_pace"),
        sa.CheckConstraint("sport IS NULL OR char_length(sport) BETWEEN 1 AND 40",
                           name=f"ck_{table}_sport"),
    ]


#: A day that comes back every week: the athlete's habits, with a start and an optional end.
day_habits = sa.Table(
    "day_habits", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("weekday", sa.SmallInteger, nullable=False),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date),
    *_day_state("day_habits"),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("weekday BETWEEN 1 AND 7", name="ck_day_habits_weekday"),
    sa.CheckConstraint("ends_on IS NULL OR starts_on <= ends_on", name="ck_day_habits_range"),
)

#: The week the athlete declares (`redline.model.week_settings`), from a day on; a change
#: made the same day replaces that day's.
declared_starts = sa.Table(
    "declared_starts", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("declared_on", sa.Date, primary_key=True),
    sa.Column("start_km", sa.Numeric(5, 1), nullable=False),
    sa.Column("start_long_km", sa.Numeric(5, 1), nullable=False),
    sa.Column("decision", JSONB, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("start_km > 0 AND start_long_km > 0 AND start_long_km <= start_km",
                       name="ck_declared_starts_km"),
)

week_settings = sa.Table(
    "week_settings", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("starts_on", sa.Date, primary_key=True),
    sa.Column("runs_per_week", sa.SmallInteger),
    sa.Column("long_run_weekdays", sa.ARRAY(sa.SmallInteger)),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("runs_per_week IS NULL OR runs_per_week BETWEEN 1 AND 7",
                       name="ck_week_settings_runs"),
    sa.CheckConstraint(
        "long_run_weekdays IS NULL OR (cardinality(long_run_weekdays) BETWEEN 1 AND 7 AND "
        "1 <= ALL(long_run_weekdays) AND 7 >= ALL(long_run_weekdays))",
        name="ck_week_settings_long_run_weekdays"),
)

#: A day the athlete stated for a given week; it outweighs a habit on that date.
stated_days = sa.Table(
    "stated_days", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("day", sa.Date, primary_key=True),
    *_day_state("stated_days"),
    sa.Column("stated_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
)

#: A revision the coach proposes for a week, built on its active revision. None of them
#: prescribes anything until the athlete takes one; a new set replaces the open ones.
plan_proposals = sa.Table(
    "plan_proposals", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("week", sa.Text, nullable=False),
    sa.Column("based_on", sa.SmallInteger, nullable=False),
    sa.Column("position", sa.SmallInteger, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("revision", JSONB, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("settled_at", sa.DateTime(timezone=True)),
    sa.Column("outcome", sa.Text),
    sa.CheckConstraint("char_length(title) BETWEEN 3 AND 80", name="ck_plan_proposals_title"),
    sa.CheckConstraint("position BETWEEN 1 AND 3", name="ck_plan_proposals_position"),
    sa.CheckConstraint("outcome IS NULL OR outcome IN ('taken','dismissed','superseded')",
                       name="ck_plan_proposals_outcome"),
    sa.CheckConstraint("(outcome IS NULL) = (settled_at IS NULL)",
                       name="ck_plan_proposals_settled"),
)

gear_items = sa.Table(
    "gear_items", metadata,
    sa.Column("gear_id", sa.Text, primary_key=True),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("role", sa.Text, nullable=False),
    sa.Column("retire_at_km", sa.Numeric(7, 1), nullable=False),
    sa.Column("strava_distance_km", sa.Numeric(9, 1)),
    sa.Column("distance_synced_at", sa.DateTime(timezone=True)),
    sa.Column("primary", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("status", sa.Text, nullable=False, server_default="active"),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("gear_id <> '' AND name <> ''", name="ck_gear_items_identity"),
    sa.CheckConstraint("retire_at_km > 0", name="ck_gear_items_retire"),
    sa.CheckConstraint("strava_distance_km IS NULL OR strava_distance_km >= 0",
                       name="ck_gear_items_strava_distance"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.GearStatus)})", name="ck_gear_items_status"),
)

coach_predictions = sa.Table(
    "coach_predictions", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("prediction_key", sa.Text, nullable=False),
    sa.Column("domain", sa.Text, nullable=False),
    sa.Column("statement", sa.Text, nullable=False),
    sa.Column("probability", sa.Numeric(4, 3), nullable=False),
    sa.Column("due_on", sa.Date, nullable=False),
    sa.Column("direction", sa.Text, nullable=False, server_default="neutral"),
    sa.Column("status", sa.Text, nullable=False, server_default="open"),
    sa.Column("outcome", sa.Boolean),
    sa.Column("brier_score", sa.Numeric(7, 6)),
    sa.Column("challenge", sa.Text),
    sa.Column("challenged_at", sa.DateTime(timezone=True)),
    sa.Column("used_at", sa.DateTime(timezone=True)),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("resolved_at", sa.DateTime(timezone=True)),
    # The observation that settles the prediction: once written, the prediction settles by
    # itself; with the date passed without it, it becomes `void`, never false.
    sa.Column("resolves_kind", sa.Text),
    sa.Column("resolves_on", sa.Date),
    # The zone whose waking pain settles the prediction.
    sa.Column("resolves_zone", sa.Text),
    sa.Column("success_op", sa.Text),
    sa.Column("success_value", sa.Numeric(4, 1)),
    # Why a prediction failed or could not be tested; the calibration counts each reason.
    sa.Column("outcome_reason", sa.Text),
    sa.UniqueConstraint("athlete_id", "prediction_key", name="uq_coach_predictions_key"),
    sa.CheckConstraint("probability BETWEEN 0 AND 1", name="ck_coach_predictions_probability"),
    sa.CheckConstraint(f"direction IN ({voc.sql_values(voc.Direction)})",
                       name="ck_coach_predictions_direction"),
    sa.CheckConstraint("status IN ('open','resolved','void')",
                       name="ck_coach_predictions_status"),
    sa.CheckConstraint(
        "(status = 'resolved' AND outcome IS NOT NULL AND brier_score IS NOT NULL "
        "AND resolved_at IS NOT NULL) OR "
        "(status = 'open' AND outcome IS NULL AND brier_score IS NULL AND resolved_at IS NULL) OR "
        "(status = 'void' AND outcome IS NULL AND brier_score IS NULL AND resolved_at IS NOT NULL)",
        name="ck_coach_predictions_resolution"),
    sa.CheckConstraint(
        "(resolves_kind IS NULL AND resolves_on IS NULL AND resolves_zone IS NULL "
        "AND success_op IS NULL AND success_value IS NULL) OR "
        f"(resolves_kind IN ('{session_kinds.WAKE_TRACE}') "
        "AND resolves_on IS NOT NULL AND resolves_zone IS NOT NULL "
        "AND success_op IN ('<=','<','>=','>','=') "
        "AND success_value IS NOT NULL AND resolves_on <= due_on)",
        name="ck_coach_predictions_resolves"),
    sa.CheckConstraint(prediction_model.OUTCOME_REASON_RULE,
                       name="ck_coach_predictions_outcome_reason"),
    sa.ForeignKeyConstraint(["athlete_id", "resolves_zone"],
                            ["redline.pain_zones.athlete_id", "redline.pain_zones.slug"],
                            name="fk_coach_predictions_zone"),
)

# Easy-run permit: the coach's choice for a delegated easy run, sealed BEFORE the athlete
# decides. Immutable: a second identical write is idempotent, a different write is
# refused -- a choice corrected after the fact proves nothing.
permit_choices = sa.Table(
    "permit_choices", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("domain", sa.Text, nullable=False, server_default="easy"),
    sa.Column("iso_week", sa.Text, nullable=False),
    sa.Column("session_key", sa.Text, nullable=False),
    sa.Column("scheduled_on", sa.Date, nullable=False),
    sa.Column("coach_minutes", sa.SmallInteger, nullable=False),
    sa.Column("prediction_key", sa.Text, nullable=False),
    sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.UniqueConstraint("athlete_id", "iso_week", "session_key", name="uq_permit_choices_session"),
    sa.CheckConstraint("domain IN ('easy')", name="ck_permit_choices_domain"),
    sa.CheckConstraint("iso_week ~ '^20[0-9]{2}-W[0-9]{2}$'", name="ck_permit_choices_week"),
    sa.CheckConstraint("session_key ~ '^[a-z0-9][a-z0-9-]*$'", name="ck_permit_choices_key"),
    sa.CheckConstraint("coach_minutes BETWEEN 10 AND 180", name="ck_permit_choices_minutes"),
    sa.CheckConstraint("prediction_key <> ''", name="ck_permit_choices_prediction"),
)

correction_deliveries = sa.Table(
    "correction_deliveries", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("correction_key", sa.Text, nullable=False),
    sa.Column("summary", sa.Text, nullable=False),
    sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("delivered_at", sa.DateTime(timezone=True)),
    sa.UniqueConstraint("athlete_id", "correction_key", name="uq_correction_deliveries_key"),
    sa.CheckConstraint("correction_key <> '' AND summary <> ''",
                       name="ck_correction_deliveries_identity"),
)

agent_sessions = sa.Table(
    "agent_sessions", metadata,
    sa.Column("psid", sa.Text, primary_key=True),
    sa.Column("provider", sa.Text, nullable=False),
    sa.Column("session_id", sa.Text, nullable=False),
    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    # Fingerprint of the instructions the session was opened under. A session is derived from
    # its prompt: when the prompt changes, the session is stale (see
    # `redline.service.prompts.STYLE_DIGEST`). Nullable: older sessions carry none, and an
    # absent fingerprint is treated as a stale one.
    sa.Column("prompt_digest", sa.Text),
    sa.CheckConstraint("provider IN ('codex','claude')", name="ck_agent_sessions_provider"),
    sa.CheckConstraint("psid <> '' AND session_id <> ''", name="ck_agent_sessions_identity"),
)

#: What produced a model turn, written once whatever its outcome. Behaviour drifts from
#: one model or prompt version to the next: without this register, two replies can only
#: be compared by guessing what wrote them. Never purged; append-only for the service.
agent_turns = sa.Table(
    "agent_turns", metadata,
    sa.Column("turn_id", UUID_PK, primary_key=True),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("provider", sa.Text, nullable=False),
    sa.Column("route", sa.Text, nullable=False),
    # The model the provider says answered, else the one requested; absent when the
    # provider chose its own default and did not name it.
    sa.Column("model", sa.Text),
    sa.Column("model_reported", sa.Boolean, nullable=False),
    sa.Column("effort", sa.Text),
    # `redline.service.prompts.instruction_digest`: baked style plus normative vault files.
    sa.Column("instruction_digest", sa.Text, nullable=False),
    # The rulebook file in force, instance or engine default.
    sa.Column("rulebook_digest", sa.Text, nullable=False),
    # `VaultRepo.runtime_tree`: the engine code, its tool allowlist and its migrations.
    # Absent when the engine checkout cannot be read.
    sa.Column("engine_tree", sa.Text),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("provider IN ('codex','claude')", name="ck_agent_turns_provider"),
    sa.CheckConstraint("psid <> '' AND route <> '' AND instruction_digest <> '' "
                       "AND rulebook_digest <> ''", name="ck_agent_turns_identity"),
    sa.CheckConstraint("NOT model_reported OR model IS NOT NULL",
                       name="ck_agent_turns_model_reported"),
)

#: What each provider call consumed, as the provider reports it: one row per call, so a
#: turn retried or continued counts every call it made. The cost is what the call would
#: be billed at API prices, reported even when a subscription pays for it. `turn_id`
#: carries no foreign key: a call is recorded before its turn's identity row. Never
#: purged; append-only for the service.
agent_calls = sa.Table(
    "agent_calls", metadata,
    _id(),
    sa.Column("turn_id", UUID_PK),
    sa.Column("psid", sa.Text),
    sa.Column("provider", sa.Text, nullable=False),
    sa.Column("purpose", sa.Text, nullable=False),
    sa.Column("model", sa.Text),
    # Absent when the provider reports no price.
    sa.Column("cost_usd", sa.Numeric(12, 6)),
    sa.Column("input_tokens", sa.Integer, nullable=False),
    sa.Column("output_tokens", sa.Integer, nullable=False),
    sa.Column("cache_read_tokens", sa.Integer, nullable=False),
    sa.Column("cache_write_tokens", sa.Integer, nullable=False),
    sa.Column("duration_ms", sa.Integer),
    # The model requests the call made; absent when the provider does not say.
    sa.Column("requests", sa.Integer),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("provider IN ('codex','claude')", name="ck_agent_calls_provider"),
    sa.CheckConstraint(f"purpose IN ({voc.sql_values(voc.CallPurpose)})",
                       name="ck_agent_calls_purpose"),
    sa.CheckConstraint("psid IS NULL OR psid <> ''", name="ck_agent_calls_psid"),
    sa.CheckConstraint("purpose <> 'turn' OR turn_id IS NOT NULL", name="ck_agent_calls_turn"),
    sa.CheckConstraint("cost_usd IS NULL OR cost_usd >= 0", name="ck_agent_calls_cost"),
    sa.CheckConstraint("input_tokens >= 0 AND output_tokens >= 0 AND cache_read_tokens >= 0 "
                       "AND cache_write_tokens >= 0", name="ck_agent_calls_tokens"),
    sa.CheckConstraint("duration_ms IS NULL OR duration_ms >= 0",
                       name="ck_agent_calls_duration"),
    sa.CheckConstraint("requests IS NULL OR requests >= 0", name="ck_agent_calls_requests"),
    sa.Index("ix_agent_calls_created_at", "created_at"),
    sa.Index("ix_agent_calls_turn_id", "turn_id"),
)

#: Every weekly and monthly review the engine applied or refused: what the model read,
#: what it returned and what the engine refused in it, so that a review can be replayed
#: and a later one can see what an earlier one quoted. Append-only for the service.
review_records = sa.Table(
    "review_records", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("turn_id", UUID_PK, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    # The ISO week that closed, or the month (`YYYY-MM`) looked back on.
    sa.Column("period", sa.Text, nullable=False),
    sa.Column("dossier", sa.Text, nullable=False),
    # The last output the model returned; absent when no attempt returned one.
    sa.Column("output", JSONB(none_as_null=True)),
    # Every attempt's refusals, in order: an empty last list is an applied review.
    sa.Column("refusals", JSONB, nullable=False),
    sa.Column("outcome", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("kind IN ('weekly','monthly')", name="ck_review_records_kind"),
    sa.CheckConstraint("outcome IN ('applied','refused','failed')",
                       name="ck_review_records_outcome"),
    sa.CheckConstraint("period <> ''", name="ck_review_records_period"),
    sa.Index("ix_review_records_kind_created_at", "athlete_id", "kind", "created_at"),
)

handoffs = sa.Table(
    "handoffs", metadata,
    sa.Column("psid", sa.Text, primary_key=True),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)

inbound_activity_states = sa.Table(
    "inbound_activity_states", metadata,
    sa.Column("psid", sa.Text, primary_key=True),
    sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=False),
)

inbound_messages = sa.Table(
    "inbound_messages", metadata,
    sa.Column("message_id", sa.Text, primary_key=True),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("reply_to_message_id", sa.Text),
    sa.Column("status", sa.Text, nullable=False, server_default="pending"),
    sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("completed_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("message_id <> '' AND psid <> ''", name="ck_inbound_messages_identity"),
    sa.CheckConstraint("reply_to_message_id IS NULL OR reply_to_message_id <> ''",
                       name="ck_inbound_messages_reply"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.InboundStatus)})", name="ck_inbound_messages_status"),
    sa.CheckConstraint("kind IN ('text','postback','sticker','attachment')",
                       name="ck_inbound_messages_kind"),
)

patience_notifications = sa.Table(
    "patience_notifications", metadata,
    sa.Column("singleton", sa.Boolean, primary_key=True, server_default=sa.true()),
    sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("singleton", name="ck_patience_notifications_singleton"),
)

athlete_activity_states = sa.Table(
    "athlete_activity_states", metadata,
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), primary_key=True),
    sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
)

strength_report_daily_quotas = sa.Table(
    "strength_report_daily_quotas", metadata,
    sa.Column("quota_on", sa.Date, primary_key=True),
    sa.Column("accepted_count", sa.Integer, nullable=False),
    sa.CheckConstraint("accepted_count >= 0", name="ck_strength_report_daily_quotas_count"),
)

proactive_delivery_budgets = sa.Table(
    "proactive_delivery_budgets", metadata,
    sa.Column("budget_on", sa.Date, primary_key=True),
    sa.Column("sent_count", sa.Integer, nullable=False),
    sa.Column("last_sent_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("sent_count >= 0", name="ck_proactive_delivery_budgets_count"),
)

proactive_jobs = sa.Table(
    "proactive_jobs", metadata,
    sa.Column("job_key", sa.Text, primary_key=True),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("detail", sa.Text, nullable=False, server_default=""),
    sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True)),
    sa.Column("priority", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("status", sa.Text, nullable=False, server_default="pending"),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("completed_at", sa.DateTime(timezone=True)),
    # Why a job stopped without delivering. `done` means delivered or deliberately silent;
    # `failed` means lost, and the cause stays readable without a log.
    sa.Column("last_error", sa.Text, nullable=False, server_default=""),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.JobStatus)})",
                       name="ck_proactive_jobs_status"),
    sa.CheckConstraint(
        f"kind IN ({voc.sql_values(voc.ProactiveKind)})",
        name="ck_proactive_jobs_kind"),
    sa.CheckConstraint("length(last_error) <= 500", name="ck_proactive_jobs_last_error"),
    sa.CheckConstraint("attempts >= 0", name="ck_proactive_jobs_attempts"),
    sa.CheckConstraint("expires_at IS NULL OR expires_at >= due_at",
                       name="ck_proactive_jobs_expiry"),
)

proactive_markers = sa.Table(
    "proactive_markers", metadata,
    sa.Column("marker_key", sa.Text, primary_key=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("marker_key <> ''", name="ck_proactive_markers_key"),
)

proactive_messages = sa.Table(
    "proactive_messages", metadata,
    _id(),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("source_key", sa.Text, nullable=False),
    sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("angle", sa.Text),
    sa.Column("summary", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.UniqueConstraint("athlete_id", "source_key", name="uq_proactive_messages_source_key"),
    sa.CheckConstraint("source_key <> ''", name="ck_proactive_messages_source_key"),
    sa.CheckConstraint("summary <> ''", name="ck_proactive_messages_summary"),
    sa.CheckConstraint(
        "kind IN ('decision','morning','debrief','weekly','monthly','correction','other')",
        name="ck_proactive_messages_kind"),
)

strength_report_claims = sa.Table(
    "strength_report_claims", metadata,
    sa.Column("session_key", sa.Text, primary_key=True),
    sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
)

strength_session_links = sa.Table(
    "strength_session_links", metadata,
    # Raw capability in the fragment and the browser only. A backup leak or an SQL read must
    # not be enough to open a session.
    sa.Column("token_hash", sa.Text, primary_key=True),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("session_key", sa.Text, nullable=False),
    sa.Column("snapshot", JSONB, nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("revoked_at", sa.DateTime(timezone=True)),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'",
                       name="ck_strength_session_links_token_hash"),
    sa.CheckConstraint("psid <> ''", name="ck_strength_session_links_psid"),
    sa.CheckConstraint("session_key <> '' AND char_length(session_key) <= 64",
                       name="ck_strength_session_links_session_key"),
    sa.CheckConstraint("jsonb_typeof(snapshot) = 'object'",
                       name="ck_strength_session_links_snapshot"),
    sa.CheckConstraint("expires_at > created_at",
                       name="ck_strength_session_links_expiry"),
    sa.CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at",
                       name="ck_strength_session_links_revocation"),
)

delivery_debts = sa.Table(
    "delivery_debts", metadata,
    sa.Column("psid", sa.Text, primary_key=True),
    sa.Column("iso_week", sa.Text, nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("iso_week ~ '^20[0-9]{2}-W(0[1-9]|[1-4][0-9]|5[0-3])$'",
                       name="ck_delivery_debts_week"),
    sa.CheckConstraint("revision >= 1", name="ck_delivery_debts_revision"),
)

outbound_deliveries = sa.Table(
    "outbound_deliveries", metadata,
    sa.Column("source_key", sa.Text, primary_key=True),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("payload_digest", sa.Text, nullable=False),
    # The computed envelope itself: a resume RETURNS it instead of redoing the model turn that
    # produced it. `prepared` = computed, not yet attempted (proactive held back because the
    # athlete is writing, for example).
    sa.Column("payload", JSONB),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="1"),
    sa.Column("last_error", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
              server_default=UTC_NOW),
    sa.CheckConstraint("source_key <> '' AND psid <> ''",
                       name="ck_outbound_deliveries_identity"),
    sa.CheckConstraint("payload_digest ~ '^[0-9a-f]{64}$'",
                       name="ck_outbound_deliveries_digest"),
    sa.CheckConstraint(f"status IN ({voc.sql_values(voc.DeliveryStatus)})",
                       name="ck_outbound_deliveries_status"),
    sa.CheckConstraint("payload IS NULL OR jsonb_typeof(payload) = 'object'",
                       name="ck_outbound_deliveries_payload"),
    sa.CheckConstraint("attempts >= 1", name="ck_outbound_deliveries_attempts"),
)

turn_scopes = sa.Table(
    "turn_scopes", metadata,
    sa.Column("turn_id", UUID_PK, primary_key=True),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("psid <> ''", name="ck_turn_scopes_psid"),
)

turn_commands = sa.Table(
    "turn_commands", metadata,
    _id(),
    sa.Column("turn_id", UUID_PK, nullable=False),
    sa.Column("command_key", sa.Text, nullable=False, unique=True),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("payload", JSONB, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("applied_at", sa.DateTime(timezone=True)),
    # Already-applied `proactive_message.add` rows stay as the idempotence proof of past turns,
    # but no new intention of this type can be created: it has no handler.
    sa.CheckConstraint(
        "kind IN (" + ",".join(f"'{kind}'" for kind in commands.ACTIVE) + ") OR "
        "(kind = 'proactive_message.add' AND applied_at IS NOT NULL)",
        name="ck_turn_commands_kind"),
    sa.CheckConstraint("command_key <> ''", name="ck_turn_commands_command_key"),
)

projection_states = sa.Table(
    "projection_states", metadata,
    sa.Column("singleton", sa.Boolean, primary_key=True, server_default=sa.true()),
    sa.Column("dirty_since", sa.DateTime(timezone=True)),
    sa.Column("last_projected_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("singleton", name="ck_projection_states_singleton"),
)

audit_events = sa.Table(
    "audit_events", metadata,
    _id(),
    sa.Column("actor", sa.Text, nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("aggregate_type", sa.Text, nullable=False),
    sa.Column("aggregate_id", UUID_PK, nullable=False),
    sa.Column("payload", JSONB, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
)


# Invariants that look at the OLD row, which this file would otherwise not mention.
#
# A CHECK judges an isolated row. "A known measure is immutable", "revisions are
# contiguous", "the audit is append-only" compare the old value to the new one: they are
# triggers, and they lived ONLY in the migrations that created them. Consequences:
# `alembic check` compares metadata, so it cannot see them nor their disappearance; and
# anyone reading this file -- the canonical schema -- could not know they exist.
#
# What is declared here is their PRESENCE, not their body: duplicating the PL/pgSQL would
# make two sources of truth for one function. `test_postgres_storage.py` compares this
# table to `pg_trigger` both ways -- nothing missing, nothing unknown -- and the SQL
# UPDATE/DELETE tests prove their bodies actually bite.
TRIGGERS: dict[str, str] = {
    "trg_measurement_history": "observation_metrics",
    "trg_pain_reading_history": "pain_readings",
    "trg_plan_revision_contiguous": "plan_revisions",
    "trg_plan_revision_immutable": "plan_revisions",
    "trg_audit_event_immutable": "audit_events",
    "trg_proactive_message_immutable": "proactive_messages",
    "trg_strength_session_link_immutable": "strength_session_links",
    "trg_fitness_calibration_immutable": "fitness_calibrations",
    "trg_cycle_version_contiguous": "cycle_versions",
    "trg_cycle_version_immutable": "cycle_versions",
    "trg_cycle_week_immutable": "cycle_weeks",
    "trg_cycle_key_session_immutable": "cycle_key_sessions",
}


# Indexes are part of the current model, so Alembic can detect their drift.
sa.Index("ix_observations_day", observations.c.athlete_id, observations.c.occurred_on.desc())
sa.Index("ix_observations_supersedes", observations.c.supersedes_id)
sa.Index("ix_turn_commands_pending", turn_commands.c.turn_id,
         postgresql_where=turn_commands.c.applied_at.is_(None))
sa.Index("ix_turn_scopes_created", turn_scopes.c.created_at)
# A question can only be open once; once resolved, the same question asked later is a new
# question (a daily "how do you feel this morning?" must not stay "already handled" for
# good).
sa.Index("ix_conversation_questions_open_fingerprint",
         conversation_questions.c.psid, conversation_questions.c.fingerprint, unique=True,
         postgresql_where=conversation_questions.c.status.in_(("open", "deferred")))
sa.Index("ix_proactive_jobs_claim", proactive_jobs.c.priority.desc(), proactive_jobs.c.due_at,
         postgresql_where=proactive_jobs.c.status == "pending")
sa.Index("ix_proactive_messages_sent_at", proactive_messages.c.athlete_id,
         proactive_messages.c.sent_at.desc())
sa.Index("ix_outbound_deliveries_updated", outbound_deliveries.c.updated_at)
sa.Index("ix_inbound_messages_received", inbound_messages.c.received_at)
sa.Index("ix_inbound_messages_pending", inbound_messages.c.received_at,
         postgresql_where=inbound_messages.c.status == "pending")
sa.Index("ix_conversation_messages_recent", conversation_messages.c.psid,
         conversation_messages.c.created_at.desc())
sa.Index("ix_conversation_messages_fts",
         sa.text("to_tsvector('french'::regconfig, body)"),
         postgresql_using="gin", _table=conversation_messages)
sa.Index("ix_messenger_message_refs_conversation", messenger_message_refs.c.conversation_message_id)
sa.Index("ix_strength_session_links_expiry", strength_session_links.c.expires_at)
sa.Index("ix_conversation_questions_open", conversation_questions.c.psid,
         postgresql_where=conversation_questions.c.status == "open")
sa.Index("ix_coach_predictions_due", coach_predictions.c.due_on,
         postgresql_where=coach_predictions.c.status == "open")
sa.Index("ix_coach_predictions_resolves", coach_predictions.c.resolves_kind,
         coach_predictions.c.resolves_on,
         postgresql_where=sa.text("status = 'open' AND resolves_kind IS NOT NULL"))
sa.Index("ix_audit_events_created", audit_events.c.created_at)
# At most one cycle in force; "at least one" is the planner's invariant.
sa.Index("ix_cycle_versions_active", cycle_versions.c.athlete_id, unique=True,
         postgresql_where=cycle_versions.c.state == "active")

notebook_entries = sa.Table(
    "notebook_entries", metadata,
    _id(),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("source_key", sa.Text, nullable=False),
    sa.Column("slot", sa.Text, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("period", sa.Text, nullable=False, server_default=""),
    sa.Column("occurred_on", sa.Date, nullable=False),
    sa.Column("body", sa.Text, nullable=False, server_default=""),
    sa.Column("snapshot", JSONB(none_as_null=True)),
    sa.Column("origin", sa.Text, nullable=False, server_default="delivery"),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("psid <> '' AND source_key <> '' AND slot <> ''", name="ck_notebook_entries_identity"),
    sa.CheckConstraint("kind IN ('weekly','monthly','strength')", name="ck_notebook_entries_kind"),
    sa.CheckConstraint("origin IN ('delivery','recovered')", name="ck_notebook_entries_origin"),
    sa.UniqueConstraint("psid", "source_key", "slot", name="uq_notebook_entries_source"),
)
sa.Index("ix_notebook_entries_calendar", notebook_entries.c.psid, notebook_entries.c.occurred_on)

notebook_credentials = sa.Table(
    "notebook_credentials", metadata,
    sa.Column("token_hash", sa.Text, primary_key=True),
    sa.Column("psid", sa.Text, nullable=False),
    sa.Column("purpose", sa.Text, nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("revoked_at", sa.DateTime(timezone=True)),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="ck_notebook_credentials_hash"),
    sa.CheckConstraint("psid <> ''", name="ck_notebook_credentials_psid"),
    sa.CheckConstraint("purpose IN ('link','device')", name="ck_notebook_credentials_purpose"),
)

#: A plan written for a runner the instance does not follow (`redline.analysis.runner_plan`):
#: one invitation, reached by a link of which only the hash is kept, its last answers and
#: its page as written, the weeks gone kept as they were.
runner_plans = sa.Table(
    "runner_plans", metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("athlete_id", sa.Text, sa.ForeignKey("redline.athletes.id"), nullable=False),
    sa.Column("label", sa.Text, nullable=False),
    sa.Column("link_hash", sa.Text, nullable=False),
    sa.Column("answers", JSONB(none_as_null=True)),
    sa.Column("page", JSONB(none_as_null=True)),
    sa.Column("written_on", sa.Date),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=UTC_NOW),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
    sa.Column("revoked_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("link_hash ~ '^[0-9a-f]{64}$'", name="ck_runner_plans_link_hash"),
    sa.CheckConstraint("label <> ''", name="ck_runner_plans_label"),
    sa.CheckConstraint("(answers IS NULL) = (page IS NULL) AND (page IS NULL) = "
                       "(written_on IS NULL)", name="ck_runner_plans_written"),
    sa.UniqueConstraint("link_hash", name="uq_runner_plans_link_hash"),
    sa.UniqueConstraint("athlete_id", "label", name="uq_runner_plans_label"),
)
