"""Whether a preparation's version still holds: its hypotheses against the real state.

A preparation is generated once from frozen inputs (`plan_generator.Inputs` and its goal)
and holds as long as the rest of its trame stays reachable by the rules it was generated
with. There is no tolerance in percent: a hypothesis falls when what is left of the trame
can no longer be reached from where the athlete stands.

- Volume held: the highest volume planned on the build weeks ahead is reached, by the
  last of them that plans it, from what a closed week ran, climbing at most
  `ramp_max_pct` a build week that is not a deload. Each
  of the last two closed weeks of the version is read alone, the weeks planned low left
  out as the generator's start leaves them; the hypothesis falls only when both fall
  short, so one poor week never does (a mean over several weeks would carry it for as
  many). Once no build week is left, nothing is checked.
- Long run held: the same reading for the trame's longest long run, from the longest
  run of each of those weeks, climbing at most `long_step_max_pct` a build week.
- Lineage position: each intent reaches the level of its last key session before the
  taper, one level per exposure left outside the deloads, from the level its lineage
  allows next: the levels behind fall when there are more of them than exposures after
  the next. A key session of a version generated from doses has no level and is not
  read.
- First times: the race's first times not done yet still find room on the build weeks
  left outside the deloads, `transitions_max` a week (rule n8). A first time missed
  slides to the next week that can hold it (`cycles.firsts_due`): only no room left
  falls.
- Availability: the minutes the habits leave for a week changed, and a week ahead no
  longer fits them at the frozen easy pace, or a peak the time capped could now climb.
- Runs a week: the runs a week the trame is shaped on changed, declared by the athlete or
  left open by the habits; they shape every week of the trame (`cycle_templates.WeekRule`).
  The days stated for one week are the draft's, never a hypothesis.
- Goal: the race's day, distance, terrain or first times changed.
- Plan generation: the engine that wrote the version is older than the one running
  (`plan_generator.PLAN_GENERATION`), and a build week outside the deloads is left after
  the current week, which a new version, starting the week after, could still change.
- Goal time, calibration: changed, they render the paces again; the trame holds.

A fallen volume, long run, lineage, first time, availability, runs a week, goal or plan
generation calls for a new version (`replan`), which the athlete takes or leaves; a goal
time or a calibration alone, for its paces rendered again (`recalibrate`); nothing fallen,
the week's draft adapts within the bounds (`local`).

Only preparations are checked: the general preparation is generated again from the real
state, by the engine running, at the end of each block, a recovery is low by design, and
a rebuild ends by its own condition (`redline.model.cycle_transitions`). The same arguments give the same review: it
reads neither the store nor the clock.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from . import iso_week
from .plan_generator import BUILD_PHASES, Goal, Trame, TrameRisk, Week
from .vocabulary import CycleKind, HypothesisKind, HypothesisOutcome, KeyRole, PlanPhase

#: The fallen hypotheses that call for a new version.
REPLANNING = frozenset({HypothesisKind.VOLUME_HELD, HypothesisKind.LONG_RUN_HELD,
                        HypothesisKind.LINEAGE_POSITION, HypothesisKind.FIRSTS,
                        HypothesisKind.AVAILABILITY, HypothesisKind.RUNS_PER_WEEK,
                        HypothesisKind.GOAL, HypothesisKind.PLAN_GENERATION})
#: A trame's volumes are rounded to 0.1 km: a reach within half of it reaches.
ROUNDING_KM = 0.05
#: The closed weeks a fallen volume persists over.
VOLUME_READINGS = 2
#: What the key of a plan review starts with, for fallen hypotheses as for a goal's window.
REVIEW_PREFIX = "plan-review:"


@dataclass(frozen=True)
class ClosedWeek:
    """A closed week as run: its running volume and its longest run."""

    label: str
    km: float
    long_km: float


@dataclass(frozen=True)
class Observed:
    """The real state a version is checked against, read on `today`."""

    today: dt.date
    #: The closed weeks not planned low, newest first.
    weeks: tuple[ClosedWeek, ...]
    #: The level each run lineage allows next, by the intent it follows.
    lineages: tuple[tuple[str, int], ...]
    #: The minutes the habits leave for the week after `today`; None: no limit.
    minutes_per_week: int | None
    #: The day of the calibration in force, None without one.
    calibration_on: dt.date | None
    #: The version's race as it stands, None when it is gone or its goal undeclared.
    goal: Goal | None
    #: The transition kinds already run.
    firsts_done: frozenset[str] = frozenset()
    #: The runs a week a trame would be shaped on, for the week after `today`; None: not
    #: read.
    runs_per_week: int | None = None
    #: The generation of the plan engine running; None: not read.
    generation: int | None = None


@dataclass(frozen=True)
class Fallen:
    """A hypothesis that no longer holds, with what was found against what it needs."""

    kind: HypothesisKind
    value: float | None = None
    reference: float | None = None
    #: The intent of a lineage.
    workout: str = ""
    #: The goal's field that changed: `on`, `distance_km`, `terrain` or `firsts`.
    field: str = ""


@dataclass(frozen=True)
class Review:
    outcome: HypothesisOutcome
    fallen: tuple[Fallen, ...] = ()

    @property
    def replanning(self) -> tuple[HypothesisKind, ...]:
        """The fallen kinds that call for a new version, each once, in a stable order."""
        return tuple(sorted({found.kind for found in self.fallen if found.kind in REPLANNING}))


HOLDS = Review(HypothesisOutcome.LOCAL)


def review_key(version_id: uuid.UUID, review: Review) -> str | None:
    """The plan review a version's fallen hypotheses ask for: one per version and set of
    fallen kinds, so two causes found the same day ask for one review, and a set already
    reviewed is never asked again. A fallen plan generation names the engine's generation:
    a replan left untaken for one generation is asked again for the next."""
    kinds = review.replanning
    if not kinds:
        return None
    engine = {found.kind: found.value for found in review.fallen}.get(
        HypothesisKind.PLAN_GENERATION)
    named = [f"{kind}@{engine:g}" if kind == HypothesisKind.PLAN_GENERATION
             and engine is not None else str(kind) for kind in kinds]
    return f"{REVIEW_PREFIX}{version_id}:{'+'.join(named)}"


def _build(week: Week) -> bool:
    return week.phase in BUILD_PHASES and not week.deload


def _reach(trame: Trame, observed: Observed, kind: HypothesisKind,
           planned: Callable[[Week], float], ran: Callable[[ClosedWeek], float],
           step_pct: float) -> Fallen | None:
    """Whether the trame's highest planned figure ahead is still reached from what each
    of the last two closed weeks ran, climbing at most `step_pct` a build week."""
    current = iso_week.of(observed.today)
    builds = [week for week in trame.weeks if _build(week)]
    ahead = [week for week in builds if week.label >= current]
    if not ahead:
        return None
    peak = max(planned(week) for week in ahead)
    peak_week = [week.label for week in ahead if planned(week) == peak][-1]
    read = [week for week in observed.weeks
            if week.label < current and trame.week(week.label) is not None][:VOLUME_READINGS]
    if len(read) < VOLUME_READINGS:
        return None
    step = 1 + step_pct / 100
    reaches = []
    for closed in read:
        climbs = sum(1 for week in builds if closed.label < week.label <= peak_week)
        reach = ran(closed) * step ** climbs
        if reach >= peak - ROUNDING_KM:
            return None
        reaches.append(reach)
    return Fallen(kind, round(reaches[0], 1), peak)


def _volume(trame: Trame, observed: Observed) -> Fallen | None:
    return _reach(trame, observed, HypothesisKind.VOLUME_HELD, lambda week: week.volume_km,
                  lambda closed: closed.km, trame.hypotheses.ramp_max_pct)


def _long_run(trame: Trame, observed: Observed) -> Fallen | None:
    return _reach(trame, observed, HypothesisKind.LONG_RUN_HELD,
                  lambda week: week.long_run_km, lambda closed: closed.long_km,
                  trame.hypotheses.long_step_max_pct)


def _lineages(trame: Trame, observed: Observed) -> list[Fallen]:
    current = iso_week.of(observed.today)
    weeks = {week.label: week for week in trame.weeks}
    lineages = dict(observed.lineages)
    fallen = []
    for intent in sorted({str(key.intent) for key in trame.keys if key.level is not None}):
        planned = [key for key in trame.keys
                   if str(key.intent) == intent and key.level is not None
                   and weeks[key.week].phase != PlanPhase.TAPER]
        level = lineages.get(intent)
        if not planned or level is None or planned[-1].week < current:
            continue
        exposures = sum(1 for key in planned
                        if key.week >= current and not weeks[key.week].deload)
        behind = max((planned[-1].level or 0) - level, 0)
        if behind > max(exposures - 1, 0):
            fallen.append(Fallen(HypothesisKind.LINEAGE_POSITION, float(behind),
                                 float(max(exposures - 1, 0)), intent))
    return fallen


def _firsts(trame: Trame, observed: Observed) -> Fallen | None:
    pending = [key for key in trame.keys if key.role == KeyRole.FIRST
               and key.transition not in observed.firsts_done]
    if not pending:
        return None
    current = iso_week.of(observed.today)
    room = trame.hypotheses.transitions_max * sum(
        1 for week in trame.weeks if week.label >= current and _build(week))
    if len(pending) <= room:
        return None
    return Fallen(HypothesisKind.FIRSTS, float(len(pending)), float(room))


def _capacity_km(minutes: int | None, pace_s: float) -> float | None:
    return None if minutes is None else minutes * 60 / pace_s


def _runs(trame: Trame, observed: Observed) -> Fallen | None:
    """The runs a week the habits leave changed: the week the trame was shaped on no
    longer holds."""
    frozen, now = trame.hypotheses.runs(), observed.runs_per_week
    if frozen is None or now is None or now == frozen:
        return None
    return Fallen(HypothesisKind.RUNS_PER_WEEK, float(now), float(frozen))


def _availability(trame: Trame, observed: Observed) -> Fallen | None:
    inputs = trame.hypotheses
    if observed.minutes_per_week == inputs.minutes_per_week or not inputs.easy_pace_s:
        return None
    current = iso_week.of(observed.today)
    ahead = [week for week in trame.weeks if week.label >= current]
    capacity = _capacity_km(observed.minutes_per_week, inputs.easy_pace_s)
    bound = capacity is not None and any(week.volume_km > capacity + ROUNDING_KM
                                         for week in ahead)
    capped = next((risk.value for risk in trame.risks if risk.kind == TrameRisk.TIME_BOUND),
                  None)
    lifted = (capped is not None and any(_build(week) for week in ahead)
              and (capacity is None or capacity > capped + ROUNDING_KM))
    if not (bound or lifted):
        return None
    return Fallen(HypothesisKind.AVAILABILITY,
                  None if observed.minutes_per_week is None else float(observed.minutes_per_week),
                  None if inputs.minutes_per_week is None else float(inputs.minutes_per_week))


def _generation(trame: Trame, observed: Observed) -> Fallen | None:
    """The engine that wrote the version is older than the one running, and a week the new
    version would start after still builds."""
    engine = observed.generation
    if engine is None or trame.generation >= engine:
        return None
    current = iso_week.of(observed.today)
    if not any(_build(week) and week.label > current for week in trame.weeks):
        return None
    return Fallen(HypothesisKind.PLAN_GENERATION, float(engine), float(trame.generation))


def _goal(trame: Trame, observed: Observed) -> list[Fallen]:
    """The goal's changes. A goal frozen without its terrain was written before the
    terrain and the goal time were frozen: neither is compared."""
    frozen, now = trame.goal, observed.goal
    if frozen is None or now is None:
        return []
    fallen = [Fallen(HypothesisKind.GOAL, field=name)
              for name, changed in (("on", now.on != frozen.on),
                                    ("distance_km", now.distance_km != frozen.distance_km),
                                    ("terrain", frozen.terrain is not None
                                     and now.terrain != frozen.terrain),
                                    ("firsts", set(now.firsts) != set(frozen.firsts)))
              if changed]
    if frozen.terrain is not None and now.goal_time_s != frozen.goal_time_s:
        fallen.append(Fallen(HypothesisKind.GOAL_TIME,
                             None if now.goal_time_s is None else float(now.goal_time_s),
                             None if frozen.goal_time_s is None else float(frozen.goal_time_s)))
    return fallen


def check(trame: Trame, observed: Observed) -> Review:
    """The review of a version's trame against what is observed: what fell, and the one
    outcome it calls for."""
    if trame.kind != CycleKind.PREPARATION:
        return HOLDS
    fallen: list[Fallen] = []
    for found in (_volume(trame, observed), _long_run(trame, observed),
                  _firsts(trame, observed), _availability(trame, observed),
                  _runs(trame, observed), _generation(trame, observed)):
        if found is not None:
            fallen.append(found)
    fallen += _lineages(trame, observed)
    fallen += _goal(trame, observed)
    if observed.calibration_on != trame.hypotheses.calibration_on:
        fallen.append(Fallen(HypothesisKind.CALIBRATION))
    if any(found.kind in REPLANNING for found in fallen):
        outcome = HypothesisOutcome.REPLAN
    elif fallen:
        outcome = HypothesisOutcome.RECALIBRATE
    else:
        outcome = HypothesisOutcome.LOCAL
    return Review(outcome, tuple(fallen))
