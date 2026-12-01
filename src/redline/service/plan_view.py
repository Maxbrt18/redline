"""The Plan screen of the app, and the proposal it lets the athlete take.

The cycle in force is shown whole, week by week: what each week may reach, what each week
begun has run so far, and its key sessions, numbered as a session links to them, with
today's intensities rendered from the calibration in force (`redline.model.pacing`). The week in progress and the two after it say whether their program
is written, which the Week screen opens; beyond, the trame alone. A proposal still open is
shown whole too, against the cycle it would replace, with the options the coach set aside.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Mapping
from typing import Any

from redline.analysis import cycle_report, ledger
from redline.model import iso_week, rulebook, session_types, transitions
from redline.model import notebook_views as views
from redline.model import race as race_model
from redline.model.cycles import CycleVersion
from redline.model.intensity import Rendered
from redline.model.pacing import Pacing
from redline.model.plan_generator import Key, Trame, Week
from redline.model.vocabulary import CycleKind, KeyRole, PlanPhase

#: The weeks from the current one whose written program the screen points to.
DETAILED_WEEKS = 3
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


def _on_trame(planned: float, done: float, tolerance_pct: int | None) -> bool | None:
    if tolerance_pct is None or planned <= 0:
        return None
    return abs(done - planned) <= planned * tolerance_pct / 100


def _week(week: Week, trame: Trame, pacing: Pacing, current: str,
          written: set[str], rows: list[ledger.Row]) -> views.PlanWeek:
    state = "done" if week.label < current else "current" if week.label == current else "upcoming"
    done = None if state == "upcoming" else _done_km(rows, week.label)
    tolerance = rulebook.current().parameters.cycle_week_tolerance_pct
    return {"week": week.label, "monday": iso_week.monday(week.label).isoformat(),
            "phase": _slug(week.phase), "deload": week.deload,
            "volume_km": week.volume_km, "done_km": done,
            "on_trame": (_on_trame(week.volume_km, done, tolerance)
                         if state == "done" and done is not None else None),
            "long_run_km": week.long_run_km,
            "qualities": week.qualities,
            "segment_km": week.segment.km if week.segment is not None else None,
            "segment_domain": (_slug(week.segment.domain)
                               if week.segment is not None and week.segment.domain else None),
            "segment_rising": bool(week.segment and week.segment.rising),
            "segment_pace_s": (_band(pacing.render(week.segment.intensity, trame, week.label))
                               if week.segment is not None else None),
            "keys": [_key(key, trame, pacing) for key in trame.keys
                     if key.week == week.label],
            "state": _slug(state), "written": week.label in written}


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


def _weeks(ops: Any, version: CycleVersion, today: dt.date) -> list[views.PlanWeek]:
    current = iso_week.of(today)
    near = {iso_week.shift(current, offset) for offset in range(DETAILED_WEEKS)}
    written = {label for label in near if ops.load_plan(label) is not None}
    goal = race_model.active_goal(ops)
    pacing = cycle_report.pacing(ops, goal.goal if goal is not None else None)
    rows = ledger.parse_ledger(ops)
    return [_week(week, version.trame, pacing, current, written, rows)
            for week in version.trame.weeks]


def view(ops: Any, today: dt.date, now: dt.datetime) -> views.PlanView:
    """The Plan screen: the cycle in force and the proposal still open."""
    version = ops.active_cycle()
    cycle: views.PlanCycle | None = None
    if version is not None:
        cycle = {"kind": _slug(version.kind),
                 "level": _slug(version.level) if version.level else None,
                 "version": version.version, "candidate": version.trame.candidate,
                 "race": _race(ops, version.race_key), "weeks": _weeks(ops, version, today),
                 "risks": _risks(version.trame), "next": _slug(NEXT[version.kind])}
    return {"current_week": iso_week.of(today), "cycle": cycle,
            "proposal": proposal_summary(ops, today, now)}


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
        "race": _race(ops, proposal.race_key), "weeks": _weeks(ops, proposal, today),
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
