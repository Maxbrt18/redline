"""What a cycle's trame is generated from, read once from the store.

The only reader of the store for the plan generator (`redline.model.plan_generator`): it
gathers, for a cycle starting the week after `today`,
- where the athlete stands: the mean weekly running volume of the `cycle_start_weeks`
  closed weeks before, the low weeks left out (the weeks a cycle planned low, the week of
  a race of priority A or B); when every one is low, the volume of the last week before
  the origin that is not, never a mean of low weeks; raised to the rebuild's floor; and
  the longest run of the last 30 days;
- after a race of priority A or B at most `cycle_return_weeks` before the origin, the
  mean volume of the training weeks before it, when above the start: the level the
  preparation climbs back to;
- the highest weekly volume held over `cycle_held_weeks` closed weeks;
- the minutes the athlete's weekly habits leave for running, when every running day
  states them, and their easy pace over the recent weeks;
- the calibration in force, and whether it is measured and recent;
- the level each run lineage allows next, and the session types already run;
- the runs a week the athlete declares (`redline.model.week_settings`), else the days a
  week the habits leave open to a run, and those days.

And where the athlete stands for the transitions (`standing`): the closed weeks as run,
the low weeks left out, before the floor. And the inputs a cycle opening later would
read (`projected`), the weeks between at their planned volume: what the forecast of the
cycles to come is generated from (`redline.analysis.plan_horizon`).
"""

from __future__ import annotations

import datetime as dt
import math
import statistics
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from typing import Any

from redline.model import calibration as calibration_model
from redline.model import (
    declared_start,
    iso_week,
    rulebook,
    session_kinds,
    week_days,
    week_settings,
)
from redline.model import race as race_model
from redline.model.cycle_templates import CycleTemplates
from redline.model.cycle_transitions import Standing
from redline.model.errors import InputError
from redline.model.hypotheses import ClosedWeek
from redline.model.plan_generator import Goal, Inputs, Week
from redline.model.progression import LEVEL
from redline.model.race import Race
from redline.model.vocabulary import (
    CalibrationConfidence,
    DayKind,
    PlanPhase,
    RacePriority,
    RaceState,
    SessionStatus,
)

from . import ledger, progression_runs

#: The closed weeks the easy pace is read over.
EASY_PACE_WEEKS = 6
#: Habits that leave no running that day.
NO_RUN = frozenset({DayKind.OFF})
#: The phases a planned week is low in, as a deload is.
LOW_PHASES = frozenset({PlanPhase.RECOVERY, PlanPhase.REBUILD, PlanPhase.TAPER})
#: The races whose week is low for the start: the race distorts the week's volume.
LOW_RACE_PRIORITIES = frozenset({RacePriority.A, RacePriority.B})
#: The states of a race run or still to run.
RACE_RUN_OR_AHEAD = frozenset({RaceState.ACTIVE, RaceState.RUN, RaceState.ABANDONED})


def _volumes(rows: list[ledger.Row], weeks: list[str]) -> list[float]:
    return [ledger.week_volume([row for row in rows if row.week == week]).km_run
            for week in weeks]


def minutes(store: Any, first: dt.date) -> int | None:
    """The minutes the habits leave for running in the week from `first`; None when a
    running day states no limit."""
    days = [first + dt.timedelta(days=offset) for offset in range(7)]
    habits = store.habits(days[0], days[-1])
    total = 0
    for day in days:
        habit = week_days.habit_on(habits, day)
        if habit is None:
            return None
        if habit["kind"] in NO_RUN or (habit["kind"] == DayKind.OTHER_SPORT
                                       and not habit.get("run_too")):
            continue
        if habit.get("minutes") is None:
            return None
        total += int(habit["minutes"])
    return total


def days_open(store: Any, first: dt.date) -> int:
    """The days of the week from `first` the habits leave open to a run: not off, nor
    taken by another sport that leaves no run."""
    days = [first + dt.timedelta(days=offset) for offset in range(7)]
    habits = store.habits(days[0], days[-1])
    closed = 0
    for day in days:
        habit = week_days.habit_on(habits, day)
        if habit is not None and (habit["kind"] in NO_RUN or (
                habit["kind"] == DayKind.OTHER_SPORT and not habit.get("run_too"))):
            closed += 1
    return len(days) - closed


def week_runs(store: Any, first: dt.date) -> tuple[int, int]:
    """The runs a week from `first` on: the ones the athlete declares, else the days open;
    and the days the habits leave open."""
    opened = days_open(store, first)
    return week_settings.runs(week_settings.in_force(store.week_settings(), first), opened), opened


def runs_per_week(store: Any, first: dt.date) -> int:
    """The runs a week a trame from `first` is shaped on: never more than the days open."""
    declared, opened = week_runs(store, first)
    return min(declared, opened)


def _easy_pace(rows: list[ledger.Row], today: dt.date) -> float | None:
    since = today - dt.timedelta(weeks=EASY_PACE_WEEKS)
    paces = [row.hours * 3600 / row.km for row in rows
             if row.type == session_kinds.EASY and row.km and row.hours
             and since <= row.date <= today]
    return statistics.median(paces) if paces else None


def lineages(store: Any, book: rulebook.Rulebook, today: dt.date) -> tuple[tuple[str, int],
                                                                          ...]:
    """The level each run lineage allows next, by the intent it follows."""
    found = []
    for proposal in progression_runs.proposals(store, book, today):
        lineage = book.progression.of(proposal.lineage)
        dose = proposal.ceiling or proposal.dose
        level = dose.get(LEVEL) if dose is not None else None
        if lineage is not None and lineage.intent and level is not None:
            found.append((lineage.intent, int(level)))
    return tuple(found)


def types_run(store: Any) -> tuple[str, ...]:
    """The session types a session done was served from, each once, sorted."""
    return tuple(sorted({session["session_type"] for revision in store.active_plans().values()
                         for session in revision["sessions"]
                         if session.get("session_type")
                         and session.get("status") == SessionStatus.DONE}))


def goal(race: Race) -> Goal:
    """The goal a preparation is generated for, from a race whose goal is declared."""
    assert race.goal is not None
    return Goal(race.on, race.goal.distance_km, race.goal.terrain, race.goal.goal_time_s,
                race.goal.firsts)


def firsts_done(store: Any) -> frozenset[str]:
    """The transition kinds already run: a session typed with one, done."""
    return frozenset(session["transition"] for revision in store.active_plans().values()
                     for session in revision["sessions"]
                     if session.get("transition")
                     and session.get("status") == SessionStatus.DONE)


def _closed(today: dt.date, parameters: rulebook.Parameters) -> list[str]:
    """The closed weeks the start reads."""
    current = iso_week.of(today)
    return [iso_week.shift(current, -offset)
            for offset in range(1, parameters.cycle_start_weeks + 1)]


def _held(rows: list[ledger.Row], today: dt.date, parameters: rulebook.Parameters) -> float:
    current = iso_week.of(today)
    weeks = [iso_week.shift(current, -offset)
             for offset in range(1, parameters.cycle_held_weeks + 1)]
    return max(_volumes(rows, weeks), default=0.0)


def _mean(rows: list[ledger.Row], weeks: list[str]) -> float | None:
    return statistics.fmean(_volumes(rows, weeks)) if weeks else None


def _race_weeks(store: Any) -> set[str]:
    """The weeks of the races of priority A or B, run or still to run."""
    return {iso_week.of(race.on) for race in race_model.typed(store)
            if race.priority in LOW_RACE_PRIORITIES and race.state in RACE_RUN_OR_AHEAD}


def low_weeks(store: Any, planned_low: Collection[str]) -> set[str]:
    """The weeks the start leaves out: `planned_low`, the weeks a cycle planned low, and the
    week of a race of priority A or B, run or still to run."""
    return set(planned_low) | _race_weeks(store)


def _return(store: Any, volume: Callable[[str], float | None], origin: str,
            low: Collection[str], start: float,
            parameters: rulebook.Parameters) -> float | None:
    """The volume a preparation opening in `origin` climbs back to: the mean volume of the
    `cycle_start_weeks` weeks not low before the last race of priority A or B, when that
    race's week is at most `cycle_return_weeks` before `origin` and the mean is above
    `start`; None otherwise. A reduction shorter than about four weeks keeps most of the
    adaptations (Mujika & Padilla 2000)."""
    weeks = parameters.cycle_return_weeks
    if weeks is None:
        return None
    raced = [week for week in _race_weeks(store)
             if iso_week.shift(origin, -weeks) <= week < origin]
    if not raced:
        return None
    before = (iso_week.shift(max(raced), -offset)
              for offset in range(1, parameters.cycle_held_weeks + 1))
    trained = [km for km in (volume(week) for week in before if week not in low)
               if km is not None][:parameters.cycle_start_weeks]
    level = statistics.fmean(trained) if trained else 0.0
    return round(level, 1) if level > start else None


def _start(volume: Callable[[str], float | None], closed: Sequence[str],
           before: Sequence[str], low: Collection[str], floor: float) -> float:
    """The start of a cycle: the mean volume of the `closed` weeks that are not low; when
    every one is, the volume of the first week of `before` (the weeks before the origin,
    newest first) that is not low and has one; the floor under both."""
    lived = [km for km in (volume(week) for week in closed if week not in low)
             if km is not None]
    if not lived:
        lived = next(([km] for km in (volume(week) for week in before if week not in low)
                      if km is not None), [])
    return max(statistics.fmean(lived) if lived else 0.0, floor)


class NoStart(InputError):
    """No volume run gives a cycle its start, and the coach has declared none
    (`redline.model.declared_start`)."""


NO_START = ("no volume run to start a cycle from: the coach declares one with "
            "`redline cycle start --km <km> --long-km <km> --decision ...`")


def start_missing(store: Any, templates: CycleTemplates, today: dt.date) -> bool:
    """Whether a cycle starting the week after `today` has no start to grow from."""
    try:
        inputs(store, templates, today)
    except NoStart:
        return True
    return False


def standing(store: Any, templates: CycleTemplates, today: dt.date,
             planned_low: Collection[str]) -> Standing:
    """Where the athlete stands on `today`; `planned_low`: the weeks a cycle planned low."""
    parameters = rulebook.current().parameters
    rows = ledger.parse_ledger(store)
    closed = _closed(today, parameters)
    low = low_weeks(store, planned_low)
    floor = _held(rows, today, parameters) * templates.rebuild.floor_pct / 100
    return Standing(round(_mean(rows, closed) or 0.0, 1),
                    _round(_mean(rows, [week for week in closed if week not in low])),
                    round(floor, 1))


def closed_weeks(store: Any, today: dt.date, planned_low: Collection[str],
                 weeks: int) -> tuple[ClosedWeek, ...]:
    """Each of the last `weeks` closed weeks before `today` as run, newest first, the
    weeks a cycle planned low left out."""
    rows = ledger.parse_ledger(store)
    current = iso_week.of(today)
    labels = [week for week in (iso_week.shift(current, -offset)
                                for offset in range(1, weeks + 1)) if week not in planned_low]
    return tuple(ClosedWeek(label, km, _longest(rows, label))
                 for label, km in zip(labels, _volumes(rows, labels), strict=True))


def _longest(rows: list[ledger.Row], week: str) -> float:
    return max((row.km or 0.0 for row in rows
                if row.week == week and row.type in ledger.RUN_TYPES), default=0.0)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def inputs(store: Any, templates: CycleTemplates, today: dt.date) -> Inputs:
    """The inputs of a cycle starting the week after `today`."""
    book = rulebook.current()
    parameters = rulebook.current().parameters
    rows = ledger.parse_ledger(store)
    current = iso_week.of(today)
    held = _held(rows, today, parameters)
    holding = store.cycle_for_week(current)
    planned = holding.week(current) if holding is not None else None

    def volume(label: str) -> float | None:
        """A closed week as run, today's week as its cycle plans it."""
        if label != current:
            return _volumes(rows, [label])[0]
        return planned.volume_km if planned is not None else None

    low = low_weeks(store, store.planned_low_weeks())
    start = _start(volume, _closed(today, parameters),
                   [iso_week.shift(current, -offset)
                    for offset in range(parameters.cycle_held_weeks)],
                   low, held * templates.rebuild.floor_pct / 100)
    longest = ledger.longest_recent(rows, today) or 0.0
    if start <= 0:
        declared = declared_start.in_force(store.declared_starts(), today)
        if declared is None:
            raise NoStart(NO_START)
        start, longest = declared.km, longest or declared.long_km
    found = calibration_model.in_force(store.calibration_rows())
    fresh = parameters.calibration_fresh_weeks
    calibrated = (found is not None and found.confidence == CalibrationConfidence.MEASURED
                  and fresh is not None and (today - found.adopted_on).days <= fresh * 7)
    origin = iso_week.shift(current, 1)
    return Inputs(origin, round(start, 1), round(longest, 1),
                  round(held, 1), parameters.cycle_ramp_max_pct,
                  parameters.cycle_long_step_max_pct,
                  minutes(store, iso_week.monday(origin)), _easy_pace(rows, today),
                  calibrated, found.adopted_on if found else None,
                  lineages(store, book, today), parameters.quality_sessions_per_week,
                  parameters.transitions_per_week, types_run(store),
                  *week_runs(store, iso_week.monday(origin)),
                  return_km=_return(store, volume, origin, low, start, parameters))


def _planned_longest(week: Week) -> float:
    """The longest run a planned week holds: its long run, else the longest of its easy
    runs."""
    return week.long_run_km or week.run_km_max or 0.0


def projected(store: Any, templates: CycleTemplates, today: dt.date, planned: Sequence[Week],
              origin: str) -> Inputs:
    """The inputs of a cycle opening in `origin`, as the planner reads them on the last day
    before it: the week before `origin` still runs then, so the start and the held volume
    read the weeks closed before it, and the longest run the days up to that last day. The
    closed weeks count as run and the weeks from today's on at their planned volume and
    longest run, the low weeks left out as `inputs` leaves them, the weeks a cycle plans
    low ahead with them; the level to climb back to read the same way; the habits of
    `origin`'s week; the rest as today."""
    base = inputs(store, templates, today)
    parameters = rulebook.current().parameters
    rows = ledger.parse_ledger(store)
    current = iso_week.of(today)
    ahead = {week.label: week for week in planned if current <= week.label < origin}

    def volume(label: str) -> float:
        week = ahead.get(label)
        return week.volume_km if week is not None else _volumes(rows, [label])[0]

    def before(count: int) -> list[str]:
        return [iso_week.shift(origin, -offset) for offset in range(1, count + 1)]

    def closed_before(count: int) -> list[str]:
        return [iso_week.shift(origin, -offset) for offset in range(2, count + 2)]

    low = low_weeks(store, store.planned_low_weeks()) | {
        week.label for week in ahead.values() if week.deload or week.phase in LOW_PHASES}
    held = max((volume(label) for label in closed_before(parameters.cycle_held_weeks)),
               default=0.0)
    start = _start(volume, closed_before(parameters.cycle_start_weeks),
                   before(parameters.cycle_held_weeks), low,
                   held * templates.rebuild.floor_pct / 100)
    days = parameters.transition_lookback_days
    monday = iso_week.monday(origin)
    last = monday - dt.timedelta(days=1)
    run = [row.km or 0.0 for row in rows if row.type in ledger.RUN_TYPES and row.km
           and row.date <= today and 0 <= (last - row.date).days < days]
    longest = max([*run, *(_planned_longest(ahead[label])
                           for label in before(math.ceil(days / 7)) if label in ahead)],
                  default=0.0)
    runs, opened = week_runs(store, monday)
    return replace(base, origin=origin, start_km=round(start, 1), start_long_km=longest,
                   held_km=round(held, 1), minutes_per_week=minutes(store, monday),
                   runs_per_week=runs, days_open=opened,
                   return_km=_return(store, volume, origin, low, start, parameters))
