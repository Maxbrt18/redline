"""Cycle templates: the method each kind of training cycle follows, version 10.

One template sort per `CycleKind`, each a top-level table list of `cycle_templates.toml`:
- `[[preparation]]`, by race distance and terrain: the window before the goal, its
  phases, what climbs in each, their quality slots by role and the intents each serves
  (`SessionIntent`), the share of the goal pace run as the race comes, the taper, the
  deloads;
- `[[general]]`, by level: the general preparation between goals, in blocks, its volume
  band, its key session, its deloads triggered by signals;
- `[[recovery]]`, by the race's effort distance: the weeks after a race, each one an
  anchor, a straight line between two (`CycleTemplates.recovery_after`);
- `[[rebuild]]`: the way back after a break, from a floor.

Each phase and each sort says its strength (`StrengthPlan`): how many sessions a week,
how much of the routine (`StrengthDose`), the exercises it leaves out by trait. Which
routine serves a dose is the strength program's (`redline.model.program`), never the
template's.

A template is a method: it holds no athlete value. Volumes are shares of the highest
weekly volume the athlete held; intensities are bands around a reference (`IntensityRef`),
a speed reference in % of its speed, never of its pace. The `[pace]` tables move a band
with a repetition's length (`PaceTables`), and give the band of a segment run by its
duration; `redline.model.pacing` renders them. What a key session is and how much
of it, the catalogue of session types decides at its intent's level
(`redline.model.session_types`). An instance declares its own
`cycle_templates.toml`, which replaces the engine's as a whole; `version` says which
format it follows.
"""

from __future__ import annotations

import itertools
import math
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from . import formats
from .errors import ConfigError
from .schema import Field, Schema, SchemaError, field
from .vocabulary import (
    SPEED_REFS,
    Climbs,
    CycleKind,
    DeloadMode,
    GeneralLevel,
    IntensityRef,
    PaceDomain,
    PlanPhase,
    RaceTerrain,
    SessionIntent,
    SlotRole,
    StrengthDose,
    StrengthTrait,
)

DEFAULT = Path(__file__).with_name("cycle_templates.default.toml")
INSTANCE_NAME = "cycle_templates.toml"
VERSION = 10
#: The phases of a preparation's window, in the order they run; the taper ends it.
PREPARATION_PHASES = (PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC, PlanPhase.TAPER)
#: The bounds a band may take, by reference: % of a speed, the 1-10 effort scale, zones.
BAND_BOUNDS: dict[IntensityRef, tuple[float, float]] = {
    **dict.fromkeys(SPEED_REFS, (50.0, 130.0)),
    IntensityRef.RPE: (1.0, 10.0),
    IntensityRef.HR_ZONE: (1.0, 5.0),
}


class TemplateError(ConfigError):
    """Unreadable or non-conforming cycle templates."""


# ------------------------------------------------------------------ the declaration


def _range(name: str, kind: type, low: float, high: float, note: str = "",
           required: bool = True) -> Field:
    return field(name, list, required=required, minimum=2, maximum=2,
                 item=field(name, kind, minimum=low, maximum=high), note=note)


def _ordered(*names: str) -> Callable[[dict], list[str]]:
    """The check that each named [minimum, maximum] range is in order."""
    def check(data: dict) -> list[str]:
        return [f"{name} {data[name]} is not a [minimum, maximum] range" for name in names
                if data.get(name) is not None and data[name][0] > data[name][1]]
    return check


def _all(*checks: Callable[[dict], list[str]]) -> Callable[[dict], list[str]]:
    return lambda data: [problem for check in checks for problem in check(data)]


def _band_check(data: dict) -> list[str]:
    low, high = BAND_BOUNDS[IntensityRef(data["ref"])]
    band = data["band"]
    problems = []
    if not all(low <= value <= high for value in band):
        problems.append(f"band {band}: from {low:g} to {high:g} for {data['ref']}")
    if band[0] > band[1]:
        problems.append(f"band {band} is not a [minimum, maximum] range")
    return problems


INTENSITY = Schema("intensity", [
    field("ref", str, choices=tuple(IntensityRef)),
    _range("band", float, 0, 1000,
           note="% of the speed for a speed reference, the 1-10 scale for rpe, zones"),
], check=_band_check)

#: The domains a long run's portion may run at: an effort a speed band renders.
PORTION_DOMAINS = (PaceDomain.STEADY, PaceDomain.FIRST_THRESHOLD, PaceDomain.EFFORT_MARATHON,
                   PaceDomain.EFFORT_HALF, PaceDomain.GOAL_PACE)

PORTION = Schema("portion", [
    field("domain", str, choices=PORTION_DOMAINS,
          note="the effort the portion runs at, rendered from [pace.domains]"),
    _range("share", float, 0, 1,
           note="the share of the long run at its end the portion takes, from the phase's "
                "first week to its last"),
    _range("band", float, 50, 130, required=False,
           note="% of the domain's reference speed; absent, the domain's own band"),
    field("rising", bool, required=False,
          note="the portion rises from the easy pace to its band, instead of holding it"),
], check=_ordered("share", "band"))

LONG_RUN_FORMAT = Schema("[[long_run_format]]", [
    field("slug", str, pattern=formats.SLUG),
    field("portion", dict, required=False, schema=PORTION,
          note="the part of the long run run at an effort; absent, the long run is easy"),
])

LONG_RUN_TURNS = (
    field("long_run_turns", list, required=False, minimum=1, maximum=6,
          item=field("format", str, pattern=formats.SLUG),
          note="the long run's formats, week after week in turn; absent, an easy long run"),
    field("long_run_from_cap", bool, required=False,
          note="the long run takes its turns only once it reaches its ceiling; easy before"),
)


#: The intents a slot may serve: every intent but the reminder's, which the week adds.
SLOT_INTENTS = tuple(intent for intent in SessionIntent if intent != SessionIntent.SPEED)

SERVE = Schema("serve", [
    field("intent", str, choices=SLOT_INTENTS,
          note="what the slot develops; its type comes from the catalogue"),
    field("intensity", dict, schema=INTENSITY),
])


def _slot_check(data: dict) -> list[str]:
    intents = [serve["intent"] for serve in data["serve"]]
    problems = [] if len(set(intents)) == len(intents) else [f"serve {intents}: each once"]
    turns = data.get("turns")
    if (turns is None) != (data.get("turns_from_runs") is None):
        problems.append("turns and turns_from_runs go together")
    problems += [f"turns: {intent} is not an intent the slot serves"
                 for intent in dict.fromkeys(turns or ()) if intent not in intents]
    if (data.get("heavy_max") is None) != (data.get("heavy_spacing_days") is None):
        problems.append("heavy_max and heavy_spacing_days go together")
    return problems


SLOT = Schema("slot", [
    field("role", str, choices=(str(SlotRole.HARD), str(SlotRole.MODERATE)),
          note="the hard quality of the week, or its easier threshold from five runs on"),
    field("serve", list, minimum=1, maximum=4, item=field("serve", dict, schema=SERVE),
          note="the intents tried in order: the first a type serves holds the slot"),
    field("heavy_max", int, required=False, minimum=0, maximum=10,
          note="the heavy sessions the slot serves over the preparation"),
    field("heavy_spacing_days", int, required=False, minimum=1, maximum=28,
          note="the fewest days between two heavy sessions"),
    field("turns", list, required=False, minimum=2, maximum=6,
          item=field("turns", str, choices=SLOT_INTENTS),
          note="the intent tried first, week after week in turn, from turns_from_runs on"),
    field("turns_from_runs", int, required=False, minimum=1, maximum=7,
          note="the runs a week from which the slot takes its turns"),
], check=_slot_check)


def _slots_check(data: dict) -> list[str]:
    roles = [slot["role"] for slot in data.get("slot") or []]
    problems = [f"one {role} slot at most" for role in sorted(set(roles))
                if roles.count(role) > 1]
    if SlotRole.MODERATE in roles and SlotRole.HARD not in roles:
        problems.append("a moderate slot goes with a hard one")
    return problems


def _caps_check(data: dict) -> list[str]:
    caps = data.get("long_run_minutes_by_runs")
    if not caps:
        return []
    runs, minutes = [pair[0] for pair in caps], [pair[1] for pair in caps]
    if not all(isinstance(value, int) and not isinstance(value, bool) and value >= 1
               for value in (*runs, *minutes)):
        return [f"long_run_minutes_by_runs {caps}: [runs a week, minutes] integer pairs"]
    if runs != sorted(set(runs)) or minutes != sorted(minutes):
        return [f"long_run_minutes_by_runs {caps}: runs rising, minutes never falling"]
    return []


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _curve_problems(name: str, points: list, width: int, low: float, high: float) -> list[str]:
    """A curve's problems: [x, value...] points, x rising, every value from `low` to
    `high` and never rising with x, a [minimum, maximum] pair in order."""
    shape = "[x, %]" if width == 2 else "[x, minimum %, maximum %]"
    if not all(isinstance(point, list) and len(point) == width and all(map(_number, point))
               for point in points):
        return [f"{name} {points}: {shape} number points"]
    xs = [point[0] for point in points]
    problems = []
    if xs != sorted(set(xs)) or xs[0] <= 0:
        problems.append(f"{name} {points}: x positive and rising")
    if any(not low <= value <= high for point in points for value in point[1:]):
        problems.append(f"{name} {points}: every % from {low:g} to {high:g}")
    columns = [[point[index] for point in points] for index in range(1, width)]
    if any(column != sorted(column, reverse=True) for column in columns):
        problems.append(f"{name} {points}: the % never rises with x")
    if width == 3 and any(point[1] > point[2] for point in points):
        problems.append(f"{name} {points}: each [minimum, maximum] in order")
    return problems


def _curve(name: str, width: int, note: str, required: bool = True) -> Field:
    return field(name, list, required=required, minimum=1, maximum=12,
                 item=field("point", list, minimum=width, maximum=width), note=note)


def _goal_pace_check(data: dict) -> list[str]:
    points = data.get("goal_pace_pct_by_weeks")
    return [] if points is None else _curve_problems("goal_pace_pct_by_weeks", points, 2,
                                                     *BAND_BOUNDS[IntensityRef.GOAL_PACE])


LONG_RUN_CAPS = field("long_run_minutes_by_runs", list, required=False, minimum=1,
                      maximum=7, item=field("cap", list, minimum=2, maximum=2),
                      note="[runs a week, minutes] pairs: the longest long run from each "
                           "number of runs on; absent, no cap by the runs")


def _strength_schema(where: str, *, deload: bool = False, taper: bool = False) -> Schema:
    return Schema(where, [
        field("sessions", int, minimum=0, maximum=4, note="strength sessions a week"),
        field("dose", str, choices=tuple(StrengthDose)),
        field("drop_traits", list, required=False,
              item=field("trait", str, choices=tuple(StrengthTrait)),
              note="the exercises left out, by trait"),
        *([field("deload_dose", str, required=False, choices=tuple(StrengthDose),
                 note="the dose of a deload week; absent, the phase's")] if deload else []),
        *([field("last_days_before_race", int, minimum=0, maximum=14,
                 note="no strength session within this many days of the race")]
          if taper else []),
    ])


def _phase_schema(phase: PlanPhase) -> Schema:
    ranged = phase != PlanPhase.TAPER
    return Schema(f"[preparation.{phase}]", [
        *([_range("weeks", int, 0, 20),
           field("long_run_share_max", float, minimum=0, maximum=1,
                 note="the largest share of a week's volume its long run takes")]
          if ranged else []),
        *([field("climbs", str, choices=tuple(Climbs),
                 note="what climbs in the phase: the volume, or the levels")]
          if ranged else []),
        field("slot", list, required=False, maximum=2, item=field("slot", dict, schema=SLOT)),
        field("strength", dict, schema=_strength_schema(
            f"[preparation.{phase}.strength]", deload=ranged, taper=not ranged)),
        *LONG_RUN_TURNS,
    ], check=_all(_ordered("weeks"), _slots_check))


DELOAD_FIELDS = (
    field("deload_mode", str, choices=tuple(DeloadMode)),
    _range("deload_every_weeks", int, 2, 8, required=False,
           note="a scheduled deload comes every N weeks"),
    _range("deload_days", int, 1, 7, required=False, note="a triggered deload lasts N days"),
    field("deload_cut_pct", int, required=False, minimum=10, maximum=60,
          note="the share of the volume a deload cuts, of the days it covers when triggered"),
    field("deload_spacing_days", int, required=False, minimum=1, maximum=28,
          note="a triggered deload starts at least N days after the previous one ended"),
)
#: What each deload mode needs; the fields only the other mode needs do not apply to it.
DELOAD_NEEDS = {DeloadMode.SCHEDULED: ("deload_every_weeks", "deload_cut_pct"),
                DeloadMode.TRIGGERED: ("deload_days", "deload_cut_pct", "deload_spacing_days")}


def _deload_check(data: dict) -> list[str]:
    mode = DeloadMode(data["deload_mode"])
    others = {name for other, names in DELOAD_NEEDS.items() if other != mode
              for name in names} - set(DELOAD_NEEDS[mode])
    return ([f"a {mode} deload needs {name}" for name in DELOAD_NEEDS[mode]
             if data.get(name) is None]
            + [f"{name} does not apply to a {mode} deload" for name in sorted(others)
               if data.get(name) is not None])


def _preparation_check(data: dict) -> list[str]:
    phases = [PlanPhase(name) for name in data["phases"]]
    problems = []
    if phases != sorted(set(phases), key=PREPARATION_PHASES.index) or phases[-1:] != [
            PlanPhase.TAPER]:
        problems.append(f"phases {data['phases']}: each once, in the order "
                        f"{', '.join(PREPARATION_PHASES)}, the taper last")
    declared = [phase for phase in PREPARATION_PHASES if data.get(str(phase)) is not None]
    problems += [f"phase {phase} is listed without its [preparation.{phase}] table"
                 for phase in phases if phase not in declared]
    problems += [f"[preparation.{phase}] is not a listed phase"
                 for phase in declared if phase not in phases]
    shortest = data["taper_weeks"] + sum(data[str(phase)]["weeks"][0] for phase in phases
                                         if phase != PlanPhase.TAPER and phase in declared)
    if shortest > data["window_weeks"][1]:
        problems.append(f"the phases last {shortest} weeks at least, beyond the window's "
                        f"{data['window_weeks'][1]}")
    return problems


PREPARATION = Schema("[[preparation]]", [
    field("slug", str, pattern=formats.SLUG),
    field("terrain", str, required=False, choices=tuple(RaceTerrain),
          note="absent, the template serves either terrain"),
    field("distance_km_max", float, minimum=1, maximum=400,
          note="the longest race the template serves"),
    field("taper_weeks", int, minimum=1, maximum=6, note="the race week included"),
    _range("taper_cut_pct", int, 0, 100, note="the taper's mean volume drop"),
    *DELOAD_FIELDS,
    field("phases", list, minimum=1, maximum=len(PREPARATION_PHASES),
          item=field("phase", str, choices=tuple(PREPARATION_PHASES))),
    _range("window_weeks", int, 1, 40, note="the phases from the first to the race week"),
    field("min_held_km", float, minimum=0,
          note="under this highest weekly volume held, the template is out of its domain"),
    field("peak_pct_of_held", float, minimum=100, maximum=200,
          note="the highest peak a candidate may propose, in % of the highest weekly volume "
               "held"),
    field("long_run_km_max", float, minimum=5, maximum=80,
          note="the longest long run of the preparation"),
    LONG_RUN_CAPS,
    _curve("goal_pace_pct_by_weeks", 2, required=False,
           note="[weeks before the race, % of the goal speed] points, a straight line between "
                "two, held beyond: what a goal-pace band runs at; absent, the band itself"),
    *(field(str(phase), dict, required=False, schema=_phase_schema(phase))
      for phase in PREPARATION_PHASES),
], check=_all(_ordered("taper_cut_pct", "window_weeks", "deload_every_weeks", "deload_days"),
              _deload_check, _preparation_check, _caps_check, _goal_pace_check))


def _general_check(data: dict) -> list[str]:
    progress = data["level"] == GeneralLevel.PROGRESS
    if progress and data.get("ramp_max_pct") is None:
        return ["the progress level needs ramp_max_pct"]
    if not progress and data.get("ramp_max_pct") is not None:
        return [f"ramp_max_pct belongs to the progress level, not {data['level']}"]
    return []


GENERAL = Schema("[[general]]", [
    field("level", str, choices=tuple(GeneralLevel)),
    *DELOAD_FIELDS,
    field("block_weeks", int, minimum=1, maximum=12,
          note="a version covers one block; the next block is a new version"),
    _range("volume_pct", float, 0, 150, note="% of the highest weekly volume held"),
    field("band_from_km", float, minimum=0,
          note="under this highest weekly volume held, the band is the volume held"),
    field("long_run_share_max", float, minimum=0, maximum=1),
    LONG_RUN_CAPS,
    field("min_held_km", float, minimum=0),
    field("ramp_max_pct", float, required=False, minimum=0, maximum=20),
    field("slot", list, required=False, maximum=2, item=field("slot", dict, schema=SLOT)),
    field("levels_hold", bool, required=False,
          note="the slots' levels never climb within the block: a level to maintain"),
    field("strength", dict, schema=_strength_schema("[general.strength]")),
    *LONG_RUN_TURNS,
], check=_all(_ordered("volume_pct", "deload_every_weeks", "deload_days"), _deload_check,
              _slots_check, _general_check, _caps_check))

def _early_check(data: dict) -> list[str]:
    early, weeks = data.get("early_weeks"), data.get("weeks")
    if early is None or weeks is None or early <= weeks[0]:
        return []
    return [f"early_weeks {early} is longer than the {weeks[0]} weeks planned"]


RECOVERY = Schema("[[recovery]]", [
    field("distance_km", float, minimum=1, maximum=400,
          note="the effort distance of the race this recovery follows: an anchor, a "
               "straight line to the next one"),
    _range("weeks", int, 1, 8, note="the weeks planned, and the longest it is lengthened to"),
    field("early_weeks", int, minimum=1, maximum=8,
          note="the fewest weeks it lasts when no zone's morning trace stands above its "
               "base and no rule holds quality"),
    _range("volume_pct", float, 0, 150, note="% of the highest weekly volume held"),
    field("run_minutes_max", float, minimum=10, maximum=240,
          note="the longest run of a recovery week, in minutes at the easy pace"),
    field("long_run_share_max", float, minimum=0, maximum=1),
    field("strength", list, minimum=1, maximum=8,
          item=field("week", dict, schema=_strength_schema("[[recovery]].strength")),
          note="the strength of each week after the race, the last one held after it"),
], check=_all(_ordered("weeks", "volume_pct"), _early_check))

REBUILD = Schema("[[rebuild]]", [
    field("floor_pct", float, minimum=0, maximum=100,
          note="% of the highest weekly volume held, where the way back starts"),
    field("ramp_max_pct", float, minimum=0, maximum=20),
    field("long_run_share_max", float, minimum=0, maximum=1),
    field("strength", dict, schema=_strength_schema("[rebuild.strength]")),
])

SORTS: dict[CycleKind, Schema] = {CycleKind.PREPARATION: PREPARATION,
                                  CycleKind.GENERAL: GENERAL, CycleKind.RECOVERY: RECOVERY,
                                  CycleKind.REBUILD: REBUILD}

def _week_check(data: dict) -> list[str]:
    pairs = data["qualities_by_runs"]
    runs, counts = [pair[0] for pair in pairs], [pair[1] for pair in pairs]
    if not all(isinstance(value, int) and not isinstance(value, bool) and value >= 0
               for value in (*runs, *counts)):
        return [f"qualities_by_runs {pairs}: [runs a week, qualities] integer pairs"]
    if runs != sorted(set(runs)) or counts != sorted(counts) or runs[0] != 1:
        return [f"qualities_by_runs {pairs}: from 1 run, runs rising, qualities never falling"]
    return []


WEEK = Schema("[week]", [
    field("qualities_by_runs", list, minimum=1, maximum=7,
          item=field("qualities", list, minimum=2, maximum=2),
          note="[runs a week, qualities] pairs: the qualities from each number of runs on"),
    field("domain_runs_min", int, minimum=1, maximum=7,
          note="under this many runs a week, the week is outside the method's domain"),
    field("short_jog_from_runs", int, minimum=2, maximum=7,
          note="from this many runs a week, one easy run is a short jog"),
    field("short_jog_minutes", int, minimum=10, maximum=60, note="how long the short jog is"),
    field("hard_apart_from_runs", int, minimum=1, maximum=7,
          note="from this many runs a week, the hard session goes as far before the long "
               "run as the days allow; under it, the long run is short enough to sit near"),
], check=_week_check)

def _pace_check(data: dict) -> list[str]:
    bounds = BAND_BOUNDS[IntensityRef.CRITICAL_SPEED]
    return (_curve_problems("threshold_pct_by_seconds", data["threshold_pct_by_seconds"], 2,
                            *bounds)
            + _curve_problems("by_duration_pct_by_seconds",
                              data["by_duration_pct_by_seconds"], 3, *bounds))


#: The domains a segment of a session type is rendered from by `[pace.domains]`: every one
#: but the one its duration renders and the sprint, run at a share of top speed.
TABLE_DOMAINS = tuple(domain for domain in PaceDomain
                      if domain not in (PaceDomain.BY_DURATION, PaceDomain.SPRINT))
DOMAINS = Schema("[pace.domains]", [
    field(str(domain), dict, schema=INTENSITY) for domain in TABLE_DOMAINS])

PACE = Schema("[pace]", [
    _curve("threshold_pct_by_seconds", 2,
           note="[repetition seconds, % of the band's speed] points, a straight line between "
                "two, held beyond: what a critical-speed band runs at by the repetition's "
                "length"),
    _curve("by_duration_pct_by_seconds", 3,
           note="[segment seconds, minimum %, maximum % of the critical speed] points, a "
                "straight line between two, held beyond: the band of a by_duration segment"),
    field("domains", dict, schema=DOMAINS,
          note="the intensity each effort domain of a segment is rendered from"),
], check=_pace_check)

DECLARATION = Schema(INSTANCE_NAME, [
    field("version", int),
    field("default_level", str, choices=tuple(GeneralLevel)),
    field("climb_m_per_effort_km", float, minimum=1, maximum=1000,
          note="the metres of climb a race's effort distance counts as one km, what a "
               "recovery is chosen by"),
    field("week", dict, schema=WEEK,
          note="what the number of runs a week the athlete holds makes of the week"),
    field("pace", dict, schema=PACE,
          note="how a band moves with the length of what is run at it"),
    field("long_run_format", list, minimum=1, maximum=20,
          item=field("long_run_format", dict, schema=LONG_RUN_FORMAT),
          note="the long run's formats a phase takes in turn"),
    *(field(str(kind), list, minimum=1, maximum=1 if kind == CycleKind.REBUILD else 20,
            item=field(str(kind), dict, schema=schema)) for kind, schema in SORTS.items()),
])


# ------------------------------------------------------------------ the objects


@dataclass(frozen=True)
class Range:
    low: float
    high: float

    @classmethod
    def of(cls, values: Sequence[float]) -> Range:
        return cls(float(values[0]), float(values[1]))


@dataclass(frozen=True)
class Intensity:
    ref: IntensityRef
    #: % of the reference's speed, the 1-10 scale for rpe, zones for hr_zone.
    band: Range


Points = tuple[tuple[float, float], ...]


def along(points: Points, x: float) -> float:
    """The value of a curve at `x`: a straight line between two points, held beyond the
    first and the last."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


@dataclass(frozen=True)
class PaceTables:
    """How a band moves with the length of what is run at it: the longer, the slower."""

    #: (repetition seconds, % of the band's speed): a critical-speed band holds for the
    #: repetition at 100 %.
    threshold_pct_by_seconds: Points
    #: (segment seconds, minimum % of the critical speed), and the maximum.
    by_duration_low: Points
    by_duration_high: Points
    #: The intensity each domain of `TABLE_DOMAINS` is rendered from.
    domains: tuple[tuple[PaceDomain, Intensity], ...] = ()

    def threshold_pct(self, seconds: float) -> float:
        """The % of a critical-speed band's speed a repetition of `seconds` runs at."""
        return along(self.threshold_pct_by_seconds, seconds)

    def by_duration(self, seconds: float) -> Range:
        """The band, in % of the critical speed, of a segment run by its duration."""
        return Range(along(self.by_duration_low, seconds),
                     along(self.by_duration_high, seconds))

    def domain(self, found: PaceDomain) -> Intensity | None:
        """The intensity a segment of the domain is rendered from; None for a domain its
        duration renders or for the sprint."""
        return next((value for name, value in self.domains if name == found), None)


#: The days of a week, the most runs it may hold.
WEEK_DAYS = 7


@dataclass(frozen=True)
class WeekRule:
    """What the number of runs a week makes of the week: its quality sessions, and the
    runs under which it is outside the method's domain."""

    qualities_by_runs: tuple[tuple[int, int], ...] = ((1, 0), (2, 1), (5, 2))
    domain_runs_min: int = 3
    #: From this many runs a week, one easy run is a short jog of `short_jog_minutes`.
    short_jog_from_runs: int = WEEK_DAYS
    short_jog_minutes: int = 25
    #: From this many runs a week, the hard session goes as far before the long run as
    #: the days allow.
    hard_apart_from_runs: int = 4

    def short_jog_km(self, runs: int | None, easy_pace_s: float | None) -> float | None:
        """The short jog a week of `runs` runs adds, in km at the easy pace; None: none."""
        if runs is None or runs < self.short_jog_from_runs or not easy_pace_s:
            return None
        return round(self.short_jog_minutes * 60 / easy_pace_s, 1)

    def qualities(self, runs: int | None) -> int:
        """The quality sessions of a week of `runs` runs; None: every day."""
        held = WEEK_DAYS if runs is None else runs
        return max((count for start, count in self.qualities_by_runs if held >= start),
                   default=0)


@dataclass(frozen=True)
class Serve:
    """An intent a slot may serve, with the band its key session runs in."""

    intent: SessionIntent
    intensity: Intensity


@dataclass(frozen=True)
class KeySlot:
    """A quality slot of a phase: its role in the week and the intents it tries, in
    order; the first a type of the catalogue serves holds it."""

    role: SlotRole
    serve: tuple[Serve, ...]
    #: The heavy sessions the slot serves over the preparation, and the fewest days
    #: between two; None: no quota.
    heavy_max: int | None = None
    heavy_spacing_days: int | None = None
    #: From `turns_from_runs` runs a week, the intent tried first, week after week in
    #: turn; under it, or without turns, the order of `serve`.
    turns: tuple[SessionIntent, ...] = ()
    turns_from_runs: int | None = None

    def order(self, runs: int | None, turn: int) -> tuple[Serve, ...]:
        """The intents tried in a week of `runs` runs, the slot's `turn`-th: its turn's
        intent first when it takes turns, then the others in their order."""
        if not self.turns or self.turns_from_runs is None or runs is None \
                or runs < self.turns_from_runs:
            return self.serve
        first = self.turns[turn % len(self.turns)]
        return (*(serve for serve in self.serve if serve.intent == first),
                *(serve for serve in self.serve if serve.intent != first))


@dataclass(frozen=True)
class Portion:
    """The part of a long run at its end run at an effort: its domain, the intensity it
    renders from, the share of the long run it takes from the phase's first week to its
    last, and whether it rises from the easy pace to that intensity."""

    domain: PaceDomain
    intensity: Intensity
    share: Range
    rising: bool = False


@dataclass(frozen=True)
class LongRunFormat:
    slug: str
    #: None: an easy long run.
    portion: Portion | None = None


@dataclass(frozen=True)
class LongRuns:
    """The formats a phase's long runs take, week after week in turn."""

    turns: tuple[LongRunFormat, ...]
    #: The turns start once the long run reaches its ceiling, the cap its runs a week give
    #: it or its phase's share of the volume, whichever holds it first; easy before.
    from_cap: bool = False

    def format_for(self, turn: int, capped: bool) -> LongRunFormat | None:
        """The format of the `turn`-th week's long run; None for an easy one."""
        if self.from_cap and not capped:
            return None
        return self.turns[turn % len(self.turns)]


@dataclass(frozen=True)
class StrengthPlan:
    """The strength of a week: its sessions, their dose, the exercises left out by trait,
    the dose of a deload week, and how close to the race the last session may go."""

    sessions: int
    dose: StrengthDose
    drop_traits: tuple[StrengthTrait, ...] = ()
    deload_dose: StrengthDose | None = None
    last_days_before_race: int | None = None


#: The strength of a template written before it was declared: none planned.
NO_STRENGTH = StrengthPlan(0, StrengthDose.FULL)


@dataclass(frozen=True)
class Phase:
    name: PlanPhase
    #: The phase's length; the taper's is the template's `taper_weeks`.
    weeks: Range
    slots: tuple[KeySlot, ...] = ()
    long_runs: LongRuns | None = None
    #: The largest share of a week's volume its long run takes; None in the taper, whose
    #: long run follows its cut.
    long_run_share_max: float | None = None
    #: What climbs in the phase; None in the taper, where nothing does.
    climbs: Climbs | None = None
    strength: StrengthPlan = NO_STRENGTH


@dataclass(frozen=True)
class Deload:
    mode: DeloadMode
    every_weeks: Range | None = None
    days: Range | None = None
    cut_pct: int | None = None
    spacing_days: int | None = None


@dataclass(frozen=True)
class Preparation:
    slug: str
    terrain: RaceTerrain | None
    distance_km_max: float
    taper_weeks: int
    taper_cut_pct: Range
    deload: Deload
    phases: tuple[Phase, ...]
    window_weeks: Range
    min_held_km: float
    peak_pct_of_held: float
    long_run_km_max: float
    #: (runs a week, minutes): the longest long run from each number of runs on.
    long_run_minutes_by_runs: tuple[tuple[int, int], ...] = ()
    week: WeekRule = WeekRule()
    #: (weeks before the race, % of the goal speed) a goal-pace band runs at; empty: 100.
    goal_pace_pct_by_weeks: Points = ()

    def goal_pace_pct(self, days_to_race: int) -> float:
        """The % of the goal speed a goal-pace band runs at, `days_to_race` before it."""
        if not self.goal_pace_pct_by_weeks:
            return 100.0
        return along(self.goal_pace_pct_by_weeks, days_to_race / WEEK_DAYS)

    def phase(self, name: PlanPhase) -> Phase | None:
        return next((phase for phase in self.phases if phase.name == name), None)

    def serves(self, distance_km: float, terrain: RaceTerrain) -> bool:
        return distance_km <= self.distance_km_max and self.terrain in (None, terrain)


@dataclass(frozen=True)
class General:
    level: GeneralLevel
    deload: Deload
    block_weeks: int
    volume_pct: Range
    band_from_km: float
    long_run_share_max: float
    min_held_km: float
    slots: tuple[KeySlot, ...] = ()
    ramp_max_pct: float | None = None
    long_run_minutes_by_runs: tuple[tuple[int, int], ...] = ()
    week: WeekRule = WeekRule()
    long_runs: LongRuns | None = None
    #: The slots' levels never climb within the block.
    levels_hold: bool = False
    strength: StrengthPlan = NO_STRENGTH


@dataclass(frozen=True)
class Recovery:
    #: The effort distance of the race it follows, in km.
    distance_km: float
    #: The weeks planned, and the longest it is lengthened to.
    weeks: Range
    #: The fewest weeks it lasts when the athlete's signals are clean.
    early_weeks: int
    volume_pct: Range
    #: The longest run of a week, in minutes at the easy pace.
    run_minutes_max: float
    long_run_share_max: float
    #: The strength of each week after the race; the last one holds after it.
    strength: tuple[StrengthPlan, ...] = (NO_STRENGTH,)

    def strength_of(self, index: int) -> StrengthPlan:
        """The strength of the `index`-th week after the race, from 0."""
        return self.strength[min(index, len(self.strength) - 1)]

    @property
    def slug(self) -> str:
        """What a recovery trame names its template by."""
        return f"recovery-{self.distance_km:g}"


@dataclass(frozen=True)
class Rebuild:
    floor_pct: float
    ramp_max_pct: float
    long_run_share_max: float
    strength: StrengthPlan = NO_STRENGTH


@dataclass(frozen=True)
class CycleTemplates:
    preparation: tuple[Preparation, ...]
    general: tuple[General, ...]
    recovery: tuple[Recovery, ...]
    rebuild: Rebuild
    default_level: GeneralLevel
    pace: PaceTables
    week: WeekRule = WeekRule()
    climb_m_per_effort_km: float = 100.0

    def preparation_for(self, distance_km: float, terrain: RaceTerrain) -> Preparation | None:
        """The first preparation template that serves the race, in declaration order."""
        return next((template for template in self.preparation
                     if template.serves(distance_km, terrain)), None)

    def recovery_after(self, distance_km: float, climb_m: float | None = None) -> Recovery | None:
        """The recovery of a race by its effort distance, its km and one more for each
        `climb_m_per_effort_km` metres of climb: between the two anchors around it, each
        value on the straight line between theirs, the weeks rounded and the strength of
        the shorter one; the nearest anchor's beyond the first or the last."""
        anchors = sorted(self.recovery, key=lambda anchor: anchor.distance_km)
        if not anchors:
            return None
        effort = round(distance_km + (climb_m or 0) / self.climb_m_per_effort_km, 1)
        below = [anchor for anchor in anchors if anchor.distance_km <= effort]
        above = [anchor for anchor in anchors if anchor.distance_km > effort]
        if not below or not above:
            return replace(below[-1] if below else above[0], distance_km=effort)
        short, long = below[-1], above[0]
        share = (effort - short.distance_km) / (long.distance_km - short.distance_km)

        def line(low: float, high: float) -> float:
            return low + (high - low) * share

        planned = _whole(line(short.weeks.low, long.weeks.low))
        return Recovery(
            effort, Range(planned, max(planned, _whole(line(short.weeks.high, long.weeks.high)))),
            min(planned, _whole(line(short.early_weeks, long.early_weeks))),
            Range(line(short.volume_pct.low, long.volume_pct.low),
                  line(short.volume_pct.high, long.volume_pct.high)),
            line(short.run_minutes_max, long.run_minutes_max),
            line(short.long_run_share_max, long.long_run_share_max), short.strength)

    def general_at(self, level: GeneralLevel) -> General | None:
        return next((template for template in self.general if template.level == level), None)

    def preparation_named(self, slug: str) -> Preparation | None:
        """The preparation template a trame was generated from, by its slug."""
        return next((item for item in self.preparation if item.slug == slug), None)


def _intensity(data: dict) -> Intensity:
    return Intensity(IntensityRef(data["ref"]), Range.of(data["band"]))


def _slots(data: dict) -> tuple[KeySlot, ...]:
    return tuple(KeySlot(SlotRole(slot["role"]),
                         tuple(Serve(SessionIntent(serve["intent"]),
                                     _intensity(serve["intensity"]))
                               for serve in slot["serve"]),
                         slot.get("heavy_max"), slot.get("heavy_spacing_days"),
                         tuple(SessionIntent(intent) for intent in slot.get("turns") or ()),
                         slot.get("turns_from_runs"))
                 for slot in data.get("slot") or [])


def _strength(data: dict) -> StrengthPlan:
    deload = data.get("deload_dose")
    return StrengthPlan(data["sessions"], StrengthDose(data["dose"]),
                        tuple(StrengthTrait(trait) for trait in data.get("drop_traits") or ()),
                        StrengthDose(deload) if deload else None,
                        data.get("last_days_before_race"))


def _rebuild(data: dict) -> Rebuild:
    return Rebuild(float(data["floor_pct"]), float(data["ramp_max_pct"]),
                   float(data["long_run_share_max"]), _strength(data["strength"]))


def _caps(data: dict) -> tuple[tuple[int, int], ...]:
    return tuple((runs, minutes) for runs, minutes in data.get("long_run_minutes_by_runs") or ())


def _deload(data: dict) -> Deload:
    every, days = data.get("deload_every_weeks"), data.get("deload_days")
    return Deload(DeloadMode(data["deload_mode"]), Range.of(every) if every else None,
                  Range.of(days) if days else None, data.get("deload_cut_pct"),
                  data.get("deload_spacing_days"))


def _points(data: Sequence[Sequence[float]], column: int = 1) -> Points:
    return tuple((float(point[0]), float(point[column])) for point in data)


def _pace(data: dict) -> PaceTables:
    by_duration = data["by_duration_pct_by_seconds"]
    return PaceTables(_points(data["threshold_pct_by_seconds"]), _points(by_duration),
                      _points(by_duration, 2),
                      tuple((domain, _intensity(data["domains"][str(domain)]))
                            for domain in TABLE_DOMAINS))


def _week(data: dict) -> WeekRule:
    return WeekRule(tuple((runs, count) for runs, count in data["qualities_by_runs"]),
                    data["domain_runs_min"], data["short_jog_from_runs"],
                    data["short_jog_minutes"], data["hard_apart_from_runs"])


def _formats(data: list[dict], pace: PaceTables) -> dict[str, LongRunFormat]:
    found = {}
    for item in data:
        raw = item.get("portion")
        portion = None
        if raw is not None:
            domain = PaceDomain(raw["domain"])
            declared = pace.domain(domain)
            assert declared is not None, "every portion domain has its [pace.domains] entry"
            band = Range.of(raw["band"]) if raw.get("band") else declared.band
            portion = Portion(domain, Intensity(declared.ref, band), Range.of(raw["share"]),
                              bool(raw.get("rising")))
        found[item["slug"]] = LongRunFormat(item["slug"], portion)
    return found


def _long_runs(data: dict, formats: dict[str, LongRunFormat]) -> LongRuns | None:
    turns = data.get("long_run_turns")
    if not turns:
        return None
    return LongRuns(tuple(formats[slug] for slug in turns if slug in formats),
                    bool(data.get("long_run_from_cap")))


def _preparation(data: dict, week: WeekRule, formats: dict[str, LongRunFormat]) -> Preparation:
    phases = []
    for name in data["phases"]:
        raw, phase = data[name], PlanPhase(name)
        weeks = raw.get("weeks", [data["taper_weeks"], data["taper_weeks"]])
        share, climbs = raw.get("long_run_share_max"), raw.get("climbs")
        phases.append(Phase(phase, Range.of(weeks), _slots(raw), _long_runs(raw, formats),
                            None if share is None else float(share),
                            Climbs(climbs) if climbs else None, _strength(raw["strength"])))
    terrain = data.get("terrain")
    return Preparation(data["slug"], RaceTerrain(terrain) if terrain else None,
                       float(data["distance_km_max"]), data["taper_weeks"],
                       Range.of(data["taper_cut_pct"]), _deload(data), tuple(phases),
                       Range.of(data["window_weeks"]), float(data["min_held_km"]),
                       float(data["peak_pct_of_held"]), float(data["long_run_km_max"]),
                       _caps(data), week, _points(data.get("goal_pace_pct_by_weeks") or ()))


def _general(data: dict, week: WeekRule, formats: dict[str, LongRunFormat]) -> General:
    ramp = data.get("ramp_max_pct")
    return General(GeneralLevel(data["level"]), _deload(data), data["block_weeks"],
                   Range.of(data["volume_pct"]), float(data["band_from_km"]),
                   float(data["long_run_share_max"]), float(data["min_held_km"]),
                   _slots(data), None if ramp is None else float(ramp), _caps(data), week,
                   _long_runs(data, formats), bool(data.get("levels_hold")),
                   _strength(data["strength"]))


def _turn_problems(payload: dict, formats: dict[str, LongRunFormat]) -> list[str]:
    """Every long run turn names a declared format."""
    problems = []
    for template in payload[CycleKind.PREPARATION]:
        for name in template["phases"]:
            problems += [f"{template['slug']}.{name}: long run format {slug} is not declared"
                         for slug in template[name].get("long_run_turns") or ()
                         if slug not in formats]
    for template in payload[CycleKind.GENERAL]:
        problems += [f"general {template['level']}: long run format {slug} is not declared"
                     for slug in template.get("long_run_turns") or () if slug not in formats]
    return problems


def _doubled(values: Sequence[object]) -> list[str]:
    return sorted({str(value) for value in values if values.count(value) > 1})


def parse(text: str, source: Path) -> CycleTemplates:
    """The templates of a declaration. Every problem is reported at once."""
    try:
        payload = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise TemplateError(f"{source} unreadable: {exc}") from None
    if payload.get("version") != VERSION:
        raise TemplateError(f"{source}: version {payload.get('version')}; this engine reads "
                            f"version {VERSION} of the cycle templates: rewrite the file in "
                            f"version {VERSION}")
    try:
        DECLARATION.validate(payload, str(source))
    except SchemaError as exc:
        raise TemplateError(str(exc)) from None
    week = _week(payload["week"])
    pace = _pace(payload["pace"])
    formats = _formats(payload["long_run_format"], pace)
    found = CycleTemplates(
        tuple(_preparation(item, week, formats) for item in payload[CycleKind.PREPARATION]),
        tuple(_general(item, week, formats) for item in payload[CycleKind.GENERAL]),
        tuple(Recovery(float(item["distance_km"]), Range.of(item["weeks"]),
                       int(item["early_weeks"]), Range.of(item["volume_pct"]),
                       float(item["run_minutes_max"]), float(item["long_run_share_max"]),
                       tuple(_strength(week) for week in item["strength"]))
              for item in payload[CycleKind.RECOVERY]),
        _rebuild(payload[CycleKind.REBUILD][0]),
        GeneralLevel(payload["default_level"]), pace, week,
        float(payload["climb_m_per_effort_km"]))
    problems = _turn_problems(payload, formats)
    if doubled := _doubled([item["slug"] for item in payload["long_run_format"]]):
        problems.append(f"duplicate long run format: {', '.join(doubled)}")
    if doubled := _doubled([template.slug for template in found.preparation]):
        problems.append(f"duplicate preparation template: {', '.join(doubled)}")
    if doubled := _doubled([template.level for template in found.general]):
        problems.append(f"one general template per level: {', '.join(doubled)} twice")
    if doubled := _doubled([template.distance_km for template in found.recovery]):
        problems.append(f"two recovery anchors at {', '.join(doubled)} km")
    if found.general_at(found.default_level) is None:
        problems.append(f"default_level {found.default_level} has no general template")
    if problems:
        raise TemplateError("\n  - ".join([f"{source}:", *problems]))
    return found


def _whole(weeks: float) -> int:
    """Weeks rounded half up: a recovery halfway between two lengths takes the longer."""
    return math.floor(weeks + 0.5)


@lru_cache(maxsize=8)
def _read(path: Path, modified_ns: int) -> CycleTemplates:
    """A declaration read once while its file is unchanged."""
    return parse(path.read_text(encoding="utf-8"), path)


def _cached(path: Path) -> CycleTemplates:
    return _read(path, path.stat().st_mtime_ns)


def load_instance(vault: Path) -> CycleTemplates | None:
    """The instance's cycle templates, or None when it declares none."""
    path = vault / INSTANCE_NAME
    return _cached(path) if path.is_file() else None


def load(vault: Path) -> CycleTemplates:
    """The instance's cycle templates when it declares them, else the engine's."""
    return load_instance(vault) or _cached(DEFAULT)
