"""The trame of a training cycle, generated whole from frozen inputs: the engine writes
every week once.

A trame lays out each week of a cycle: its phase, whether it is a deload, the volume and
the long run it may reach, its quality sessions, and its key sessions with their dose and
intensity. It is generated from arguments only, never the store or the clock: the same
inputs give the same trame, and a trame is never computed again. A new one comes from new
inputs, which the version that keeps it records (`Hypotheses`), or from a newer generation
of the engine (`PLAN_GENERATION`), which it records too.

A preparation is built backwards from the race, over its window: development, specific
block, taper (the weeks before the window are the general preparation):
- the phases take the template's lengths, the specific block the candidate's lever;
  short of weeks, development then the specific block shrink to their minimum, and below
  it the window is short, a risk;
- deloads come every `deload_every` weeks, counted backwards from the specific block so
  one precedes it, never the week before the taper; placed once, they never drift;
- the volume climbs from where the athlete stands to the proposed peak, at most
  `ramp_max_pct` a build week; a week that adds a quality session holds the volume, and a
  deload cuts the last build week by the template's cut; below the volume held before a
  recent race (`Inputs.return_km`), every build week of a phase that climbs the volume
  climbs it, the levels holding, until the ramp brings it back there;
- the proposed peak is the lowest of what the ramp reaches, what the athlete's available
  time holds at their easy pace, and the template's share of the highest volume held: a
  lower peak may be chosen, never a higher one; the time or the ramp holding it is a risk;
- the taper cuts progressively, from the bottom of its band to the top, so its mean drop
  stays within the band;
- the week follows the runs the athlete's habits leave open (`WeekRule`): its quality
  sessions, within the phase's slots, the hard one first, the second from the candidate's
  phase on; under the method's domain of runs, a risk; one reminder a week on an easy
  run (strides or short hills, at the bottom of their range), never a quality; the long
  run within the minutes its runs a week allow, where the template caps them;
- a phase climbs the volume (build weeks alternate between the volume and the levels) or
  the quality (the volume holds, every build week climbs the levels, and the long run a
  step towards its phase's share, the easy runs shortening around it);
- the long run takes its phase's formats once it reaches its ceiling: the cap its runs a
  week give it, or its phase's share of the proposed peak, whichever holds it first: a
  lower peak chosen never brings a portion sooner;
- a key session serves its slot's first intent a type serves, at its level: what
  progresses is the intent's level, never a session (`redline.model.session_types`). The
  level starts where the intent's lineage stands, else at 0, belongs to the intent across
  the phases and slots, and climbs one step per exposure in a week that climbs the
  levels, never in a deload, in a week whose volume rises or adds a quality session, and
  never past the catalogue's top; each taper week serves one level less than the week
  before; up to the runs of one quality, a week whose long run carries a segment serves
  its hard session a level lower (the active long run is half a quality);
- a slot serves the eligible type (`eligible`) served least recently, the catalogue's
  order between equals, a heavy one only on the weeks its quota and spacing leave, the
  last of its phase outside the deloads (`heavy_weeks`); its size is the
  type's at the level (`size_at`), its dose the size rendered; a type the athlete has not
  run yet is served one level below (rule n8), the intent's level going on unchanged; a
  week no type is eligible for carries no key session there, a risk; a type the
  catalogue declares flagship is a flagship session;
- a test opens the window when the calibration is missing, provisional or stale;
- no week carries more quality sessions than the rulebook allows (rule n1);
- each first time the race requires (`Goal.firsts`) is a key session of its own, on the
  earliest build week that changes nothing else (neither the first build week nor one
  adding a quality session, never a deload), at most `transitions_max` a week (rule n8):
  it rides on that week's long run; a first time no week can hold is a risk.

The general preparation is a block of `block_weeks` within its level's volume band, its
slots served as a preparation's, the levels climbing each week whose volume does not
rise, unless the level holds them (`levels_hold`); its deloads are triggered by signals, outside the trame. A recovery
comes back within its band after a race; a rebuild climbs from its floor to the volume
held.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from . import iso_week, session_kinds, session_types
from .cycle_templates import (
    WEEK_DAYS,
    General,
    Intensity,
    KeySlot,
    LongRuns,
    Preparation,
    Range,
    Rebuild,
    Recovery,
    StrengthPlan,
    WeekRule,
)
from .progression import Dose
from .session_types import Serving, SessionTypes
from .vocabulary import (
    Climbs,
    CycleKind,
    FatigueClass,
    KeyRole,
    PaceDomain,
    PlanPhase,
    RaceTerrain,
    SessionIntent,
    SlotRole,
    StrengthDose,
    StrengthTrait,
)

#: A trame's figures are rounded to 0.1 km.
ROUND_KM = 1
#: A long run within this of its ceiling has reached it.
EPSILON_KM = 0.05
#: The phases whose weeks build.
BUILD_PHASES = (PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC)
#: The longest rebuild a trame lays out, in weeks.
REBUILD_WEEKS_MAX = 16
#: The generation of this engine. Declared, never inferred: a change that alters the trame
#: generated from the same inputs, template and catalogue bumps it and writes its line in
#: `redline.coach.fr.cycle.GENERATIONS`. A preparation written by an older generation asks
#: for a replan (`redline.model.hypotheses`).
PLAN_GENERATION = 10
#: The oldest generation whose weeks the engine still holds to: key sessions served from
#: session types (generation 1). A version written before it is written anew by the
#: planner's next pass (`redline.analysis.cycle_choice.regenerated`), and so is a recovery
#: or a rebuild written before `PLAN_GENERATION`: the athlete chose neither.
OLDEST_GENERATION = 1
#: The Monday a slot's turns count weeks from.
TURNS_FROM = dt.date(2001, 1, 1)


class TrameRisk(StrEnum):
    """What a trame asks that deserves to be read before it is taken."""

    #: Fewer weeks before the race than the phases' minimum.
    WINDOW_SHORT = "window_short"
    #: The specific block is shorter than the candidate's lever.
    SPECIFIC_SHORT = "specific_short"
    #: The athlete's available time caps the peak below what the ramp would reach.
    TIME_BOUND = "time_bound"
    #: The ramp over the development's volume weeks caps the peak below the template's
    #: share of the volume held: a higher start would let it climb further.
    RAMP_BOUND = "ramp_bound"
    #: No session type of the catalogue is eligible for a key session's week.
    NO_SESSION_TYPE = "no_session_type"
    #: A first time the race requires finds no build week to hold it.
    FIRST_UNPLACED = "first_unplaced"
    #: The highest volume held is under the template's domain.
    BELOW_DOMAIN = "below_domain"
    #: Fewer runs a week than the method's domain (`WeekRule.domain_runs_min`).
    FEW_RUNS = "few_runs"
    #: More runs a week declared than the days the habits leave open: the week holds the
    #: days.
    RUNS_ABOVE_DAYS = "runs_above_days"


@dataclass(frozen=True)
class Risk:
    kind: TrameRisk
    value: float
    reference: float
    #: The key session's workout and phase, for a risk of one key session.
    workout: str = ""
    phase: PlanPhase | None = None
    #: The intent of the key session; empty for a risk of the trame as a whole.
    intent: str = ""


@dataclass(frozen=True)
class Levers:
    """What varies between a preparation's candidates."""

    specific_weeks: int
    deload_every: int
    #: The phase from which a week may carry its second quality session.
    second_quality: PlanPhase
    #: A peak chosen under the proposed one; None: the proposed peak.
    peak_km: float | None = None


@dataclass(frozen=True)
class Inputs:
    """Everything a trame is generated from, frozen with the version that keeps it."""

    #: The first week of the cycle.
    origin: str
    #: The weekly volume and the longest run the athlete starts from.
    start_km: float
    start_long_km: float
    #: The highest weekly volume the athlete held.
    held_km: float
    #: How fast the volume and the long run may climb from one build week to the next.
    ramp_max_pct: float
    long_step_max_pct: float
    #: Minutes the athlete may run in a week; None when a day sets no limit.
    minutes_per_week: int | None = None
    #: The athlete's easy pace, in seconds per kilometre; None without easy runs.
    easy_pace_s: float | None = None
    #: The calibration in force is measured and recent: no test opens the cycle.
    calibrated: bool = False
    #: The day of the calibration in force, None without one.
    calibration_on: dt.date | None = None
    #: The level each run lineage stands at, by the intent it follows.
    lineages: tuple[tuple[str, int], ...] = ()
    #: The most quality sessions a week the rulebook allows (rule n1); None: the template's.
    qualities_max: int | None = None
    #: The most transitions a week the rulebook allows (rule n8).
    transitions_max: int = 1
    #: The session types the athlete has run: a type not among them is new (rule n8).
    types_run: tuple[str, ...] = ()
    #: The runs a week the athlete declares, else the days their habits leave open;
    #: None: every day.
    runs_per_week: int | None = None
    #: The days a week the habits leave open to a run; None: not read.
    days_open: int | None = None
    #: The mean weekly volume of the training weeks before a recent race, above the start:
    #: the level a preparation climbs back to; None when no race is recent.
    return_km: float | None = None

    def lineage(self, intent: str) -> int | None:
        return dict(self.lineages).get(intent)

    def runs(self) -> int | None:
        """The runs a week the trame is shaped on: never more than the days open."""
        if self.runs_per_week is None or self.days_open is None:
            return self.runs_per_week
        return min(self.runs_per_week, self.days_open)


@dataclass(frozen=True)
class Goal:
    """The race a preparation is for. Its terrain and goal time shape no week: they are
    frozen with the version for its hypotheses (`redline.model.hypotheses`). A terrain is
    None in a version written before it was frozen."""

    on: dt.date
    distance_km: float
    terrain: RaceTerrain | None = None
    goal_time_s: int | None = None
    #: The transition kinds the race requires a first time of before the taper.
    firsts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Segment:
    """The part of a long run at its end run at an effort: its kilometres, the intensity
    it renders from, its domain, and whether it rises from the easy pace to it."""

    km: float
    intensity: Intensity
    domain: PaceDomain | None = None
    rising: bool = False


@dataclass(frozen=True)
class StrengthWeek:
    """The strength of a week of the trame: its sessions, their dose, the exercises left
    out by trait, and how close to the race the last session may go. Which routine and
    which day are the week's draft's (`redline.analysis.weekly_draft`)."""

    sessions: int
    dose: StrengthDose
    drop_traits: tuple[StrengthTrait, ...] = ()
    last_days_before_race: int | None = None


def strength_week(plan: StrengthPlan, deload: bool = False) -> StrengthWeek:
    """The strength a template's plan gives a week, at its deload dose in a deload week."""
    dose = plan.deload_dose if deload and plan.deload_dose is not None else plan.dose
    return StrengthWeek(plan.sessions, dose, plan.drop_traits, plan.last_days_before_race)


@dataclass(frozen=True)
class Week:
    label: str
    phase: PlanPhase
    deload: bool
    volume_km: float
    #: The long run the week may reach; 0 in race week.
    long_run_km: float
    qualities: int
    segment: Segment | None = None
    #: None in a version generated before the trame said it.
    strength: StrengthWeek | None = None
    #: The longest run of a recovery week, in km at the easy pace; None in any other week,
    #: or without an easy pace.
    run_km_max: float | None = None


@dataclass(frozen=True)
class Key:
    """A key session of the trame, in its week: a session type served at its intent's
    level, the dose its size gives for a type of one repeated segment, else its blocks
    expanded at its size. A test or a first time serves no type."""

    week: str
    position: int
    workout: str
    role: KeyRole
    #: None for a test or a first time, whose protocol is their own.
    dose: Dose | None = None
    intensity: Intensity | None = None
    #: The transition kind a first time stands for.
    transition: str | None = None
    intent: SessionIntent | None = None
    session_type: str | None = None
    level: int | None = None
    size: int | None = None
    #: What the key session is to its week: its hard quality, its easier threshold, or
    #: the reminder an easy run carries; None for a test, a first time or a version
    #: generated before the roles.
    slot_role: SlotRole | None = None
    #: The type's blocks at its size when no dose carries them: a type of several
    #: segments, of metres, of floated recoveries, or a fixed form.
    blocks: tuple[session_types.Block, ...] | None = None


@dataclass(frozen=True)
class Trame:
    kind: CycleKind
    #: The template's slug, or the general level.
    template: str
    candidate: str
    weeks: tuple[Week, ...]
    keys: tuple[Key, ...]
    risks: tuple[Risk, ...]
    #: The inputs the trame holds as long as they do.
    hypotheses: Inputs
    levers: Levers | None = None
    goal: Goal | None = None
    #: The engine's generation that wrote the trame; 0 for a version written before it
    #: was frozen.
    generation: int = 0

    def week(self, label: str) -> Week | None:
        return next((week for week in self.weeks if week.label == label), None)


def _km(value: float) -> float:
    return round(value, ROUND_KM)


def _labels(origin: str, count: int) -> list[str]:
    return [iso_week.shift(origin, offset) for offset in range(count)]


# ------------------------------------------------------------------ doses


def work(dose: Dose) -> float:
    return (dose.get("reps") or 1) * (dose.get("rep_seconds") or 0)


# ------------------------------------------------------------------ preparation


def window_weeks(template: Preparation, levers: Levers, count: int) -> tuple[list[PlanPhase],
                                                                             list[Risk]]:
    """The phase of each week of a window of `count` weeks, the taper last."""
    taper = min(template.taper_weeks, count)
    development_spec = template.phase(PlanPhase.DEVELOPMENT)
    specific_spec = template.phase(PlanPhase.SPECIFIC)
    spec_low = int(specific_spec.weeks.low) if specific_spec else 0
    spec_high = int(specific_spec.weeks.high) if specific_spec else 0
    dev_low = int(development_spec.weeks.low) if development_spec else 0
    dev_high = int(development_spec.weeks.high) if development_spec else 0
    left = count - taper
    wanted = min(max(levers.specific_weeks, spec_low), spec_high)
    specific = min(wanted, left)
    development = min(dev_high, left - specific)
    if development < dev_low and specific > spec_low:
        moved = min(dev_low - development, specific - spec_low)
        specific -= moved
        development += moved
    risks = []
    if count < taper + dev_low + spec_low:
        risks.append(Risk(TrameRisk.WINDOW_SHORT, float(count),
                          float(template.taper_weeks + dev_low + spec_low)))
    if specific < wanted:
        risks.append(Risk(TrameRisk.SPECIFIC_SHORT, float(specific), float(wanted)))
    phases = ([PlanPhase.DEVELOPMENT] * development + [PlanPhase.SPECIFIC] * specific
              + [PlanPhase.TAPER] * taper)
    return phases, risks


def _deloads(phases: Sequence[PlanPhase], every: int) -> set[int]:
    builds = [index for index, phase in enumerate(phases) if phase in BUILD_PHASES]
    if not builds:
        return set()
    first, last = builds[0], builds[-1]
    specific = next((index for index, phase in enumerate(phases)
                     if phase == PlanPhase.SPECIFIC), last + 1)
    found = set()
    index = specific - 1
    while index >= first + every - 1:
        found.add(index)
        index -= every
    index = specific - 1 + every
    while index < last:
        found.add(index)
        index += every
    return found


def _peak(template: Preparation, inputs: Inputs, builds: int) -> tuple[float, list[Risk]]:
    """The proposed peak: the lowest of the ramp's reach, the time cap and the template's
    share of the volume held."""
    reach = inputs.start_km * (1 + inputs.ramp_max_pct / 100) ** builds
    held = template.peak_pct_of_held / 100 * max(inputs.held_km, inputs.start_km)
    risks = []
    peak = min(reach, held)
    time = (inputs.minutes_per_week * 60 / inputs.easy_pace_s
            if inputs.minutes_per_week is not None and inputs.easy_pace_s else None)
    if time is not None and time < peak:
        risks.append(Risk(TrameRisk.TIME_BOUND, _km(time), _km(peak)))
        peak = time
    elif _km(reach) < _km(held) and reach > inputs.start_km:
        risks.append(Risk(TrameRisk.RAMP_BOUND, _km(reach), _km(held)))
    return max(peak, inputs.start_km), risks


def _taper_cuts(template: Preparation) -> list[float]:
    """Each taper week's cut, from the bottom of the band to its top."""
    low, high, weeks = template.taper_cut_pct.low, template.taper_cut_pct.high, \
        template.taper_weeks
    if weeks == 1:
        return [(low + high) / 2 / 100]
    return [(low + (high - low) * index / (weeks - 1)) / 100 for index in range(weeks)]


def _qualities(template: Preparation, levers: Levers, phase: PlanPhase,
               runs: int | None) -> int:
    """The quality sessions of a week of the phase: what the athlete's runs a week give,
    within the phase's slots, the second one from the candidate's phase on."""
    spec = template.phase(phase)
    qualities = min(template.week.qualities(runs), len(spec.slots) if spec else 0)
    if (levers.second_quality == PlanPhase.SPECIFIC and phase == PlanPhase.DEVELOPMENT):
        qualities = min(qualities, 1)
    return qualities


#: A slot's role, in the order a week serves them.
ROLE_ORDER = (SlotRole.HARD, SlotRole.MODERATE)


def _ordered(slots: Sequence[KeySlot]) -> list[KeySlot]:
    return sorted(slots, key=lambda slot: ROLE_ORDER.index(slot.role))


@dataclass
class _Server:
    """What serves a trame's key sessions, week after week: the level each intent stands
    at and the week it was last served, when each type was last served, the heavy sessions
    each slot served, the types the athlete has run."""

    catalogue: SessionTypes
    inputs: Inputs
    goal: Goal | None = None
    levels: dict[SessionIntent, int] = field(default_factory=dict)
    served_on: dict[SessionIntent, str] = field(default_factory=dict)
    #: The order each type was last served in, the trame's first key session at 0; `served`
    #: counts them.
    last: dict[str, int] = field(default_factory=dict)
    #: The weeks a slot of each phase may serve a heavy type in, by phase and role.
    heavy: dict[tuple[PlanPhase, SlotRole], frozenset[str]] = field(default_factory=dict)
    run: set[str] = field(default_factory=set)
    served: int = 0
    risks: list[Risk] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.run = set(self.inputs.types_run)

    def _days(self, week: Week) -> int | None:
        return None if self.goal is None else (self.goal.on - iso_week.monday(week.label)).days

    def _recency(self, slug: str) -> int:
        """How recently a type was served: never before the oldest."""
        return self.last.get(slug, -1 if slug in self.run else -2)

    def _heavy_ok(self, kind: session_types.SessionType, slot: KeySlot, week: Week) -> bool:
        if kind.fatigue != FatigueClass.HEAVY or slot.heavy_max is None:
            return True
        return week.label in self.heavy.get((week.phase, slot.role), frozenset())

    def _pick(self, eligible: Sequence[session_types.SessionType]) -> session_types.SessionType:
        """The type served least recently, the catalogue's order between equals."""
        return min(enumerate(eligible), key=lambda pair: (self._recency(pair[1].slug),
                                                          pair[0]))[1]

    def _record(self, kind: session_types.SessionType) -> None:
        self.last[kind.slug] = self.served
        self.served += 1
        self.run.add(kind.slug)

    def _served(self, kind: session_types.SessionType, level: int) -> int:
        """The level a type is served at: the intent's, one below the first time it is run
        (rule n8). A fixed form is served only from its entry level, so the first time it
        waits one level more."""
        return level if kind.slug in self.run else max(level - 1, 0)

    def serve(self, slot: KeySlot, week: Week, position: int, *, climbs: bool, cut: int = 0,
              taken: Collection[SessionIntent] = ()) -> Key | None:
        """The key session the slot asks of `week`: its first intent a type serves, at the
        intent's level, one step up when the week climbs and the intent was served before,
        `cut` levels down; None when no intent finds a type, a risk."""
        top = self.catalogue.levels
        for serve in slot.order(self.inputs.runs(), _ordinal(week.label)):
            intent = serve.intent
            if intent in taken or intent not in session_kinds.KEY_WORKOUTS:
                continue
            if intent not in self.levels:
                level = min(self.inputs.lineage(intent) or 0, top)
            elif climbs and self.served_on[intent] != week.label:
                level = min(self.levels[intent] + 1, top)
            else:
                level = self.levels[intent]
            serving = Serving(intent, week.phase, week.volume_km, max(level - cut, 0),
                              self._days(week),
                              self.goal.distance_km if self.goal is not None else None)
            eligible = [kind for kind in session_types.eligible(self.catalogue, serving)
                        if self._heavy_ok(kind, slot, week)
                        and (kind.entry_level or 0) <= self._served(kind, serving.level)]
            if not eligible:
                continue
            kind = self._pick(eligible)
            served = self._served(kind, serving.level)
            self.levels[intent], self.served_on[intent] = level, week.label
            self._record(kind)
            size = session_types.size_at(kind, served, top, week.volume_km)
            simple = size is not None and session_types.repeated(kind)
            return Key(week.label, position, session_kinds.KEY_WORKOUTS[intent],
                       KeyRole.FLAGSHIP if kind.flagship else KeyRole.KEY,
                       session_types.dose(kind, size) if simple and size is not None
                       else None, serve.intensity, intent=intent, session_type=kind.slug,
                       level=served, size=size, slot_role=slot.role,
                       blocks=None if simple else session_types.expand(kind, size))
        first = slot.serve[0].intent
        if not any(risk.kind == TrameRisk.NO_SESSION_TYPE and risk.intent == first
                   and risk.phase == week.phase for risk in self.risks):
            self.risks.append(Risk(TrameRisk.NO_SESSION_TYPE, 0.0, 0.0, "", week.phase,
                                   str(first)))
        return None

    def remind(self, week: Week, position: int) -> Key | None:
        """The week's neuromuscular reminder, on an easy run: a speed type at the bottom of
        its range, never a progression, the one served least recently."""
        serving = Serving(SessionIntent.SPEED, week.phase, week.volume_km, 0,
                          self._days(week),
                          self.goal.distance_km if self.goal is not None else None,
                          self.inputs.runs())
        eligible = session_types.eligible(self.catalogue, serving)
        if not eligible:
            return None
        kind = self._pick(eligible)
        self._record(kind)
        size = session_types.size_at(kind, 0, self.catalogue.levels, week.volume_km)
        assert size is not None
        return Key(week.label, position, session_kinds.STRIDES, KeyRole.KEY,
                   session_types.dose(kind, size), intent=SessionIntent.SPEED,
                   session_type=kind.slug, level=0, size=size, slot_role=SlotRole.REMINDER)


def _ordinal(week: str) -> int:
    """The week's rank from a fixed Monday: a slot's turns follow the calendar, so they
    run on from one version to the next."""
    return (iso_week.monday(week) - TURNS_FROM).days // WEEK_DAYS


def serve_week(server: _Server, slots: Sequence[KeySlot], week: Week, *, climbs: bool,
               cut: int = 0, lighter: bool = False) -> list[Key]:
    """The week's key sessions: its qualities in their slots' order, never one intent
    twice, then its reminder. `lighter` serves the hard one a level lower. A deload serves
    its qualities a level lower, from the slots other than the hard one when the phase has
    any: the volume and the intensity come down, the runs stay."""
    keys: list[Key] = []
    ordered = _ordered(slots)
    if week.deload:
        ordered = [slot for slot in ordered if slot.role != SlotRole.HARD] or ordered
    for slot in ordered[:week.qualities]:
        key = server.serve(slot, week, len(keys) + 1, climbs=climbs,
                           cut=cut + week.deload + (lighter and slot.role == SlotRole.HARD),
                           taken={key.intent for key in keys if key.intent is not None})
        if key is not None:
            keys.append(key)
    reminder = server.remind(week, len(keys) + 1)
    return [*keys, reminder] if reminder is not None else keys


def heavy_weeks(slot: KeySlot, weeks: Sequence[Week]) -> frozenset[str]:
    """The weeks of a phase a slot may serve a heavy type in: its last weeks outside the
    deloads, counted back from the end, `heavy_spacing_days` apart at least, `heavy_max`
    of them, so the heaviest sessions come nearest the race."""
    taken: list[Week] = []
    for week in reversed(weeks):
        if len(taken) >= (slot.heavy_max or 0):
            break
        if week.deload:
            continue
        if not taken or (iso_week.monday(taken[-1].label) - iso_week.monday(week.label)).days \
                >= (slot.heavy_spacing_days or 0):
            taken.append(week)
    return frozenset(week.label for week in taken)


def _keys(template: Preparation, weeks: Sequence[Week], server: _Server,
          climbing: Mapping[str, bool]) -> list[Key]:
    for spec in template.phases:
        own = [week for week in weeks if week.phase == spec.name]
        server.heavy |= {(spec.name, slot.role): heavy_weeks(slot, own)
                         for slot in spec.slots if slot.heavy_max is not None}
    keys: list[Key] = []
    tapered = 0
    one_quality = template.week.qualities(server.inputs.runs()) <= 1
    for week in weeks:
        phase = template.phase(week.phase)
        if phase is None:
            continue
        tapered += week.phase == PlanPhase.TAPER
        keys += serve_week(server, phase.slots, week, climbs=climbing[week.label], cut=tapered,
                           lighter=one_quality and week.segment is not None)
    return keys


def _longest(template: Preparation, levers: Levers) -> int:
    """The longest window the candidate's levers give: the taper, the specific block they
    ask, the longest development."""
    development = template.phase(PlanPhase.DEVELOPMENT)
    specific = template.phase(PlanPhase.SPECIFIC)
    wanted = (min(max(levers.specific_weeks, int(specific.weeks.low)), int(specific.weeks.high))
              if specific else 0)
    return template.taper_weeks + wanted + (int(development.weeks.high) if development else 0)


class _Turn(StrEnum):
    """What a week of the window changes: one thing at a time, so its answer can be read."""

    #: The first build week: where the athlete stands.
    START = "start"
    #: The volume and the long run climb; the levels hold.
    VOLUME = "volume"
    #: The levels climb; the volume holds.
    DOSES = "doses"
    #: A quality session is added; the volume and the levels hold.
    QUALITY = "quality"
    DELOAD = "deload"
    TAPER = "taper"


def _returns(inputs: Inputs) -> int:
    """The volume turns that bring the start back to `inputs.return_km` at the ramp."""
    if not inputs.return_km or inputs.start_km <= 0 or inputs.return_km <= inputs.start_km:
        return 0
    return math.ceil(math.log(inputs.return_km / inputs.start_km)
                     / math.log(1 + inputs.ramp_max_pct / 100))


def _turns(phases: Sequence[PlanPhase], deloads: set[int], qualities: Sequence[int],
           climbs: Mapping[PlanPhase, Climbs | None], returns: int = 0) -> list[_Turn]:
    """Each week's turn: build weeks alternate between the volume and the levels in a
    phase that climbs the volume, climb the levels in one that climbs the quality. Until
    `returns` volume turns are laid, a build week of a phase that climbs the volume climbs
    it without alternating."""
    turns: list[_Turn] = []
    held, volume_next = 0, True
    for index, phase in enumerate(phases):
        if phase == PlanPhase.TAPER:
            turns.append(_Turn.TAPER)
        elif index in deloads:
            turns.append(_Turn.DELOAD)
        elif _Turn.START not in turns:
            turns.append(_Turn.START)
            held = qualities[index]
        elif qualities[index] > held:
            turns.append(_Turn.QUALITY)
            held = qualities[index]
        elif climbs.get(phase) == Climbs.QUALITY:
            turns.append(_Turn.DOSES)
        elif turns.count(_Turn.VOLUME) < returns:
            turns.append(_Turn.VOLUME)
            volume_next = False
        else:
            turns.append(_Turn.VOLUME if volume_next else _Turn.DOSES)
            volume_next = not volume_next
    return turns


def _portion(long_runs: LongRuns, week: str, capped: bool, long_km: float,
             position: float) -> Segment | None:
    """The portion a week's long run ends on: its format's in the turn the calendar
    gives, at the share its place in the phase calls for; None for an easy long run."""
    found = long_runs.format_for(_ordinal(week), capped)
    portion = found.portion if found is not None else None
    if portion is None:
        return None
    share = portion.share.low + (portion.share.high - portion.share.low) * position
    return Segment(_km(long_km * share), portion.intensity, portion.domain, portion.rising)


def _long_max(km_max: float, caps: Sequence[tuple[int, int]], inputs: Inputs) -> float:
    """The longest long run: the template's, and the minutes its runs a week allow at the
    easy pace, the smallest cap under the first number of runs it names."""
    if not caps or not inputs.easy_pace_s:
        return km_max
    runs = inputs.runs()
    runs = WEEK_DAYS if runs is None else runs
    minutes = max((cap for start, cap in caps if runs >= start), default=caps[0][1])
    return min(km_max, minutes * 60 / inputs.easy_pace_s)


def _few_runs(week: WeekRule, inputs: Inputs) -> list[Risk]:
    """The week's runs under the method's domain, or declared above the days open."""
    risks = []
    declared, open_days, runs = inputs.runs_per_week, inputs.days_open, inputs.runs()
    if declared is not None and open_days is not None and declared > open_days:
        risks.append(Risk(TrameRisk.RUNS_ABOVE_DAYS, float(declared), float(open_days)))
    if runs is not None and runs < week.domain_runs_min:
        risks.append(Risk(TrameRisk.FEW_RUNS, float(runs), float(week.domain_runs_min)))
    return risks


def preparation(template: Preparation, goal: Goal, levers: Levers, inputs: Inputs,
                catalogue: SessionTypes, *, candidate: str = "") -> Trame:
    """The trame of a preparation to the race week, from the window's first week, never
    before `inputs.origin`: the weeks before the window are the general preparation."""
    race_week = iso_week.of(goal.on)
    count = min(_distance(inputs.origin, race_week) + 1, _longest(template, levers))
    labels = _labels(iso_week.shift(race_week, 1 - count), count)
    phases, risks = window_weeks(template, levers, count)
    deloads = _deloads(phases, levers.deload_every)
    qualities: list[int] = []
    for index, phase in enumerate(phases):
        quality = _qualities(template, levers, phase, inputs.runs())
        if inputs.qualities_max is not None:
            quality = min(quality, inputs.qualities_max)
        # A deload serves one quality, short (`serve_week`).
        qualities.append(min(quality, qualities[-1], 1) if index in deloads and qualities
                         else quality)
    turns = _turns(phases, deloads, qualities,
                   {spec.name: spec.climbs for spec in template.phases}, _returns(inputs))
    climbs = turns.count(_Turn.VOLUME)
    peak, peak_risks = _peak(template, inputs, climbs)
    # The long run's formats read the peak the engine proposes: a lower one chosen asks
    # less of the cycle, never a portion sooner.
    proposed = peak
    if levers.peak_km is not None:
        peak = max(min(peak, levers.peak_km), inputs.start_km)
    risks += peak_risks
    if inputs.held_km < template.min_held_km:
        risks.append(Risk(TrameRisk.BELOW_DOMAIN, inputs.held_km, template.min_held_km))
    risks += _few_runs(template.week, inputs)
    long_max = _long_max(template.long_run_km_max, template.long_run_minutes_by_runs, inputs)
    long_peak = min(long_max, peak * max(
        (spec.long_run_share_max or 0) for spec in template.phases))
    cut = (template.deload.cut_pct or 0) / 100
    tapers = iter(_taper_cuts(template))
    volume, long_run = inputs.start_km, inputs.start_long_km
    built_long, climbed = long_run, 0
    weeks: list[Week] = []
    for index, (label, phase, turn) in enumerate(zip(labels, phases, turns, strict=True)):
        spec = template.phase(phase)
        share = spec.long_run_share_max if spec and spec.long_run_share_max else None
        if turn == _Turn.VOLUME:
            climbed += 1
            way = climbed / climbs
            volume = max(min(inputs.start_km + (peak - inputs.start_km) * way,
                             volume * (1 + inputs.ramp_max_pct / 100)), volume)
            long_run = max(min(inputs.start_long_km + (long_peak - inputs.start_long_km) * way,
                               long_run * (1 + inputs.long_step_max_pct / 100)), long_run)
        elif turn == _Turn.DOSES and spec and spec.climbs == Climbs.QUALITY and share:
            # A phase that climbs the quality holds the volume, and lets the long run climb a
            # step towards its own share, the easy runs shortening around it.
            long_run = max(min(long_run * (1 + inputs.long_step_max_pct / 100), long_max,
                               volume * share), long_run)
        if turn == _Turn.TAPER:
            drop = next(tapers)
            week_volume = volume * (1 - drop)
            week_long = 0.0 if label == labels[-1] else built_long * (1 - drop)
        elif turn == _Turn.DELOAD:
            week_volume, week_long = volume * (1 - cut), built_long * (1 - cut)
        else:
            week_volume = volume
            # The long run climbs from the one the athlete last ran, never from a value its
            # phase's share held back.
            week_long = min(long_run, long_max, volume * share if share else long_run)
            long_run = built_long = week_long
        segment = None
        if spec and spec.long_runs and turn not in (_Turn.DELOAD, _Turn.TAPER) and week_long:
            own = [week for week in range(len(phases)) if phases[week] == phase]
            # The longest the phase lets the long run reach: its cap, or its share of the
            # proposed peak, whichever holds it first.
            ceiling = min(long_max, proposed * share) if share else long_max
            segment = _portion(spec.long_runs, label, week_long >= ceiling - EPSILON_KM,
                               week_long, own.index(index) / max(len(own) - 1, 1))
        weeks.append(Week(label, phase, turn == _Turn.DELOAD, _km(week_volume), _km(week_long),
                          qualities[index], segment,
                          strength_week(spec.strength, turn == _Turn.DELOAD) if spec else None))
    climbing = {label: turn == _Turn.DOSES for label, turn in zip(labels, turns, strict=True)}
    server = _Server(catalogue, inputs, goal)
    keys = _keys(template, weeks, server, climbing)
    if not inputs.calibrated and weeks:
        keys = [Key(weeks[0].label, 0, "test", KeyRole.TEST),
                *(key for key in keys if not (key.week == weeks[0].label and key.position == 1))]
    firsts, first_risks = _firsts(goal, labels, turns, keys, inputs.transitions_max)
    return Trame(CycleKind.PREPARATION, template.slug, candidate, tuple(weeks),
                 tuple(sorted((*keys, *firsts), key=lambda key: (key.week, key.position))),
                 tuple(risks + server.risks + first_risks), inputs, levers, goal,
                 PLAN_GENERATION)


#: The turns of a week that changes nothing but its volume or its doses.
QUIET_TURNS = frozenset({_Turn.VOLUME, _Turn.DOSES})


def _firsts(goal: Goal, labels: Sequence[str], turns: Sequence[_Turn], keys: Sequence[Key],
            per_week: int) -> tuple[list[Key], list[Risk]]:
    """The race's first times, each on the earliest quiet build week with room left."""
    room = {label: per_week for label, turn in zip(labels, turns, strict=True)
            if turn in QUIET_TURNS}
    placed: list[Key] = []
    risks: list[Risk] = []
    for transition in goal.firsts:
        week = next((label for label in labels if room.get(label, 0) > 0), None)
        if week is None:
            risks.append(Risk(TrameRisk.FIRST_UNPLACED, 1.0, 0.0, transition))
            continue
        room[week] -= 1
        position = max((key.position for key in (*keys, *placed) if key.week == week),
                       default=0) + 1
        placed.append(Key(week, position, session_kinds.LONG, KeyRole.FIRST,
                          transition=transition))
    return placed, risks


def _distance(start: str, end: str) -> int:
    return (iso_week.monday(end) - iso_week.monday(start)).days // 7


def candidate_levers(template: Preparation) -> dict[str, Levers]:
    """Two or three distinct sets of levers: the specific block's length, the deload rhythm,
    when the second quality session arrives."""
    specific = template.phase(PlanPhase.SPECIFIC)
    low = int(specific.weeks.low) if specific else 0
    high = int(specific.weeks.high) if specific else 0
    every = template.deload.every_weeks or Range(4, 4)
    tight, loose = int(every.low), int(every.high)
    options = {
        "cautious": Levers(low, tight, PlanPhase.SPECIFIC),
        "balanced": Levers((low + high + 1) // 2, loose, PlanPhase.SPECIFIC),
        "specific": Levers(high, loose, PlanPhase.DEVELOPMENT),
    }
    unique: dict[str, Levers] = {}
    for slug, levers in options.items():
        if levers not in unique.values():
            unique[slug] = levers
    return unique


def candidate_starts(template: Preparation, race_on: dt.date) -> dict[str, str]:
    """The first week of each candidate's window, by candidate: from it, the candidate can
    be proposed."""
    race_week = iso_week.of(race_on)
    return {slug: iso_week.shift(race_week, 1 - _longest(template, levers))
            for slug, levers in candidate_levers(template).items()}


def window_start(template: Preparation, race_on: dt.date) -> str:
    """The first week of the longest window the candidates may ask: from it, the
    preparation can be taken."""
    return min(candidate_starts(template, race_on).values())


def candidates(template: Preparation, goal: Goal, inputs: Inputs,
               catalogue: SessionTypes) -> list[Trame]:
    """The engine's candidates for the race: cautious, balanced, specific."""
    return [preparation(template, goal, levers, inputs, catalogue, candidate=slug)
            for slug, levers in candidate_levers(template).items()]


# ------------------------------------------------------------------ the other cycles


def _band(template_pct: Range, held_km: float, band_from_km: float | None = None) -> Range:
    if band_from_km is not None and held_km < band_from_km:
        return Range(held_km, held_km)
    return Range(held_km * template_pct.low / 100, held_km * template_pct.high / 100)


def general(template: General, inputs: Inputs, catalogue: SessionTypes, *,
            resumes: bool = False) -> Trame:
    """A block of the general preparation at the template's level. A block that `resumes`
    after a recovery opens on a week of resumption: the volume it starts from, its long
    run, easy runs and the reminder only; the climb starts from the week after."""
    held = max(inputs.held_km, inputs.start_km)
    band = _band(template.volume_pct, held, template.band_from_km)
    ramp = template.ramp_max_pct if template.ramp_max_pct is not None else inputs.ramp_max_pct
    volume = inputs.start_km
    weeks: list[Week] = []
    keys: list[Key] = []
    server = _Server(catalogue, inputs)
    qualities = min(template.week.qualities(inputs.runs()), len(template.slots))
    if inputs.qualities_max is not None:
        qualities = min(qualities, inputs.qualities_max)
    long_max = _long_max(math.inf, template.long_run_minutes_by_runs, inputs)
    for index, label in enumerate(_labels(inputs.origin, template.block_weeks)):
        # The progress level climbs to the top of its band; the others hold within it,
        # climbing to its bottom at the ramp, coming down to its top at once.
        target = (band.high if template.ramp_max_pct is not None
                  else min(max(volume, band.low), band.high))
        resuming = resumes and index == 0
        if not resuming:
            volume = min(target, volume * (1 + ramp / 100)) if target > volume else target
        long_run = min(inputs.start_long_km * (1 + inputs.long_step_max_pct / 100) ** index,
                       volume * template.long_run_share_max, long_max)
        # The longest the block lets the long run reach: its cap, or its share of the volume
        # the block climbs to, whichever holds it first.
        ceiling = min(long_max, target * template.long_run_share_max)
        segment = (_portion(template.long_runs, label, long_run >= ceiling - EPSILON_KM,
                            long_run, index / max(template.block_weeks - 1, 1))
                   if template.long_runs and long_run else None)
        week = Week(label, PlanPhase.GENERAL, False, _km(volume), _km(long_run),
                    0 if resuming else qualities, None if resuming else segment,
                    strength_week(template.strength))
        held = bool(weeks) and week.volume_km <= weeks[-1].volume_km
        weeks.append(week)
        keys += serve_week(server, template.slots, week,
                           climbs=held and not template.levels_hold,
                           lighter=qualities <= 1 and segment is not None)
    return Trame(CycleKind.GENERAL, str(template.level), "", tuple(weeks), tuple(keys),
                 tuple(server.risks + _few_runs(template.week, inputs)), inputs,
                 generation=PLAN_GENERATION)


def _recovery_week(template: Recovery, inputs: Inputs, label: str, volume: float,
                   strength: StrengthPlan) -> Week:
    """A week after a race: easy runs only, no long run, none longer than the template's
    minutes at the easy pace."""
    run_max = (_km(template.run_minutes_max * 60 / inputs.easy_pace_s)
               if inputs.easy_pace_s else None)
    return Week(label, PlanPhase.RECOVERY, False, _km(volume), 0.0, 0,
                strength=strength_week(strength), run_km_max=run_max)


def recovery(template: Recovery, inputs: Inputs) -> Trame:
    """The weeks after a race: no quality session, a volume back within its band."""
    held = max(inputs.held_km, inputs.start_km)
    count = int(template.weeks.low) or 1
    weeks = []
    for index, label in enumerate(_labels(inputs.origin, count)):
        position = index / max(count - 1, 1)
        pct = template.volume_pct.low + (template.volume_pct.high - template.volume_pct.low) \
            * position
        weeks.append(_recovery_week(template, inputs, label, held * pct / 100,
                                    template.strength_of(index)))
    return Trame(CycleKind.RECOVERY, template.slug, "", tuple(weeks), (), (), inputs,
                 generation=PLAN_GENERATION)


def recovery_extension(template: Recovery, inputs: Inputs) -> Trame:
    """One more week of a recovery whose morning trace stays above its base: no quality
    session, the top of its volume band."""
    volume = max(inputs.held_km, inputs.start_km) * template.volume_pct.high / 100
    week = _recovery_week(template, inputs, inputs.origin, volume, template.strength[-1])
    return Trame(CycleKind.RECOVERY, template.slug, "", (week,), (), (), inputs,
                 generation=PLAN_GENERATION)


def rebuild(template: Rebuild, inputs: Inputs, until: str | None = None) -> Trame:
    """The way back after a break: from the floor to the volume held, at the ramp, and no
    later than `until` (the week before a goal's taper), its first week always held."""
    held = max(inputs.held_km, inputs.start_km)
    volume = max(inputs.start_km, held * template.floor_pct / 100)
    weeks: list[Week] = []
    for label in _labels(inputs.origin, REBUILD_WEEKS_MAX):
        if weeks and until is not None and label > until:
            break
        weeks.append(Week(label, PlanPhase.REBUILD, False, _km(volume),
                          _km(volume * template.long_run_share_max), 0,
                          strength=strength_week(template.strength)))
        if volume >= held:
            break
        volume = min(held, volume * (1 + template.ramp_max_pct / 100))
    return Trame(CycleKind.REBUILD, "rebuild", "", tuple(weeks), (), (), inputs,
                 generation=PLAN_GENERATION)
