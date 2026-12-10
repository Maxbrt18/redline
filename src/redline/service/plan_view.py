"""The Plan screen of the app, and the proposal it lets the athlete take.

The cycle in force is shown whole, week by week: what each week may reach, what each week
begun has run so far, and its key sessions, numbered as a session links to them, with
today's intensities rendered from the calibration in force (`redline.model.pacing`). The
week in progress and the two after it say whether their program is written; every week
says how sure it is. After it comes the horizon, to the goal's race: the cycles the planner
forecasts (`redline.analysis.plan_horizon`), or the proposal still open. In the first week
of a cycle opened in place of its forecast, the weeks that changed against it. A proposal
still open is shown whole too, against the cycle it would replace, with the options the
coach set aside.

A week to come whose program is not written opens on the engine's draft of the version
that holds it (`outlook`), whether in force, forecast or proposed.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from redline.analysis import cycle_report, ledger, taper, weekly_draft
from redline.model import iso_week, rulebook, session_types, transitions
from redline.model import notebook_views as views
from redline.model import race as race_model
from redline.model.cycles import CycleVersion
from redline.model.intensity import Rendered
from redline.model.pacing import Pacing
from redline.model.plan_generator import Key, Trame, Week
from redline.model.prescription import Effort
from redline.model.progression import Dose
from redline.model.vocabulary import CycleKind, KeyRole, PlanPhase, SessionStatus
from redline.model.weekly_plan import active

#: The weeks from the current one whose written program the screen points to.
DETAILED_WEEKS = 3
#: The least change of a week's volume that a cycle opened in place of its forecast shows.
VOLUME_STEP_KM = 0.5
#: What follows each kind of cycle.
NEXT = {CycleKind.PREPARATION: "recovery", CycleKind.GENERAL: "block",
        CycleKind.RECOVERY: "general", CycleKind.REBUILD: "general"}


def _slug(value: str) -> Any:
    """A vocabulary's member as the view's literal carries it."""
    return str(value)


def _int(value: float | None) -> int | None:
    return None if value is None else round(value)


def _key(key: Key, trame: Trame, pacing: Pacing) -> views.PlanKey:
    rendered = pacing.key(key, trame)
    pace = _band(rendered)
    rpe = ([rendered.rpe.low, rendered.rpe.high]
           if rendered is not None and rendered.rpe is not None else None)
    dose = key.dose
    return {"position": key.position, "workout": key.workout, "role": _slug(key.role),
            "reps": _int(dose.get("reps")) if dose else None,
            "rep_seconds": _int(dose.get("rep_seconds")) if dose else None,
            "recovery_seconds": _int(dose.get("recovery_seconds")) if dose else None,
            "pace_s": pace, "rpe": rpe,
            "transition": transitions.label(key.transition) if key.transition else None,
            "blocks": (None if key.blocks is None else
                       [_block(block, key.week, trame, pacing) for block in key.blocks])}


def _band(rendered: Rendered | None) -> list[float] | None:
    if rendered is None or rendered.pace_s is None:
        return None
    return [round(rendered.pace_s.low, 1), round(rendered.pace_s.high, 1)]


def _block(block: session_types.Block, week: str, trame: Trame,
           pacing: Pacing) -> views.PlanBlock:
    segments: list[views.PlanSegment] = []
    for segment in block.segments:
        recovery = segment.recovery
        segments.append({
            "domain": _slug(segment.domain), "seconds": segment.seconds,
            "metres": None if segment.metres is None else int(segment.metres),
            "pace_s": _band(pacing.segment(segment.domain, trame, week, segment.seconds)),
            "recovery": None if recovery is None else {
                "kind": _slug(recovery.kind), "seconds": recovery.seconds,
                "metres": recovery.metres,
                "pace_s": (_band(pacing.segment(recovery.domain, trame, week, recovery.seconds))
                           if recovery.domain is not None else None)}})
    return {"repeat": int(block.repeat), "segments": segments}


def _done_km(rows: list[ledger.Row], week: str) -> float:
    return round(ledger.week_volume([row for row in rows if row.week == week]).km_run, 1)


def _on_trame(planned: float, done: float, tolerance_pct: int) -> bool | None:
    if planned <= 0:
        return None
    return abs(done - planned) <= planned * tolerance_pct / 100


def _week(week: Week, trame: Trame, pacing: Pacing, current: str,
          written: Mapping[str, dict], rows: list[ledger.Row], certainty: str,
          race_km: float = 0.0) -> views.PlanWeek:
    """`race_km`: the race the week runs, which its trame volume leaves aside, as the taper
    does, and which the km it ran include. `written`: each written week's active revision,
    whose volume target and key sessions stand for the trame's once the week is written."""
    state = "done" if week.label < current else "current" if week.label == current else "upcoming"
    revision = written.get(week.label)
    target = revision.get("volume_target_km") if revision is not None else None
    volume = round((week.volume_km if target is None else target) + race_km, 1)
    sure = ("written" if week.label in written or state == "done" else "draft"
            if certainty == "draft" else certainty)
    done = None if state == "upcoming" else _done_km(rows, week.label)
    tolerance = rulebook.current().parameters.cycle_week_tolerance_pct
    return {"week": week.label, "monday": iso_week.monday(week.label).isoformat(),
            "phase": _slug(week.phase), "deload": week.deload,
            "volume_km": volume, "done_km": done,
            "on_trame": (_on_trame(volume, done, tolerance)
                         if state == "done" and done is not None else None),
            "long_run_km": week.long_run_km,
            "qualities": week.qualities,
            "segment_km": week.segment.km if week.segment is not None else None,
            "segment_domain": (_slug(week.segment.domain)
                               if week.segment is not None and week.segment.domain else None),
            "segment_rising": bool(week.segment and week.segment.rising),
            "segment_pace_s": (_band(pacing.render(week.segment.intensity, trame, week.label))
                               if week.segment is not None else None),
            "keys": [_key(_as_written(key, revision), trame, pacing) for key in trame.keys
                     if key.week == week.label],
            "state": _slug(state), "written": week.label in written,
            "certainty": _slug(sure)}


def _as_written(key: Key, revision: dict | None) -> Key:
    """The key session as the written program runs it: the blocks or the repetitions the
    progression kept for the week, which may stand a level below the trame's."""
    session = next((session for session in (revision or {}).get("sessions") or []
                    if session.get("key_position") == key.position
                    and session.get("status") != SessionStatus.CANCELLED), None)
    if session is None:
        return key
    if session.get("blocks"):
        return replace(key, blocks=session_types.blocks_of(session["blocks"]), dose=None)
    if session.get("reps") is not None and key.dose is not None:
        return replace(key, dose=Dose(tuple(
            (name, float(session[name]) if session.get(name) is not None else value)
            for name, value in key.dose.values)))
    return key


def key_place(trame: Trame, week: str, position: int) -> tuple[Key, PlanPhase, int, int] | None:
    """Key session `position` of `week`, its phase, and its rank and count among the key
    sessions of the same workout in that phase, in order; None when the trame has no such key."""
    key = next((k for k in trame.keys if k.week == week and k.position == position), None)
    held = trame.week(week)
    if key is None or held is None:
        return None
    phases = {item.label: item.phase for item in trame.weeks}
    same = [k for k in trame.keys
            if k.workout == key.workout and phases.get(k.week) == held.phase]
    same.sort(key=lambda k: (k.week, k.position))
    return key, held.phase, same.index(key) + 1, len(same)


class SessionKeys:
    """The key sessions planned sessions run, each read from the version that holds its week,
    with the calibration in force read once."""

    def __init__(self, ops: Any) -> None:
        self.ops = ops
        self._versions: dict[str, CycleVersion | None] = {}
        self._pacing: Pacing | None = None

    def of(self, session: Mapping[str, Any]) -> views.SessionKey | None:
        position = session.get("key_position")
        if position is None or self.ops is None:
            return None
        week = iso_week.of(dt.date.fromisoformat(session["date"]))
        if week not in self._versions:
            self._versions[week] = self.ops.cycle_for_week(week)
        version = self._versions[week]
        place = key_place(version.trame, week, int(position)) if version is not None else None
        if place is None:
            return None
        key, phase, rank, count = place
        assert version is not None, "a key session is placed in its version's trame"
        return {"key": _key(key, version.trame, self._paced()), "phase": _slug(phase),
                "rank": rank, "count": count}

    def effort(self, session: Mapping[str, Any]) -> Effort | None:
        """What renders the segments of a session's blocks at the paces of its week, as the
        Plan screen does; None for a week no version holds."""
        if self.ops is None or not session.get("blocks"):
            return None
        week = iso_week.of(dt.date.fromisoformat(session["date"]))
        if week not in self._versions:
            self._versions[week] = self.ops.cycle_for_week(week)
        version = self._versions[week]
        return None if version is None else cycle_report.effort_of(version.trame, week,
                                                                     self._paced())

    def _paced(self) -> Pacing:
        if self._pacing is None:
            goal = race_model.active_goal(self.ops)
            self._pacing = cycle_report.pacing(self.ops, goal.goal if goal is not None else None)
        return self._pacing


def _risks(trame: Trame) -> list[views.PlanRisk]:
    return [{"kind": _slug(risk.kind), "value": risk.value,
             "reference": risk.reference, "workout": risk.workout,
             "phase": str(risk.phase) if risk.phase is not None else None}
            for risk in trame.risks]


def _race(ops: Any, key: str | None) -> views.PlanRace | None:
    race = next((race for race in race_model.typed(ops) if race.key == key), None) if key else None
    return None if race is None else {"name": race.name, "date": race.on.isoformat()}


class _Reading:
    """What every week of the screen is read against, read once: the current week, the
    near weeks whose program is written, the calibration in force and the ledger."""

    def __init__(self, ops: Any, today: dt.date) -> None:
        self.current = iso_week.of(today)
        near = [iso_week.shift(self.current, offset) for offset in range(DETAILED_WEEKS)]
        plans = {label: ops.load_plan(label) for label in near}
        self.written: dict[str, dict] = {label: active(plan)
                                         for label, plan in plans.items() if plan is not None}
        goal = race_model.active_goal(ops)
        self.pacing = cycle_report.pacing(ops, goal.goal if goal is not None else None)
        self.rows = ledger.parse_ledger(ops)
        self.races = race_model.typed(ops)

    def weeks(self, version: CycleVersion, certainty: str,
              before: str | None = None) -> list[views.PlanWeek]:
        """The version's weeks, up to `before`: the first week of a version that replaces
        it."""
        written = self.written if certainty == "draft" else {}
        race = next((race for race in self.races if race.key == version.race_key
                     and race.state in taper.TAPERED), None) if version.race_key else None
        return [_week(week, version.trame, self.pacing, self.current, written, self.rows,
                      certainty,
                      race.run_km if race is not None and iso_week.of(race.on) == week.label
                      else 0.0)
                for week in version.trame.weeks if before is None or week.label < before]


def _weeks(ops: Any, version: CycleVersion, today: dt.date,
           certainty: str = "draft") -> list[views.PlanWeek]:
    return _Reading(ops, today).weeks(version, certainty)


def _cycle(ops: Any, version: CycleVersion, reading: _Reading,
           certainty: str, before: str | None = None) -> views.PlanCycle:
    return {"kind": _slug(version.kind),
            "level": _slug(version.level) if version.level else None,
            "version": version.version, "candidate": version.trame.candidate,
            "race": _race(ops, version.race_key), "weeks": reading.weeks(version, certainty, before),
            "risks": _risks(version.trame), "next": _slug(NEXT[version.kind])}


def _keys(trame: Trame, week: str) -> list[tuple]:
    """What makes a week's key sessions what they are, to compare two trames."""
    return [(key.workout, key.role, key.session_type, key.level, key.size,
             key.dose.values if key.dose else None, key.blocks)
            for key in trame.keys if key.week == week]


def changes(ops: Any, version: CycleVersion, reading: _Reading) -> list[views.PlanWeekChange]:
    """The weeks of the cycle in force that changed against the forecast it opened in place
    of, from the current week on, while its first week runs; none otherwise."""
    if version.forecast_id is None or version.trame.weeks[0].label != reading.current:
        return []
    forecast = ops.cycle_version(version.forecast_id)
    if forecast is None:
        return []
    found: list[views.PlanWeekChange] = []
    for week in version.trame.weeks:
        before = forecast.trame.week(week.label)
        if before is None:
            continue
        moved = abs(before.volume_km - week.volume_km) >= VOLUME_STEP_KM
        rekeyed = _keys(forecast.trame, week.label) != _keys(version.trame, week.label)
        if moved or rekeyed:
            found.append({"week": week.label,
                          "monday": iso_week.monday(week.label).isoformat(),
                          "volume_km_before": before.volume_km, "volume_km": week.volume_km,
                          "keys_before": [_key(key, forecast.trame, reading.pacing)
                                          for key in forecast.keys_of(week.label)],
                          "keys_changed": rekeyed})
    return found


def _goal(ops: Any, today: dt.date) -> views.PlanRace | None:
    goal = race_model.active_goal(ops)
    if goal is None or goal.on < today:
        return None
    return {"name": goal.name, "date": goal.on.isoformat()}


def view(ops: Any, today: dt.date, now: dt.datetime) -> views.PlanView:
    """The Plan screen: the cycle that holds the current week, the horizon after it, and
    the proposal still open. A version taken that starts later, a preparation taken ahead
    of its window, opens the horizon in place of the forecasts, and the cycle in force
    stops on its first week."""
    reading = _Reading(ops, today)
    latest = ops.active_cycle()
    version = ops.cycle_for_week(reading.current) or latest
    later = (latest if latest is not None and version is not None and latest.id != version.id
             and latest.trame.weeks and latest.trame.weeks[0].label > reading.current
             else None)
    proposal = ops.open_cycle_proposal(now)
    horizon: list[views.PlanCycle] = []
    if proposal is not None:
        horizon = [_cycle(ops, proposal, reading, "proposed")]
    elif later is not None:
        horizon = [_cycle(ops, later, reading, "draft")]
    elif version is not None:
        horizon = [_cycle(ops, forecast, reading, "forecast") for forecast in ops.forecasts()]
    return {"current_week": reading.current,
            "cycle": (_cycle(ops, version, reading, "draft",
                             later.trame.weeks[0].label if later is not None else None)
                      if version is not None else None),
            "proposal": proposal_summary(ops, today, now), "goal": _goal(ops, today),
            "horizon": horizon,
            "changes": changes(ops, version, reading) if version is not None else []}


def _holding(ops: Any, week: str, now: dt.datetime) -> tuple[CycleVersion, str] | None:
    """The version that holds a week to come, and how sure it is: a version taken, else
    the proposal still open, else a forecast."""
    taken = ops.cycle_for_week(week)
    if taken is not None:
        return taken, "draft"
    proposal = ops.open_cycle_proposal(now)
    if proposal is not None and proposal.week(week) is not None:
        return proposal, "proposed"
    forecast = next((found for found in ops.forecasts() if found.week(week) is not None), None)
    return (forecast, "forecast") if forecast is not None else None


def outlook(ops: Any, week: str, today: dt.date,
            now: dt.datetime) -> tuple[views.WeekOutlook, dict] | None:
    """A week to come whose program is not written: what holds it, and the engine's draft
    of it, a whole revision; None when no version holds it or its draft cannot be framed."""
    held = _holding(ops, week, now)
    if held is None:
        return None
    version, certainty = held
    bound = version.week(week)
    frame = weekly_draft.frame(ops, week, today, version)
    if bound is None or frame is None:
        return None
    opens = (None if certainty == "draft"
             else iso_week.monday(version.trame.weeks[0].label).isoformat())
    return ({"certainty": _slug(certainty), "kind": _slug(version.kind),
             "level": _slug(version.level) if version.level else None,
             "phase": _slug(bound.phase), "deload": bound.deload, "opens_on": opens},
            weekly_draft.draft(frame, now.isoformat(timespec="seconds")))


def proposal_summary(ops: Any, today: dt.date, now: dt.datetime) -> views.PlanProposalSummary | None:
    """The proposal still open, in a line; None without one."""
    proposal = ops.open_cycle_proposal(now)
    if proposal is None:
        return None
    return {"id": str(proposal.id), "race": _race(ops, proposal.race_key),
            "weeks": len(proposal.trame.weeks),
            "starts_on": iso_week.monday(proposal.trame.weeks[0].label).isoformat(),
            "peak_km": max(week.volume_km for week in proposal.trame.weeks),
            "expires_on": (proposal.expires_on or today).isoformat()}


def proposal_view(ops: Any, today: dt.date, now: dt.datetime) -> views.CycleProposalView | None:
    """The proposal still open, whole, against the cycle in force; None without one."""
    proposal = ops.open_cycle_proposal(now)
    if proposal is None:
        return None
    active = ops.active_cycle()
    trame = proposal.trame
    decision = ops.cycle_decision(proposal.id) or {}
    return {
        "id": str(proposal.id), "candidate": trame.candidate,
        "race": _race(ops, proposal.race_key),
        "weeks": _weeks(ops, proposal, today, "proposed"),
        "peak_km": max(week.volume_km for week in trame.weeks),
        "long_run_km": max(week.long_run_km for week in trame.weeks),
        "flagships": sum(1 for key in trame.keys if key.role == KeyRole.FLAGSHIP),
        "risks": _risks(trame),
        "current": {
            "kind": _slug(active.kind) if active is not None else None,
            "volume_km": (max(week.volume_km for week in active.trame.weeks)
                          if active is not None else None),
            "qualities": (max(week.qualities for week in active.trame.weeks)
                          if active is not None else None)},
        "alternatives": [{"option": str(item.get("option") or ""),
                          "rejected_because": str(item.get("rejected_because") or "")}
                         for item in decision.get("alternatives") or []],
        "proposed_on": (proposal.created_on or today).isoformat(),
        "expires_on": (proposal.expires_on or today).isoformat(),
    }


def take(ops: Any, version_id: str, now: dt.datetime) -> bool:
    """The athlete takes the proposal from the app; False when it is no longer open."""
    with ops.database.transaction() as connection:
        return ops.take_cycle_in(connection, uuid.UUID(version_id), now,
                                 actor="athlete") is not None
