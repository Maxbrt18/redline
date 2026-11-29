"""Strava activities: captured, enriched and linked."""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from redline.model import ledger, session_cycle, session_kinds
from redline.model.activity import Activity
from redline.model.vocabulary import CycleState, EnrichmentState, IntakeStatus, MeasurementState

from ..database import StorageError
from ..schema import (
    coach_predictions,
    observation_metrics,
    observations,
    pain_readings,
    planned_sessions,
    session_cycles,
    session_exposures,
    session_followups,
    strava_activity_intakes,
    weekly_plans,
)
from ._common import _INTAKE_CORE, _audit, _jsonable, _plain, _request_projection, _uuid
from .session_cycles import SessionCycles


class StravaIntake(SessionCycles):
    def ingest_strava_activity(self, activity: Activity,
                               *, actor: str = "strava-ingestion") -> dict:
        """Capture the objective facts before any coaching reasoning.

        An activity becomes a typed observation when the plan offers a single candidate
        that day, or none: an unplanned session takes its sport's declared default kind
        (`session_kinds.unplanned_for_sport`). With several candidates the capture stays
        durable and the ambiguity is exposed; no sport taxonomy is inferred from a title.

        An observation already recorded under this activity (the coach's `ledger-add`, often
        before the webhook) receives the measures it left empty.
        """
        activity_id = int(activity.id or 0)
        if activity_id <= 0:
            raise StorageError("invalid Strava id")
        sport = activity.sport.strip()
        if not sport:
            raise StorageError("sport Strava absent")
        started_at = (session_cycle.local_wall_clock(activity.start_local)
                      if activity.start_local else None)
        with self.database.transaction() as connection:
            existing_observation = connection.execute(sa.select(observations).where(
                observations.c.athlete_id == self.athlete_id,
                observations.c.strava_activity_id == activity_id,
            ).with_for_update()).mappings().one_or_none()
            candidates: list[dict] = []
            if started_at is not None:
                workouts = self._compatible_workouts(sport)
                if workouts:
                    rows = connection.execute(sa.select(
                        session_cycles,
                        weekly_plans.c.iso_week, planned_sessions.c.workout,
                    ).join(weekly_plans,
                           weekly_plans.c.id == session_cycles.c.plan_id).join(
                        planned_sessions,
                        planned_sessions.c.id == session_cycles.c.source_session_id).where(
                        session_cycles.c.athlete_id == self.athlete_id,
                        session_cycles.c.observation_id.is_(None),
                        session_cycles.c.state.not_in((CycleState.CANCELLED, CycleState.CLOSED)),
                        planned_sessions.c.scheduled_on == started_at.date(),
                        planned_sessions.c.workout.in_(workouts),
                    ).order_by(session_cycles.c.logical_key).with_for_update(
                        of=session_cycles)).mappings().all()
                    candidates = [dict(row) for row in rows]
                    if existing_observation is not None:
                        stored_workout = self._workout_for_observation(
                            existing_observation["kind"])
                        candidates = [row for row in candidates
                                      if row["workout"] == stored_workout]
            candidate_keys = [f"{row['iso_week']}:{row['logical_key']}" for row in candidates]

            observation_id = (existing_observation["id"]
                              if existing_observation is not None else None)
            status = IntakeStatus.MATCHED if observation_id else (
                IntakeStatus.AMBIGUOUS if len(candidates) > 1 else IntakeStatus.UNMATCHED)
            if existing_observation is not None:
                self._fill_from_strava_in(connection, existing_observation["id"], activity,
                                          actor=actor)
            if existing_observation is not None and len(candidates) == 1:
                observation_for_link: Any = existing_observation
                if existing_observation["started_at"] is None and started_at is not None:
                    connection.execute(observations.update().where(
                        observations.c.id == existing_observation["id"]
                    ).values(started_at=started_at))
                    observation_for_link = {**existing_observation, "started_at": started_at}
                self._link_cycle_observation_in(
                    connection, candidates[0], observation_for_link, actor=actor)
            if observation_id is None and len(candidates) < 2 and started_at is not None:
                # One candidate types the observation; none means an unplanned session,
                # recorded as its sport's declared default so its feelings are asked.
                kind = (self._observation_kind_for_workout(candidates[0]["workout"])
                        if candidates else session_kinds.unplanned_for_sport(sport))
                if kind:
                    observation_id = self.add_observation_in(connection, {
                        "occurred_on": started_at.date(), "started_at": started_at,
                        "kind": kind, "idempotency_key": f"strava:{activity_id}",
                        "strava_activity_id": activity_id,
                        "gear_id": activity.gear_id,
                        "note": f"Strava : {(activity.name or sport).strip()}",
                        "source": actor,
                        "measurements": self._strava_measurements(activity),
                        "session_key": candidate_keys[0] if candidates else None,
                    }, actor=actor)
                    status = IntakeStatus.MATCHED

            core_values = {
                "activity_id": activity_id, "athlete_id": self.athlete_id,
                "started_at": started_at, "sport": sport, "distilled": activity.to_json(),
                "status": status, "candidate_session_keys": candidate_keys,
                "observation_id": observation_id, "error": "", "updated_at": sa.func.now(),
            }
            insert_values = {
                **core_values,
                "elevation_loss_state": (
                    EnrichmentState.PENDING if activity.elevation_gain_m is not None else EnrichmentState.UNAVAILABLE),
                "wbgt_state": EnrichmentState.PENDING if activity.weather_query else EnrichmentState.UNAVAILABLE,
            }
            connection.execute(pg_insert(strava_activity_intakes).values(
                **insert_values).on_conflict_do_update(
                    index_elements=[strava_activity_intakes.c.activity_id], set_=core_values))
            aggregate_id = uuid.uuid5(uuid.NAMESPACE_URL, f"strava:{activity_id}")
            _audit(connection, actor, "strava.captured", "strava_activity", aggregate_id,
                   {"status": status, "candidates": candidate_keys,
                    "observation_id": str(observation_id) if observation_id else None})
            return {"activity_id": activity_id, "status": status,
                    "candidate_session_keys": candidate_keys,
                    "observation_id": str(observation_id) if observation_id else None}

    def finish_strava_enrichment(self, activity_id: int, kind: str,
                                 *, value: float | None = None,
                                 unavailable: bool = False, error: str = "",
                                 actor: str = "strava-enrichment") -> str:
        """Persist an enrichment and project it onto the observation, if one exists.

        The intake keeps the result even while the match is still ambiguous, so a later
        match recovers the elevation loss and WBGT without calling the providers again.
        """
        definitions = {
            "elevation_loss": ("elevation_loss_m", int),
            "wbgt": ("wbgt_c", float),
        }
        if kind not in definitions:
            raise StorageError(f"unknown Strava enrichment: {kind}")
        metric, cast = definitions[kind]
        state = EnrichmentState.FAILED if error else EnrichmentState.UNAVAILABLE if unavailable else EnrichmentState.KNOWN
        clean_value = None if state != EnrichmentState.KNOWN else cast(value)
        with self.database.transaction() as connection:
            intake = connection.execute(sa.select(strava_activity_intakes).where(
                strava_activity_intakes.c.activity_id == int(activity_id),
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            ).with_for_update()).mappings().one_or_none()
            if intake is None:
                raise StorageError(f"Strava activity not captured: {activity_id}")
            current_state = intake[f"{kind}_state"]
            current_value = intake[f"{kind}_value"]
            if current_state == EnrichmentState.KNOWN:
                if clean_value is not None and float(current_value) == float(clean_value):
                    return EnrichmentState.KNOWN
                raise StorageError(f"{kind} enrichment already known with another value")
            connection.execute(strava_activity_intakes.update().where(
                strava_activity_intakes.c.activity_id == int(activity_id)).values({
                    f"{kind}_state": state,
                    f"{kind}_value": clean_value,
                    f"{kind}_attempts": intake[f"{kind}_attempts"] + 1,
                    f"{kind}_error": str(error)[:500],
                    "updated_at": sa.func.now(),
                }))
            observation_id = intake["observation_id"]
            payload: dict[str, Any] = {"state": state, "value": clean_value,
                                       "error": str(error)[:500]}
            if observation_id is not None and state in {EnrichmentState.KNOWN, EnrichmentState.UNAVAILABLE}:
                stored = connection.execute(sa.select(
                    observation_metrics.c[f"{metric}_state"],
                    observation_metrics.c[metric],
                ).where(observation_metrics.c.observation_id == observation_id)
                ).one()
                if stored[0] == MeasurementState.KNOWN:
                    # The coach may have recorded the session before the webhook: its
                    # measurement stays (a known measurement is immutable) and the
                    # discrepancy is only a trace. Raising here would roll back the
                    # whole capture.
                    if clean_value is None or float(stored[1]) != float(clean_value):
                        payload["observation_kept"] = float(stored[1])
                else:
                    self.complete_measurement_in(
                        connection, observation_id, metric, clean_value,
                        unavailable=state == EnrichmentState.UNAVAILABLE, actor=actor)
            aggregate_id = uuid.uuid5(
                uuid.NAMESPACE_URL, f"strava:{int(activity_id)}:{kind}")
            _audit(connection, actor, "strava.enriched", "strava_enrichment",
                   aggregate_id, payload)
            return state

    def record_strava_failure(self, activity_id: int, error: str,
                              *, actor: str = "strava-ingestion") -> None:
        safe_error = str(error)[:500]
        with self.database.transaction() as connection:
            values = {
                "activity_id": int(activity_id), "athlete_id": self.athlete_id,
                "sport": "unknown", "distilled": {}, "status": IntakeStatus.FAILED,
                "candidate_session_keys": [], "error": safe_error,
                "updated_at": sa.func.now(),
            }
            connection.execute(pg_insert(strava_activity_intakes).values(**values).on_conflict_do_update(
                index_elements=[strava_activity_intakes.c.activity_id], set_=values))
            aggregate_id = uuid.uuid5(uuid.NAMESPACE_URL, f"strava:{int(activity_id)}")
            _audit(connection, actor, "strava.capture_failed", "strava_activity",
                   aggregate_id, {"error": safe_error})

    def strava_intakes(self, *, unresolved_only: bool = False) -> list[dict]:
        query = sa.select(*_INTAKE_CORE).where(
            strava_activity_intakes.c.athlete_id == self.athlete_id)
        if unresolved_only:
            query = query.where(strava_activity_intakes.c.status.in_((
                IntakeStatus.AMBIGUOUS, IntakeStatus.UNMATCHED, IntakeStatus.FAILED)))
        with self.database.engine.connect() as connection:
            rows = connection.execute(query.order_by(
                strava_activity_intakes.c.started_at.desc().nullslast(),
                strava_activity_intakes.c.activity_id.desc()).limit(100)).mappings()
            return [{key: _plain(value) for key, value in dict(row).items()} for row in rows]

    def strava_intake(self, activity_id: int) -> dict:
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(*_INTAKE_CORE).where(
                strava_activity_intakes.c.activity_id == int(activity_id),
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            )).mappings().one_or_none()
        if row is None:
            raise StorageError(f"Strava activity not captured: {activity_id}")
        return {key: _plain(value) for key, value in dict(row).items()}

    def strava_activity_for_observation(self, observation_id: Any) -> int | None:
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(strava_activity_intakes.c.activity_id).where(
                strava_activity_intakes.c.observation_id == observation_id,
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            )).scalar_one_or_none()

    def strava_detail(self, observation_id: Any) -> dict | None:
        """The Strava capture of an observation, with its streams and weather if recorded."""
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(strava_activity_intakes).where(
                strava_activity_intakes.c.observation_id == observation_id,
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            )).mappings().one_or_none()
        return None if row is None else {key: _plain(value) for key, value in dict(row).items()}

    def strava_streams(self, activity_id: int) -> dict | None:
        """The lightened streams kept with a capture, `None` until they are fetched."""
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(strava_activity_intakes.c.streams).where(
                strava_activity_intakes.c.activity_id == int(activity_id),
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            )).scalar_one_or_none()

    def store_strava_detail(self, activity_id: int, *, streams: dict | None = None,
                            weather: dict | None = None,
                            actor: str = "notebook") -> None:
        """Keep the lightened streams and the weather recorded for the session detail."""
        values: dict[str, Any] = {}
        if streams is not None:
            values["streams"] = streams
        if weather is not None:
            values["weather"] = weather
        if not values:
            return
        with self.database.transaction() as connection:
            updated = connection.execute(sa.update(strava_activity_intakes).where(
                strava_activity_intakes.c.activity_id == int(activity_id),
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            ).values(**values, updated_at=sa.func.now()))
            if updated.rowcount != 1:
                raise StorageError(f"Strava activity not captured: {activity_id}")
            aggregate_id = uuid.uuid5(uuid.NAMESPACE_URL, f"strava:{int(activity_id)}")
            _audit(connection, actor, "strava.detail_kept", "strava_activity",
                   aggregate_id, {"kept": sorted(values)})

    def store_debrief_verdict(self, activity_id: int, verdict: str, findings: list[dict],
                              *, actor: str = "strava-ingestion") -> None:
        """Keep the service's verdict on a run's execution; a replay replaces it."""
        with self.database.transaction() as connection:
            updated = connection.execute(sa.update(strava_activity_intakes).where(
                strava_activity_intakes.c.activity_id == int(activity_id),
                strava_activity_intakes.c.athlete_id == self.athlete_id,
            ).values(debrief_verdict=verdict, debrief_findings=findings,
                     updated_at=sa.func.now()))
            if updated.rowcount != 1:
                raise StorageError(f"Strava activity not captured: {activity_id}")
            _audit(connection, actor, "strava.debrief_verdict", "strava_activity",
                   uuid.uuid5(uuid.NAMESPACE_URL, f"strava:{int(activity_id)}"),
                   {"verdict": verdict, "findings": [item["kind"] for item in findings]})

    def debrief_verdict(self, activity_id: int) -> dict | None:
        """The kept verdict of a run and its findings, or None before one is ruled."""
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(
                strava_activity_intakes.c.debrief_verdict,
                strava_activity_intakes.c.debrief_findings).where(
                strava_activity_intakes.c.activity_id == int(activity_id),
                strava_activity_intakes.c.athlete_id == self.athlete_id)).one_or_none()
        if row is None or row.debrief_verdict is None:
            return None
        return {"verdict": row.debrief_verdict, "findings": row.debrief_findings}

    def observation_feelings(self, observation_id: Any) -> dict:
        """Known RPE, enjoyment and per-zone pain of an observation, without the wait."""
        metrics = ("rpe", "enjoyment")
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(*(
                column for metric in metrics for column in (
                    observation_metrics.c[metric], observation_metrics.c[f"{metric}_state"]))
            ).where(observation_metrics.c.observation_id == observation_id)
            ).mappings().one_or_none()
            if row is None:
                return {}
            pains = {zone: float(reading["value"]) for zone, reading in
                     self._pains_of_in(connection, _uuid(observation_id)).items()
                     if reading["state"] == MeasurementState.KNOWN}
        feelings: dict[str, Any] = {metric: float(row[metric]) for metric in metrics
                                    if row[f"{metric}_state"] == MeasurementState.KNOWN}
        if pains:
            feelings["pains"] = pains
        return feelings

    def strava_enrichment_state(self, activity_id: int) -> dict:
        intake = self.strava_intake(activity_id)
        return {
            kind: {
                "state": intake[f"{kind}_state"],
                "value": intake[f"{kind}_value"],
                "attempts": intake[f"{kind}_attempts"],
                "error": intake[f"{kind}_error"],
            }
            for kind in ("elevation_loss", "wbgt")
        }
    def activity_recorded(self, strava_activity_id: int) -> bool:
        """Has this exact Strava identity landed in the ledger?

        The counterpart of `required_weeks`: a prescriptive turn must prove it revised
        the week, and a debrief must likewise prove it recorded the session it talked
        about.

        This check never proves the absence of the fact: a chat observation can exist
        without having been linked yet. It only proves that the debrief wrote or
        reconciled the Strava identity it received.
        """
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(sa.func.count()).select_from(observations).where(
                observations.c.athlete_id == self.athlete_id,
                observations.c.strava_activity_id == int(strava_activity_id),
            )).scalar_one() > 0

    def strava_observation(self, strava_activity_id: int) -> dict | None:
        """The observation recorded under a Strava activity, or None.

        `answers` names what only the athlete gave it: each known measurement of
        `ledger.ATHLETE_ANSWERS`, then each zone with a known pain (`pain:<zone>`).
        """
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(
                observations.c.id, observations.c.idempotency_key,
                observations.c.occurred_on, observations.c.kind,
                *(observation_metrics.c[f"{metric}_state"] for metric in ledger.ATHLETE_ANSWERS),
            ).outerjoin(observation_metrics,
                        observation_metrics.c.observation_id == observations.c.id).where(
                observations.c.athlete_id == self.athlete_id,
                observations.c.strava_activity_id == int(strava_activity_id),
            )).mappings().one_or_none()
            if row is None:
                return None
            zones = connection.execute(sa.select(pain_readings.c.zone).where(
                pain_readings.c.observation_id == row["id"],
                pain_readings.c.state == MeasurementState.KNOWN,
            ).order_by(pain_readings.c.zone)).scalars().all()
        answers = [metric for metric in ledger.ATHLETE_ANSWERS
                   if row[f"{metric}_state"] == MeasurementState.KNOWN]
        return {"idempotency_key": row["idempotency_key"], "occurred_on": row["occurred_on"],
                "kind": row["kind"],
                "answers": [*answers, *(ledger.pain_column(zone) for zone in zones)]}

    def remove_observation_in(self, connection: Connection, idempotency_key: str,
                              reason: str, *, actor: str) -> uuid.UUID:
        """Delete an observation that should not exist (a duplicate, a deleted activity).

        What the observation fulfilled goes back to waiting for it: its session cycle is
        no longer completed, its follow-up is pending again, and its Strava capture is
        dropped so that a later reconciliation captures the activity afresh if it still
        exists. The audit keeps the whole removed row, measures and pains included, since
        the database no longer holds them.

        Refused while another observation supersedes it, or once a prediction has been
        settled on its day and kind: removing it would leave that verdict without a cause.
        """
        if not reason.strip():
            raise StorageError("an observation is only removed with a reason")
        observation = connection.execute(sa.select(observations).where(
            observations.c.athlete_id == self.athlete_id,
            observations.c.idempotency_key == idempotency_key,
        ).with_for_update()).mappings().one_or_none()
        if observation is None:
            raise StorageError(f"unknown observation: {idempotency_key}")
        observation_id = observation["id"]
        superseding = connection.execute(sa.select(observations.c.idempotency_key).where(
            observations.c.supersedes_id == observation_id)).scalars().first()
        if superseding is not None:
            raise StorageError(
                f"observation {idempotency_key} is superseded by {superseding}: remove that "
                "one first")
        settled = connection.execute(sa.select(coach_predictions.c.prediction_key).where(
            coach_predictions.c.athlete_id == self.athlete_id,
            coach_predictions.c.status != "open",
            coach_predictions.c.resolves_kind == observation["kind"],
            coach_predictions.c.resolves_on == observation["occurred_on"],
        )).scalars().first()
        if settled is not None:
            raise StorageError(
                f"observation {idempotency_key} settled the prediction {settled}: it stays")

        metrics = connection.execute(sa.select(observation_metrics).where(
            observation_metrics.c.observation_id == observation_id)).mappings().one_or_none()
        pains = connection.execute(sa.select(
            pain_readings.c.zone, pain_readings.c.state, pain_readings.c.value,
        ).where(pain_readings.c.observation_id == observation_id)).mappings().all()
        exposures = connection.execute(sa.select(session_exposures).where(
            session_exposures.c.observation_id == observation_id)).mappings().all()

        cycles = connection.execute(sa.select(session_cycles).where(
            session_cycles.c.observation_id == observation_id
        ).with_for_update()).mappings().all()
        for cycle in cycles:
            declared = cycle["declared_started_at"]
            connection.execute(session_cycles.update().where(
                session_cycles.c.id == cycle["id"]).values(
                    observation_id=None, observed_started_at=None, completed_at=None,
                    started_at=declared,
                    state=CycleState.STARTED if declared else CycleState.PLANNED,
                    updated_at=sa.func.now()))
            _audit(connection, actor, "session.completion.withdrawn", "session_cycle",
                   cycle["id"], {"observation_id": str(observation_id), "reason": reason})
        connection.execute(session_followups.update().where(
            session_followups.c.observation_id == observation_id).values(
                observation_id=None, outcome="pending", resolved_at=None))
        intakes = connection.execute(strava_activity_intakes.delete().where(
            strava_activity_intakes.c.observation_id == observation_id,
        ).returning(strava_activity_intakes.c.activity_id)).scalars().all()
        connection.execute(observations.delete().where(observations.c.id == observation_id))

        _audit(connection, actor, "observation.removed", "observation", observation_id,
               _jsonable({
                   "reason": reason,
                   "observation": dict(observation),
                   "measurements": {key: value for key, value in dict(metrics or {}).items()
                                    if value is not None and key != "observation_id"},
                   "pains": [dict(row) for row in pains],
                   "exposures": [dict(row) for row in exposures],
                   "session_cycles": [str(cycle["id"]) for cycle in cycles],
                   "strava_intakes": list(intakes),
               }))
        _request_projection(connection)
        return observation_id
