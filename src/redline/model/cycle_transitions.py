"""Which cycle follows the active one, and the trame of the next.

The planner keeps one cycle active (`redline.model.cycles`): this module says, from the
active version, the races, the declared breaks and where the athlete stands, whether a
new cycle starts, of which kind and why. It reads arguments only.

- No active cycle: a recovery when a race was run within its recovery, else the general
  preparation at the default level; the first version an instance gets is its takeover.
- Whatever the cycle, a declared break in progress, or a start under the rebuild's floor,
  calls for a rebuild; a rebuild in progress is not started again. The weeks a cycle
  planned low (a taper, a deload, a recovery, a rebuild) are not a start, and a recovery
  reads no floor: the weeks around a race are low by design.
- A preparation whose race is run or abandoned gives way to a recovery; one whose race is
  cancelled, dropped or no longer of priority A, to the general preparation: there is no
  goal left to prepare, and the next goal's window asks its own review. A postponed race
  keeps its preparation until its new day is set, which replans it
  (`redline.model.hypotheses`).
- The general preparation gives way to a recovery when a race is run after it was
  written, and to its next block on the last day of its block.
- A recovery whose morning trace stays above its base on its last day (`sore`) is
  lengthened by a week, up to the longest its template gives; one whose signals are all
  clean on the last day of a week (`clean`), its early weeks run, gives way to the general
  preparation at once (`recovered`); otherwise it gives way to the general preparation on
  its last day, and so does a rebuild,
  or as soon as the volume held is run again. A rebuild's end asks for a plan review at
  once when a goal's window is open (`review_week`, `returned`): the preparation it
  interrupted, or the one it delayed, is replanned from where the athlete stands.

A transition starts with the week after `today`: on a cycle's last day, the Sunday its
review is written, the next cycle follows its last week. Entering a preparation is never
automatic: a plan review proposes it when a candidate can start (`review_week`), the
athlete takes it.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from . import iso_week
from . import plan_generator as generator
from .cycle_templates import CycleTemplates
from .cycles import CycleVersion, ends_on
from .efforts import Break
from .errors import ConfigError
from .plan_generator import Inputs, Trame
from .race import RECOVERED_FROM, Race
from .session_types import SessionTypes
from .vocabulary import CycleCause, CycleKind, GeneralLevel, RacePriority, RaceState

#: The race states that end a preparation without a race run.
LEFT_UNRUN = frozenset({RaceState.CANCELLED, RaceState.DROPPED})


@dataclass(frozen=True)
class Standing:
    """Where the athlete stands, over the closed weeks the start reads.

    `run_km`: the mean weekly running volume. `start_km`: the same, the weeks a cycle
    planned low (a deload, a taper, a recovery, a rebuild) left out, None when every one
    is. `floor_km`: the rebuild's floor."""

    run_km: float
    start_km: float | None
    floor_km: float

    @property
    def under_floor(self) -> bool:
        return self.start_km is not None and self.start_km < self.floor_km


@dataclass(frozen=True)
class Transition:
    kind: CycleKind
    cause: CycleCause
    level: GeneralLevel | None = None
    #: The race a recovery follows.
    race: Race | None = None
    #: The last week a rebuild may hold (`rebuild_until`).
    until: str | None = None
    #: A general block that follows a recovery: it opens on a week of resumption.
    resumes: bool = False


def _recovery_weeks(templates: CycleTemplates, race: Race) -> int | None:
    if race.distance_km is None:
        return None
    template = templates.recovery_after(race.distance_km, race.climb_m)
    return None if template is None else int(template.weeks.low) or 1


def _recovering_from(races: Sequence[Race], templates: CycleTemplates, today: dt.date,
                     since: dt.date | None = None) -> Race | None:
    """The last race run, on `since` or after it, whose recovery is not over."""
    for race in reversed(races):
        if race.state not in RECOVERED_FROM or race.on > today:
            continue
        if since is not None and race.on < since:
            return None
        weeks = _recovery_weeks(templates, race)
        if weeks is not None and today <= race.on + dt.timedelta(weeks=weeks):
            return race
        return None
    return None


def _general(templates: CycleTemplates, cause: CycleCause = CycleCause.TRANSITION,
             level: GeneralLevel | None = None, *, resumes: bool = False) -> Transition:
    return Transition(CycleKind.GENERAL, cause, level=level or templates.default_level,
                      resumes=resumes)


def general_after(templates: CycleTemplates) -> Transition:
    """The general preparation at its default level, as on a cycle's last day."""
    return _general(templates)


def rebuild_until(races: Sequence[Race], templates: CycleTemplates,
                  today: dt.date) -> str | None:
    """The last week a rebuild may hold: the week before the taper of the goal ahead, so
    that its preparation keeps a whole taper; None without a goal its templates serve."""
    goal = next((race for race in races if race.priority == RacePriority.A
                 and race.state == RaceState.ACTIVE and race.on >= today
                 and race.goal is not None), None)
    if goal is None or goal.goal is None:
        return None
    template = templates.preparation_for(goal.goal.distance_km, goal.goal.terrain)
    if template is None:
        return None
    return iso_week.shift(iso_week.of(goal.on), -template.taper_weeks)


def next_cycle(active: CycleVersion | None, races: Sequence[Race], breaks: Sequence[Break],
               standing: Standing, today: dt.date, templates: CycleTemplates, *,
               first: bool = False, sore: bool = False,
               clean: bool = False) -> Transition | None:
    """The transition due today, or None: the active cycle goes on. `first`: the instance
    has no version yet, so the one written is its takeover. `sore`: a zone's morning trace
    stands above its base, which lengthens a recovery. `clean`: no signal stands out,
    which may end it early."""
    if active is None:
        cause = CycleCause.MIGRATION if first else CycleCause.TRANSITION
        ran = _recovering_from(races, templates, today)
        if ran is not None:
            return Transition(CycleKind.RECOVERY, cause, race=ran)
        return _general(templates, cause)
    broken = any(pause.starts_on <= today <= pause.ends_on for pause in breaks)
    last_day = today >= ends_on(active.trame)
    if active.kind == CycleKind.REBUILD:
        back = standing.run_km >= active.trame.hypotheses.held_km
        if not broken and (last_day or back):
            return _general(templates)
        return None
    if broken or (standing.under_floor and active.kind != CycleKind.RECOVERY):
        until = rebuild_until(races, templates, today)
        if until is not None and until <= iso_week.of(today):
            # The goal's taper has begun: a rebuild would hold none of its weeks.
            return None
        return Transition(CycleKind.REBUILD, CycleCause.TRANSITION, until=until)
    if active.kind == CycleKind.PREPARATION:
        race = next((race for race in races if race.key == active.race_key), None)
        if race is not None and race.state in RECOVERED_FROM:
            return Transition(CycleKind.RECOVERY, CycleCause.TRANSITION, race=race)
        if race is None or race.state in LEFT_UNRUN or race.priority != RacePriority.A:
            return _general(templates)
        return None
    if active.kind == CycleKind.GENERAL:
        ran = (_recovering_from(races, templates, today, active.created_on)
               if active.created_on is not None else None)
        if ran is not None:
            return Transition(CycleKind.RECOVERY, CycleCause.TRANSITION, race=ran)
        if last_day:
            return _general(templates, CycleCause.BLOCK_END, active.level)
        return None
    if active.kind == CycleKind.RECOVERY and last_day and sore:
        extended = _extension(active, races, templates)
        if extended is not None:
            return extended
    if (active.kind == CycleKind.RECOVERY and not last_day and clean
            and _recovered(active, races, templates, today)):
        return _general(templates, CycleCause.RECOVERED, resumes=True)
    return _general(templates, resumes=active.kind == CycleKind.RECOVERY) if last_day else None


def _recovered(active: CycleVersion, races: Sequence[Race], templates: CycleTemplates,
               today: dt.date) -> bool:
    """Whether a recovery may end with the week of `today`: its last day, and the weeks
    after the race reach the fewest its template gives."""
    race = next((race for race in races if race.key == active.race_key), None)
    if race is None or race.distance_km is None:
        return False
    template = templates.recovery_after(race.distance_km, race.climb_m)
    current = iso_week.of(today)
    run = (iso_week.monday(current) - iso_week.monday(iso_week.of(race.on))).days // 7
    return (template is not None and today == iso_week.sunday(current)
            and run >= template.early_weeks)


def _extension(active: CycleVersion, races: Sequence[Race],
               templates: CycleTemplates) -> Transition | None:
    """One more week of the recovery, while it is shorter than its template's longest."""
    race = next((race for race in races if race.key == active.race_key), None)
    if race is None or race.distance_km is None:
        return None
    template = templates.recovery_after(race.distance_km, race.climb_m)
    if template is None:
        return None
    lasted = (iso_week.monday(active.last_week) - iso_week.monday(iso_week.of(race.on))).days // 7
    if lasted >= int(template.weeks.high):
        return None
    return Transition(CycleKind.RECOVERY, CycleCause.EXTENSION, race=race)


#: The marker of a coach's decision to wait for a candidate that starts later, followed by
#: the goal's key and the candidate's first week (`deferral_key`).
DEFER_PREFIX = "plan-review-defer:"


def deferral_key(goal_key: str, week: str) -> str:
    return f"{DEFER_PREFIX}{goal_key}:{week}"


def review_week(active: CycleVersion | None, goal: Race | None, templates: CycleTemplates,
                today: dt.date, *, proposal_open: bool, reviewed: bool,
                returned: bool = False, deferred: str | None = None) -> str | None:
    """The week a plan review is due for, or None. It is due when a candidate of the goal's
    preparation can start the week after today, while no preparation is in force nor
    proposed: on the first week a candidate starts, or at once for a goal whose window was
    already open when no review had been asked yet (`reviewed`) or when a rebuild has just
    ended (`returned`). A coach who retained a candidate that starts later (`deferred`, its
    first week) is asked again on that week only, unless a rebuild ends before."""
    if (goal is None or goal.goal is None or goal.on < today or proposal_open
            or (active is not None and active.kind == CycleKind.PREPARATION)):
        return None
    template = templates.preparation_for(goal.goal.distance_km, goal.goal.terrain)
    if template is None:
        return None
    upcoming = iso_week.shift(iso_week.of(today), 1)
    starts = set(generator.candidate_starts(template, goal.on).values())
    if upcoming < min(starts) or upcoming > iso_week.of(goal.on):
        return None
    if returned:
        return upcoming
    if deferred is not None and upcoming <= deferred:
        return upcoming if upcoming == deferred else None
    return upcoming if upcoming in starts or not reviewed else None


def trame(transition: Transition, templates: CycleTemplates, inputs: Inputs,
          catalogue: SessionTypes) -> Trame:
    """The trame the transition starts: the general block at its level, the recovery of the
    race's distance, or the rebuild."""
    if transition.kind == CycleKind.GENERAL:
        level = transition.level or templates.default_level
        general = templates.general_at(level)
        if general is None:
            raise ConfigError(f"no general template at the level {level}")
        return generator.general(general, inputs, catalogue, resumes=transition.resumes)
    if transition.kind == CycleKind.RECOVERY:
        race = transition.race
        recovery = (templates.recovery_after(race.distance_km, race.climb_m)
                    if race is not None and race.distance_km is not None else None)
        if recovery is None:
            raise ConfigError("no recovery template serves the race's distance")
        if transition.cause == CycleCause.EXTENSION:
            return generator.recovery_extension(recovery, inputs)
        return generator.recovery(recovery, inputs)
    if transition.kind == CycleKind.REBUILD:
        return generator.rebuild(templates.rebuild, inputs, transition.until)
    raise ValueError(f"a {transition.kind} is never entered by a transition")
