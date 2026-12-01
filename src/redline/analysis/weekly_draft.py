"""The draft of a week: the revision the engine writes from the cycle version's week,
before the coach amends it.

`draft` writes it from a `Frame`, arguments only; `frame` reads the frame from the store.
The draft is a whole revision (`weekly_plan.REVISION_SCHEMA`), from arguments only:
- each key session of the week, linked by its position, its session type served at the
  trame's level, or at the lineage's when the lineage stands lower (a veto, a step back),
  never above, its dose the type's size at that level; a key session of a version
  generated from doses keeps its dose;
- the long run at the week's long run; the race itself in the race's week; the first
  times the week carries (`cycles.firsts_due`) on its long run, then on its easy runs;
- easy runs that bring the week to its volume: as many as the runs a week the version was
  shaped on leave beside its key sessions and its long run (as many as the week before had
  for a version that does not say them), one of them the short jog its runs ask for; the
  week's reminder rides on one of them;
- the strength sessions of the week before, on the same weekdays;
- every session placed on the athlete's days by the reorganisation's search
  (`redline.analysis.reorganize`): the same filters, the same ranking, the shape of the
  week read from each key session's role. A session the days cannot hold is left out, an
  easy run first.

A key session's distance is estimated: its work at the middle of its rendered pace band
(`redline.model.pacing`), at the easy pace without one, its recoveries at the easy pace,
plus a warm-up and a cool-down. The draft carries no decision: the coach's revision says what
settled it. With one, the draft always passes the gate: that is a tested invariant.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from redline.coach.fr import plan as text
from redline.coach.fr import session_labels
from redline.model import (
    cycle_templates,
    iso_week,
    paths,
    rulebook,
    session_kinds,
    session_types,
    week_days,
    week_settings,
)
from redline.model import cycles as cycle_model
from redline.model import program as strength_program
from redline.model import race as race_model
from redline.model.notes import NoteError
from redline.model.pacing import Pacing
from redline.model.plan_generator import Key, Trame, Week
from redline.model.program import Program
from redline.model.progression import Dose
from redline.model.session_types import SessionTypes
from redline.model.vocabulary import KeyRole, SessionPriority, SessionStatus, SlotRole
from redline.model.week_days import Request
from redline.model.weekly_plan import active

from . import cycle_inputs, cycle_report, reorganize

#: A key session's warm-up and cool-down, in km.
AROUND_KEY_KM = 4.0
#: The pace a key session's distance is estimated at without an easy pace, in s/km.
DEFAULT_PACE_S = 360.0
#: The shortest easy run the draft writes, in km.
EASY_MIN_KM = 4.0
#: The weekdays sessions start on before the search places them (0 = Monday).
KEY_DAYS = (1, 3, 5)
EASY_DAYS = (0, 2, 4, 5, 1, 3)
LONG_DAY = 6
#: What a drafted run comes from: the cycle version, which `current-plan.md` projects.
SOURCES = ("[[current-plan]]",)


@dataclass(frozen=True)
class Frame:
    """Everything a week's draft is written from."""

    week: str
    bound: Week
    keys: tuple[Key, ...]
    #: The level each run lineage allows next, by intent.
    lineages: Mapping[str, int]
    catalogue: SessionTypes
    easy_pace_s: float | None
    #: The easy runs the week before had: the draft writes as many when the version
    #: does not say the runs a week.
    easy_runs: int
    #: The strength sessions of the week before, as written.
    strength: tuple[dict, ...]
    request: Request
    rules: reorganize.Rules
    program: Program | None
    #: The race of the week: its day, its distance, its name.
    race: tuple[dt.date, float, str] | None = None
    #: The transition kinds of the first times the week carries.
    firsts: tuple[str, ...] = ()
    #: The runs a week the version was shaped on; None: the week before's easy runs.
    runs: int | None = None
    #: The short easy run a week of that many runs adds, in km; None: none.
    short_jog_km: float | None = None
    #: The pace each key session's work is run at, in s/km, by position: the middle of
    #: its rendered band; a key session without one is estimated at the easy pace.
    work_paces: Mapping[int, float] = field(default_factory=dict)


def _served(key: Key, frame: Frame) -> tuple[Dose | None, int | None]:
    """The dose and level a key session is served at: the trame's, or the lineage's level
    when it stands lower, the type's size rendered at it."""
    kind = frame.catalogue.named(key.session_type or "")
    lineage = frame.lineages.get(str(key.intent))
    if kind is None or key.level is None or lineage is None or lineage >= key.level:
        return key.dose, key.level
    size = session_types.size_at(kind, lineage, frame.catalogue.levels, frame.bound.volume_km)
    return (key.dose if size is None else session_types.dose(kind, size)), lineage


def _key_km(dose: Dose | None, pace_s: float, work_pace_s: float) -> float:
    """A key session's distance: its work at `work_pace_s`, its recoveries at `pace_s`."""
    if dose is None:
        return AROUND_KEY_KM
    reps = dose.get("reps") or 1
    work = reps * (dose.get("rep_seconds") or 0)
    recovery = (reps - 1) * (dose.get("recovery_seconds") or 0)
    return round(AROUND_KEY_KM + work / work_pace_s + recovery / pace_s, 1)


def _int(value: float | None) -> int | None:
    return None if value is None else round(value)


def _day(week: str, weekday: int) -> str:
    return (iso_week.monday(week) + dt.timedelta(days=weekday)).isoformat()


def _run(identifier: str, title: str, workout: str, date: str, km: float, *,
         demanding: bool, priority: SessionPriority) -> dict:
    return {"id": identifier, "title": title, "date": date, "kind": session_kinds.family(workout),
            "workout": workout, "status": SessionStatus.PLANNED, "distance_target_km": km,
            "demanding": demanding, "priority": priority, "sources": list(SOURCES)}


def _typed(session: dict, key: Key, frame: Frame, pace: float,
           km: float | None = None) -> dict:
    """A run that serves a key session: its link, its dose and level, its distance, the
    key session's estimated unless the run it rides on has one."""
    dose, level = _served(key, frame)
    typed = {**session, "key_position": key.position,
             "distance_target_km": km if km is not None else _key_km(
                 dose, pace, frame.work_paces.get(key.position, pace))}
    if dose is not None:
        for name in ("reps", "rep_seconds", "recovery_seconds"):
            if dose.get(name) is not None:
                typed[name] = _int(dose.get(name))
    if key.session_type is not None and level is not None:
        typed["session_type"], typed["level"] = key.session_type, level
    return typed


def _sessions(frame: Frame) -> list[dict]:
    prefix = frame.week.lower()
    pace = frame.easy_pace_s or DEFAULT_PACE_S
    sessions: list[dict] = []
    keys = [key for key in frame.keys
            if key.role != KeyRole.FIRST and key.slot_role != SlotRole.REMINDER]
    reminder = next((key for key in frame.keys if key.slot_role == SlotRole.REMINDER), None)
    for index, key in enumerate(keys):
        day = _day(frame.week, KEY_DAYS[index % len(KEY_DAYS)])
        if key.role == KeyRole.TEST:
            sessions.append({**_run(f"{prefix}-test", text.DRAFT_TEST, "test", day, AROUND_KEY_KM,
                                    demanding=session_kinds.BY_SLUG["test"].demanding,
                                    priority=SessionPriority.KEY),
                             "key_position": key.position})
            continue
        session = _run(f"{prefix}-key-{key.position}", session_labels.name(key.workout),
                       key.workout, day, 0.0, demanding=True, priority=SessionPriority.KEY)
        sessions.append(_typed(session, key, frame, pace))
    if frame.race is not None:
        on, km, name = frame.race
        sessions.append(_run(f"{prefix}-race", name, session_kinds.RACE, on.isoformat(), km,
                             demanding=True, priority=SessionPriority.KEY))
    elif frame.bound.long_run_km > 0:
        sessions.append(_run(f"{prefix}-long", session_labels.name(session_kinds.LONG),
                             session_kinds.LONG, _day(frame.week, LONG_DAY),
                             frame.bound.long_run_km, demanding=True,
                             priority=SessionPriority.KEY))
    left = frame.bound.volume_km - sum(session["distance_target_km"] for session in sessions
                                       if session["date"] <= _day(frame.week, 6))
    if frame.runs is None:
        count = min(max(frame.easy_runs, 1), len(EASY_DAYS))
    else:
        count = min(max(frame.runs - len(sessions), 0), len(EASY_DAYS))
    short = frame.short_jog_km if count > 1 else None
    if short is not None:
        left -= short
        count -= 1
    while count > 1 and left / count < EASY_MIN_KM:
        count -= 1
    easy: list[dict] = []
    if count and left >= EASY_MIN_KM:
        each = round(left / count * 2) / 2
        easy = [_run(f"{prefix}-easy-{index + 1}", session_labels.name(session_kinds.EASY),
                     session_kinds.EASY, _day(frame.week, EASY_DAYS[index]), each,
                     demanding=False, priority=SessionPriority.SUPPORT)
                for index in range(count)]
        if short is not None:
            easy.append(_run(f"{prefix}-easy-{count + 1}", session_labels.name(session_kinds.EASY),
                             session_kinds.EASY, _day(frame.week, EASY_DAYS[count]), short,
                             demanding=False, priority=SessionPriority.SUPPORT))
    if reminder is not None and easy:
        carrier = easy[0]
        easy[0] = _typed({**carrier, "title": session_labels.name(session_kinds.STRIDES),
                          "workout": session_kinds.STRIDES}, reminder, frame, pace,
                         km=carrier["distance_target_km"])
    sessions += easy
    carriers = [session for workout in (session_kinds.LONG, session_kinds.EASY)
                for session in sessions if session["workout"] == workout]
    for session, transition in zip(carriers, frame.firsts, strict=False):
        session["transition"] = transition
    for session in frame.strength:
        moved = dt.date.fromisoformat(session["date"]) + dt.timedelta(days=7)
        sessions.append({key: value for key, value in session.items()
                         if key != "db_id"}
                        | {"id": f"{prefix}-{session['id'].split('-', 1)[-1]}",
                           "date": moved.isoformat(), "status": SessionStatus.PLANNED})
    return sessions


def _placed(frame: Frame, sessions: list[dict]) -> list[dict]:
    """The sessions on the athlete's days, as the reorganisation's best variant puts
    them; the ones it leaves out are dropped."""
    roles = {key.position: key.slot_role for key in frame.keys if key.slot_role is not None}
    found = reorganize.reorganise(reorganize.items(
        sessions, [], frame.program,
        roles={session["id"]: roles[session["key_position"]] for session in sessions
               if session.get("key_position") in roles}),
                                  iso_week.dates(frame.week), iso_week.monday(frame.week),
                                  frame.request, frame.rules)
    if not found.variants:
        return sessions
    best = found.variants[0]
    placement, dropped = dict(best.placement), set(best.dropped)
    return [{**session, "date": placement[session["id"]].isoformat()}
            if session["id"] in placement else session
            for session in sessions if session["id"] not in dropped]


def draft(frame: Frame, stamp: str) -> dict:
    """The week's draft, as a first revision written at `stamp`."""
    sessions = sorted(_placed(frame, _sessions(frame)), key=lambda session: (session["date"],
                                                                              session["id"]))
    runs = [session for session in sessions if session["kind"] == "run"]
    volume = round(min(frame.bound.volume_km,
                       sum(session.get("distance_target_km") or 0 for session in runs)), 1)
    evidence = text.DRAFT_EVIDENCE.format(week=frame.week)
    revision: dict = {
        "revision": 1, "computed_at": stamp, "reason": text.DRAFT_REASON.format(week=frame.week),
        "evidence": [evidence], "constraints": [], "sessions": sessions,
    }
    if runs:
        revision["volume_target_km"] = max(volume, 1.0)
    return revision


#: The easy runs a week has when the week before says nothing.
EASY_RUNS = 2


def _previous(store: Any, week: str) -> list[dict]:
    """The live sessions of the week before's active revision."""
    plan = store.load_plan(iso_week.shift(week, -1))
    if plan is None:
        return []
    return [session for session in active(plan)["sessions"]
            if session.get("status") != SessionStatus.CANCELLED]


def _program() -> Program | None:
    try:
        return strength_program.load(paths.vault_root())
    except NoteError:
        return None


def _work_paces(keys: list[Key], trame: Trame, pacing: Pacing) -> dict[int, float]:
    """The middle of each key session's rendered pace band, by position."""
    paces = {}
    for key in keys:
        rendered = pacing.key(key, trame)
        if rendered is not None and rendered.pace_s is not None:
            paces[key.position] = (rendered.pace_s.low + rendered.pace_s.high) / 2
    return paces


def frame(store: Any, week: str, today: dt.date) -> Frame | None:
    """The frame of `week`'s draft, read from the store; None when no cycle version holds
    the week."""
    version = store.cycle_for_week(week)
    bound = version.week(week) if version is not None else None
    if version is None or bound is None:
        return None
    book = rulebook.current()
    parameters = book.parameters
    before = _previous(store, week)
    easy = [session for session in before if session.get("workout") == session_kinds.EASY]
    dates = iso_week.dates(week)
    request = week_days.effective(week, store.habits(dates[0], dates[-1]),
                                  store.stated_days(dates[0], dates[-1]),
                                  week_days.Request({}, {}))
    runs = version.trame.hypotheses.runs()
    rule = cycle_templates.load(paths.vault_root()).week
    goal = race_model.active_goal(store)
    race = None
    if goal is not None and iso_week.of(goal.on) == week:
        distance = goal.distance_km or (goal.goal.distance_km if goal.goal else 0.0)
        race = (goal.on, float(distance), goal.name or session_labels.name(session_kinds.RACE))
    return Frame(
        week, bound, tuple(version.keys_of(week)),
        dict(cycle_inputs.lineages(store, book, today)), session_types.load(paths.vault_root()),
        version.trame.hypotheses.easy_pace_s,
        len(easy) or EASY_RUNS,
        tuple(session for session in before if session.get("kind") == session_kinds.STRENGTH),
        request,
        reorganize.Rules(runs_per_day=parameters.runs_per_day,
                         sessions_per_day=parameters.sessions_per_day,
                         load_margin_pct=parameters.reorganize_load_margin_pct,
                         long_run_weekdays=week_settings.long_run_weekdays(
                             week_settings.in_force(store.week_settings(), dates[0]),
                             parameters.long_run_weekdays),
                         rest_before_long=runs is not None and rule.qualities(runs) <= 1,
                         hard_before_long=runs is None or runs >= rule.hard_apart_from_runs),
        _program(), race,
        cycle_model.firsts_due(version.trame, week, cycle_inputs.firsts_done(store)), runs,
        rule.short_jog_km(runs, version.trame.hypotheses.easy_pace_s),
        _work_paces(version.keys_of(week), version.trame,
                    cycle_report.pacing(store, goal.goal if goal is not None else None)))
