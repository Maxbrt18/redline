"""Deterministic pipeline for a Strava activity, ahead of any coaching judgement."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from redline.analysis import descent
from redline.integrations import strava
from redline.model import activity as activity_model
from redline.model.activity import Activity, Lap
from redline.model.vocabulary import HrDoubt
from redline.storage import StorageError
from redline.storage.repository import OperationalStore

from . import session_detail
from .session_detail import weather_at

if TYPE_CHECKING:
    from redline.analysis.execution import Cost

ActivityFetch = Callable[[int], dict]
StreamFetch = Callable[[int], list]
DetailFetch = Callable[[int], dict]
WeatherFetch = Callable[[dict], float | None]
GearFetch = Callable[[str], dict]

log = logging.getLogger("redline")


def _activity(activity_id: int) -> dict:
    return strava.call(f"/activities/{activity_id}")


def _altitude(activity_id: int) -> list:
    raw = strava.call(
        f"/activities/{activity_id}/streams",
        {"keys": "altitude", "key_by_type": "true"})
    stream = raw.get("altitude") or {}
    values = stream.get("data") if isinstance(stream, dict) else None
    if not isinstance(values, list):
        raise ValueError("no altitude stream")
    return values


def _detail(activity_id: int) -> dict:
    return session_detail.fetch_streams(activity_id)


def _wbgt(query: dict) -> float | None:
    return weather_at(query).get("wbgt")


def _gear(gear_id: str) -> dict:
    return strava.distill_gear(strava.call(f"/gear/{gear_id}"))


@dataclass
class ActivityPipeline:
    """Capture, enrich and render the state ready for the debrief.

    External calls stay outside any transaction. Each result is then written
    idempotently with its state, so a weather outage never cancels the activity.
    """

    store: OperationalStore
    activity_fetch: ActivityFetch = _activity
    stream_fetch: StreamFetch = _altitude
    detail_fetch: DetailFetch = _detail
    weather_fetch: WeatherFetch = _wbgt
    gear_fetch: GearFetch = _gear

    def run(self, activity_id: int, *, fresh_words: bool = False) -> dict[str, Any]:
        """`fresh_words` re-reads title and description for the debrief going out.

        Capture happens as soon as the run arrives, often before the athlete renames it:
        without a re-read the debrief would read the default title. A failed re-read
        keeps the captured words and never blocks the debrief.
        """
        activity_id = int(activity_id)
        intake = self._captured_intake(activity_id)
        replayed = intake is not None
        if intake is not None:
            activity = Activity.from_json(intake["distilled"])
            if fresh_words:
                activity = self._reread_words(activity)
            captured = {
                "activity_id": activity_id,
                "status": intake["status"],
                "candidate_session_keys": intake.get("candidate_session_keys") or [],
                "observation_id": intake.get("observation_id"),
            }
        else:
            activity = strava.parse_activity(self.activity_fetch(activity_id))
            captured = self.store.ingest_strava_activity(activity)
        gear_state = "not_applicable"
        gear_id = (activity.gear_id or "").strip()
        if gear_id and not replayed:
            try:
                self.store.sync_strava_gear(self.gear_fetch(gear_id))
                gear_state = "known"
            except Exception as exc:
                # The run's debrief stays the priority. The next webhook or
                # gear-sync replays this idempotent refresh.
                gear_state = "failed"
                log.warning("Strava gear %s sync failed: %s",
                            gear_id, exc)
        intake = self.store.strava_intake(activity_id)
        streams = self._streams(activity_id)

        if intake["elevation_loss_state"] in {"pending", "failed"}:
            self._elevation_loss(activity, streams)
        if intake["wbgt_state"] in {"pending", "failed"}:
            self._weather(activity)

        enrichments = self.store.strava_enrichment_state(activity_id)
        snapshot = self._snapshot(activity, captured, enrichments)
        splits = self._reading(snapshot, streams)
        feelings = self._feelings(captured.get("observation_id"))
        if feelings:
            snapshot["feelings"] = feelings
        gaps, session, day = self._gaps(activity_id, captured.get("observation_id"), splits)
        if gaps:
            snapshot["gaps"] = gaps
        cost = self._cost(activity_id, session)
        if cost is not None and cost.run is not None:
            snapshot["expected_rpe"] = {
                "run": cost.run.as_json(),
                **({} if cost.prescribed is None else {"prescribed": cost.prescribed.as_json()})}
        verdict = self._verdict(activity_id, session, splits, streams, cost, activity.laps)
        if verdict:
            snapshot["verdict"] = verdict
        from redline.model import debrief

        if debrief.is_quality(session):
            # Read by the service: a quality debrief calls for a judgement.
            snapshot["quality"] = True
            card = self._quality_card(activity_id, activity.laps, session, day)
            if card:
                snapshot["quality_card"] = card
        return {
            **captured,
            "enrichments": enrichments,
            "gear_sync": gear_state,
            "snapshot": snapshot,
        }

    def _streams(self, activity_id: int) -> dict | None:
        """The run's streams, fetched once at capture and kept for the notebook too.

        The debrief and the notebook detail read the same kept streams. A provider or
        storage failure leaves the debrief without its kilometres, never without its
        departure; the notebook retries on display (`session_detail.ensure`).
        """
        try:
            kept = self.store.strava_streams(activity_id)
        except Exception as exc:
            log.warning("Kept streams of %s unreadable: %s", activity_id, exc)
            kept = None
        if session_detail.is_current(kept):
            return kept
        try:
            streams = self.detail_fetch(activity_id)
        except Exception as exc:
            log.warning("Strava streams of %s not fetched: %s", activity_id, exc)
            return None
        try:
            self.store.store_strava_detail(activity_id, streams=streams,
                                           actor="strava-ingestion")
        except Exception as exc:
            log.warning("Strava streams of %s not kept: %s", activity_id, exc)
        return streams

    @staticmethod
    def _reading(snapshot: dict, streams: dict | None) -> list:
        """Kilometres, HR halves and stops into the snapshot; returns the kilometres."""
        if not streams:
            return []
        try:
            splits = session_detail.km_splits(streams) or []
            if splits:
                snapshot["km_splits"] = session_detail.km_table(splits)
            drift = session_detail.drift(streams)
            if drift:
                snapshot["drift"] = drift
            stops = session_detail.stop_summary(streams)
            if stops:
                snapshot["stops"] = stops
            return splits
        except Exception as exc:
            log.warning("Kilometres of the streams not read: %s", exc)
            return []

    def _reread_words(self, activity: Activity) -> Activity:
        try:
            fresh = strava.parse_activity(self.activity_fetch(activity.id))
        except Exception as exc:
            log.warning("Strava title of %s not reread, captured words kept: %s",
                        activity.id, exc)
            return activity
        return replace(activity, name=fresh.name, description=fresh.description)

    def _feelings(self, observation_id: Any) -> dict:
        """RPE, pain and enjoyment already given (notebook): the debrief often goes out later."""
        if not observation_id:
            return {}
        try:
            return self.store.observation_feelings(observation_id)
        except Exception as exc:
            log.warning("Feelings of observation %s unreadable: %s", observation_id, exc)
            return {}

    def _gaps(self, activity_id: int, observation_id: Any,
              splits: list) -> tuple[list[str], dict | None, Any]:
        """Planned vs done, HR at comparable pace and kilometres, computed before the turn.

        Also returns the planned session and the run date, which the repetitions card
        reuses. A failed read deprives the debrief of its gaps, never of its departure.
        """
        if not observation_id:
            return [], None, None
        try:
            from redline.analysis import ledger, signals
            from redline.model import debrief

            rows = ledger.parse_ledger(self.store)
            row = next((row for row in rows
                        if row.idempotency_key == f"strava:{activity_id}"), None)
            if row is None:
                return [], None, None
            session = self.linked_session(row.week, observation_id)
            drift = next((item for item in signals.hr_at_pace(rows)
                          if item.date == row.date and item.hr == row.hr_avg), None)
            return debrief.gaps(row, session, drift, splits), session, row.date
        except Exception as exc:
            log.warning("Gaps of activity %s not computed: %s", activity_id, exc)
            return [], None, None

    def linked_session(self, week: str, observation_id: Any) -> dict | None:
        """The planned session an observation fulfilled, in the revision in force."""
        from redline.model import weekly_plan

        session_id = next((key for key, link in self.store.week_session_links(week).items()
                           if str(link.get("observation_id")) == str(observation_id)), None)
        plan = self.store.load_plan(week) if session_id else None
        if not plan:
            return None
        return next((item for item in weekly_plan.active(plan)["sessions"]
                     if item["id"] == session_id), None)

    def rejudge_rpe(self, activity_id: int, observation_id: Any) -> bool:
        """Rule again the RPE of a run whose debrief verdict is already kept, once the RPE
        is declared after it; the other findings stay. False when no verdict is kept yet:
        the debrief to come rules it."""
        from redline.analysis import execution, ledger

        kept = self.store.debrief_verdict(activity_id)
        if not kept:
            return False
        row = next((row for row in ledger.parse_ledger(self.store)
                    if row.idempotency_key == f"strava:{activity_id}"), None)
        session = self.linked_session(row.week, observation_id) if row else None
        cost = self._cost(activity_id, session)
        self.store.store_debrief_verdict(activity_id, kept["verdict"],
                                         execution.rejudged(kept["findings"] or [], cost),
                                         actor="rpe-rejudge")
        return True

    def _verdict(self, activity_id: int, session: dict | None, splits: list,
                 streams: dict | None, cost: Cost | None = None,
                 laps: tuple[Lap, ...] = ()) -> list[str]:
        """The service's verdict on the run's execution against its prescription, kept,
        then rendered for the coach, who writes it and does not decide it. A failed
        reading costs the debrief its verdict, never its departure."""
        if session is None:
            return []
        try:
            from redline.analysis import easy_load, execution, grade_hr, ledger
            from redline.model import debrief

            rows = ledger.parse_ledger(self.store)
            row = next((row for row in rows
                        if row.idempotency_key == f"strava:{activity_id}"), None)
            if row is None:
                return []
            ruled = execution.judge(
                session, splits, streams, dplus=row.dplus, dminus=row.dminus,
                reference_pace_s=easy_load.reference_pace_s(self.store, rows, row.date),
                hr_trusted=row.hr_doubt != HrDoubt.NO_SENSOR, cost=cost,
                reps=(debrief.session_reps(laps, session) or [])
                if debrief.is_quality(session) else [],
                curve=grade_hr.curve_on(self.store, rows, row.date),
                band_of=self._band_of(row.week), portion_band=self._portion_band(row.week))
            self.store.store_debrief_verdict(activity_id, str(ruled.verdict),
                                             [finding.as_json() for finding in ruled.findings])
            return execution.render(ruled, cost)
        except Exception as exc:
            log.warning("Verdict of activity %s not ruled: %s", activity_id, exc)
            return []

    def _band_of(self, week: str) -> Any:
        """The pace band of a segment's domain in `week`, rendered from the calibration in
        force against the cycle version that holds the week; None without one. A failed
        read costs the verdict its segments' bands, never the verdict."""
        from redline.analysis import cycle_report
        from redline.model import race as race_model

        try:
            version = self.store.cycle_for_week(week)
            goal = race_model.active_goal(self.store) if version is not None else None
            pacing = cycle_report.pacing(self.store, goal.goal if goal is not None else None)
        except Exception as exc:
            log.warning("Pace bands of %s not rendered: %s", week, exc)
            return None
        if version is None:
            return None

        def band(domain: Any, seconds: int | None) -> Any:
            rendered = pacing.segment(domain, version.trame, week, seconds)
            return None if rendered is None else rendered.pace_s
        return band

    def _portion_band(self, week: str) -> Any:
        """The pace band of the portion `week` ends its long run on, rendered from the
        calibration in force; None without one. A failed read costs the verdict the band,
        never the verdict."""
        from redline.analysis import cycle_report
        from redline.model import race as race_model

        try:
            version = self.store.cycle_for_week(week)
            bound = version.week(week) if version is not None else None
            if version is None or bound is None or bound.segment is None:
                return None
            goal = race_model.active_goal(self.store)
            pacing = cycle_report.pacing(self.store, goal.goal if goal is not None else None)
            return pacing.render(bound.segment.intensity, version.trame, week).pace_s
        except Exception as exc:
            log.warning("Portion band of %s not rendered: %s", week, exc)
            return None

    def _cost(self, activity_id: int, session: dict | None) -> Cost | None:
        """What the run should have cost, as run and as prescribed, from the athlete's
        history (`redline.analysis.expected_rpe`), with the signs read off the run. None
        when the rulebook declares no method; a failed read costs the debrief its range,
        never its departure."""
        try:
            from redline.analysis import execution, expected_rpe, ledger, signals
            from redline.model.vocabulary import RpeSide, RpeSign, Sleep

            config = expected_rpe.settings()
            if config is None:
                return None
            rows = ledger.parse_ledger(self.store)
            row = next((row for row in rows
                        if row.idempotency_key == f"strava:{activity_id}"), None)
            if row is None:
                return None
            history = expected_rpe.history(self.store, rows, config)
            previous = history.previous(row)
            before = history.expectation(previous) if previous is not None else None
            signs = []
            if any(drift.date == row.date and drift.hr == row.hr_avg
                   and drift.delta >= signals.HR_DRIFT_BPM for drift in signals.hr_at_pace(rows)):
                signs.append(RpeSign.HR_AT_PACE)
            if any(day.get("checked_on") == row.date and day.get("sleep") == Sleep.POOR
                   for day in self.store.daily_rows()):
                signs.append(RpeSign.POOR_NIGHT)
            return execution.Cost(
                declared=row.rpe, run=history.expectation(row),
                prescribed=history.prescribed(session, row.date) if session else None,
                previous=before.side(previous.rpe) if before and previous else
                RpeSide.UNKNOWN,
                signs=tuple(signs))
        except Exception as exc:
            log.warning("Expected RPE of activity %s not computed: %s", activity_id, exc)
            return None

    @staticmethod
    def _quality_card(activity_id: int, laps: tuple[Lap, ...], session: dict | None,
                      day: Any) -> dict | None:
        """The repetitions of a quality session, ready for the card.

        Left to the model's choice, a short debrief could skip the card, so the service
        builds it itself from the Strava laps, like the strength card.
        """
        from redline.model import debrief

        date = f"{day:%d/%m}" if hasattr(day, "strftime") else ""
        card = debrief.quality_card(laps, session, date)
        if card is None:
            # A quality session with no readable laps (no lap, continuous pace) has no
            # card: this shows in the log rather than as a silence.
            log.warning("Quality session %s has no readable repetitions in its laps: "
                        "no card", activity_id)
        return card

    def _captured_intake(self, activity_id: int) -> dict | None:
        """Re-read the durable fact before any new Strava call.

        A restart between capture and the agent turn must never turn an already
        acquired activity into a new network dependency. Failed enrichments stay
        replayable separately; the core of the debrief is acquired.
        """
        try:
            intake = self.store.strava_intake(activity_id)
        except StorageError:
            return None
        distilled = intake.get("distilled") if isinstance(intake, dict) else None
        if (not isinstance(distilled, dict) or not distilled
                or intake.get("status") == "failed"):
            return None
        return intake

    @staticmethod
    def _snapshot(activity: Activity, captured: dict, enrichments: dict) -> dict:
        """Bounded packet given to the coach, with no polyline nor second provider call."""
        return {
            "source": "strava_capture",
            "activity": activity_model.summary(activity),
            "laps": activity_model.lap_summaries(activity),
            "matching": {
                "status": captured.get("status"),
                "candidate_session_keys": captured.get("candidate_session_keys") or [],
                "observation_id": captured.get("observation_id"),
            },
            "enrichments": enrichments,
        }

    def _elevation_loss(self, activity: Activity, streams: dict | None) -> None:
        """D- from the kept altitude when it has both ends, else from its own call."""
        activity_id, gain = activity.id, activity.elevation_gain_m
        if gain is None:
            self.store.finish_strava_enrichment(
                activity_id, "elevation_loss", unavailable=True)
            return
        altitude = (streams or {}).get("alt") or []
        try:
            if len(altitude) < 2 or altitude[0] is None or altitude[-1] is None:
                altitude = self.stream_fetch(activity_id)
            value = descent.descent(float(gain), altitude)
        except Exception as exc:
            self.store.finish_strava_enrichment(
                activity_id, "elevation_loss", error=str(exc))
            return
        self.store.finish_strava_enrichment(
            activity_id, "elevation_loss", value=value)

    def _weather(self, activity: Activity) -> None:
        activity_id, query = activity.id, activity.weather_query
        if query is None:
            self.store.finish_strava_enrichment(activity_id, "wbgt", unavailable=True)
            return
        try:
            value = self.weather_fetch(query)
        except Exception as exc:
            self.store.finish_strava_enrichment(
                activity_id, "wbgt", error=str(exc))
            return
        self.store.finish_strava_enrichment(
            activity_id, "wbgt", value=value, unavailable=value is None)


def rejudge_declared_rpe(store: Any, observation_id: Any) -> bool:
    """An RPE just declared on an observation, ruled on its run's kept verdict. A failure
    is logged: the answer is already recorded, its reading waits for the next one."""
    try:
        activity = store.strava_activity_for_observation(observation_id)
        return activity is not None and ActivityPipeline(store).rejudge_rpe(
            int(activity), observation_id)
    except Exception as exc:
        log.warning("RPE of observation %s not ruled again: %s", observation_id, exc)
        return False
