"""The trame of a training cycle, generated whole from frozen inputs: the engine writes
every week once.

A trame lays out each week of a cycle: its phase, whether it is a deload, the volume and
the long run it may reach, its quality sessions, and its key sessions with their dose and
intensity. It is generated from arguments only, never the store or the clock: the same
inputs give the same trame, and a trame is never computed again. A new one comes from new
inputs, which the version that keeps it records (`Hypotheses`).

A preparation is built backwards from the race, over its window: development, specific
block, taper (the weeks before the window are the general preparation):
- the phases take the template's lengths, the specific block the candidate's lever;
  short of weeks, development then the specific block shrink to their minimum, and below
  it the window is short, a risk;
- deloads come every `deload_every` weeks, counted backwards from the specific block so
  one precedes it, never the week before the taper; placed once, they never drift;
- the volume climbs from where the athlete stands to the proposed peak, at most
  `ramp_max_pct` a build week; a week that adds a quality session holds the volume, and a
  deload cuts the last build week by the template's cut;
- the proposed peak is the lowest of what the ramp reaches, what the athlete's available
  time holds at their easy pace, and the template's share of the highest volume held: a
  lower peak may be chosen, never a higher one;
- the taper cuts progressively, from the bottom of its band to the top, so its mean drop
  stays within the band;
- each phase's key sessions alternate when a week carries fewer quality sessions than the
  phase has; a key session serves an intent, at its level: what progresses is the
  intent's level, never a session (`redline.model.session_types`). The level starts where
  the intent's lineage stands, else at 0, belongs to the intent across the phases, and
  climbs one step per exposure in a week that holds its volume to climb the doses, never
  in a deload, in a week whose volume rises or adds a quality session, and never past the
  catalogue's top; each taper week serves one level less than the week before;
- a key session is the first type of the catalogue eligible for its week (`eligible`),
  its size the type's at the level (`size_at`), its dose the size rendered; a type the
  athlete has not run yet is served one level below (rule n8), the intent's level going
  on unchanged; a week no type is eligible for carries no key session there, a risk; the
  last exposures named `flagship` are the block's flagship sessions;
- a test opens the window when the calibration is missing, provisional or stale;
- no week carries more quality sessions than the rulebook allows (rule n1);
- each first time the race requires (`Goal.firsts`) is a key session of its own, on the
  earliest build week that changes nothing else (neither the first build week nor one
  adding a quality session, never a deload), at most `transitions_max` a week (rule n8):
  it rides on that week's long run; a first time no week can hold is a risk.

The general preparation is a block of `block_weeks` within its level's volume band, one
key session a week, its level climbing each week whose volume does not rise; its deloads
are triggered by signals, outside the trame. A recovery
comes back within its band after a race; a rebuild climbs from its floor to the volume
held.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from . import iso_week, session_kinds, session_types
from .cycle_templates import (
    General,
    Intensity,
    KeySession,
    Preparation,
    Range,
    Rebuild,
    Recovery,
)
from .progression import Dose
from .session_types import SessionTypes, Slot
from .vocabulary import CycleKind, KeyRole, PlanPhase, RaceTerrain, SessionIntent

#: A trame's figures are rounded to 0.1 km.
ROUND_KM = 1
#: The phases whose weeks build.
BUILD_PHASES = (PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC)
#: The longest rebuild a trame lays out, in weeks.
REBUILD_WEEKS_MAX = 16


class TrameRisk(StrEnum):
    """What a trame asks that deserves to be read before it is taken."""

    #: Fewer weeks before the race than the phases' minimum.
    WINDOW_SHORT = "window_short"
    #: The specific block is shorter than the candidate's lever.
    SPECIFIC_SHORT = "specific_short"
    #: The athlete's available time caps the peak below what the ramp would reach.
    TIME_BOUND = "time_bound"
    #: A key session of a version generated from doses could not reach its arrival.
    ARRIVAL_UNREACHED = "arrival_unreached"
    #: No session type of the catalogue is eligible for a key session's week.
    NO_SESSION_TYPE = "no_session_type"
    #: A first time the race requires finds no build week to hold it.
    FIRST_UNPLACED = "first_unplaced"
    #: The highest volume held is under the template's domain.
    BELOW_DOMAIN = "below_domain"


@dataclass(frozen=True)
class Risk:
    kind: TrameRisk
    value: float
    reference: float
    #: The key session's workout and phase, for a risk of one key session.
    workout: str = ""
    phase: PlanPhase | None = None
    #: The intent of the key session; empty for a risk of a version generated from doses.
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

    def lineage(self, intent: str) -> int | None:
        return dict(self.lineages).get(intent)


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
    """The part of a long run run at an intensity."""

    km: float
    intensity: Intensity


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


@dataclass(frozen=True)
class Key:
    """A key session of the trame, in its week: a session type served at its intent's
    level, the dose its size gives. A key session of a version generated from doses has a
    dose and no type."""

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
    if inputs.minutes_per_week is not None and inputs.easy_pace_s:
        time = inputs.minutes_per_week * 60 / inputs.easy_pace_s
        if time < peak:
            risks.append(Risk(TrameRisk.TIME_BOUND, _km(time), _km(peak)))
            peak = time
    return max(peak, inputs.start_km), risks


def _taper_cuts(template: Preparation) -> list[float]:
    """Each taper week's cut, from the bottom of the band to its top."""
    low, high, weeks = template.taper_cut_pct.low, template.taper_cut_pct.high, \
        template.taper_weeks
    if weeks == 1:
        return [(low + high) / 2 / 100]
    return [(low + (high - low) * index / (weeks - 1)) / 100 for index in range(weeks)]


def _qualities(template: Preparation, levers: Levers, phase: PlanPhase) -> int:
    spec = template.phase(phase)
    qualities = spec.qualities if spec else 0
    if (levers.second_quality == PlanPhase.SPECIFIC and phase == PlanPhase.DEVELOPMENT):
        qualities = min(qualities, 1)
    return qualities


@dataclass
class _Server:
    """What serves a trame's key sessions, week after week: the level each intent stands
    at, the week it was last served, the types the athlete has run."""

    catalogue: SessionTypes
    inputs: Inputs
    goal: Goal | None = None
    levels: dict[SessionIntent, int] = field(default_factory=dict)
    served_on: dict[SessionIntent, str] = field(default_factory=dict)
    run: set[str] = field(default_factory=set)
    risks: list[Risk] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.run = set(self.inputs.types_run)

    def serve(self, spec: KeySession, week: Week, position: int, *, climbs: bool,
              cut: int = 0) -> Key | None:
        """The key session `spec` asks of `week`, at its intent's level: one step up when
        the week climbs and the intent was served before, `cut` levels down; None when
        no type is eligible, a risk."""
        intent, top = spec.intent, self.catalogue.levels
        if intent not in self.levels:
            level = min(self.inputs.lineage(intent) or 0, top)
        elif climbs and self.served_on[intent] != week.label:
            level = min(self.levels[intent] + 1, top)
        else:
            level = self.levels[intent]
        days = (None if self.goal is None
                else (self.goal.on - iso_week.monday(week.label)).days)
        slot = Slot(intent, week.phase, week.volume_km, max(level - cut, 0), days,
                    self.goal.distance_km if self.goal is not None else None)
        eligible = session_types.eligible(self.catalogue, slot)
        if not eligible:
            if not any(risk.kind == TrameRisk.NO_SESSION_TYPE and risk.intent == intent
                       and risk.phase == week.phase for risk in self.risks):
                self.risks.append(Risk(TrameRisk.NO_SESSION_TYPE, float(slot.level), 0.0,
                                       spec.workout, week.phase, str(intent)))
            return None
        kind = eligible[0]
        served = slot.level if kind.slug in self.run else max(slot.level - 1, 0)
        self.levels[intent], self.served_on[intent] = level, week.label
        self.run.add(kind.slug)
        size = session_types.size_at(kind, served, top, week.volume_km)
        assert size is not None
        return Key(week.label, position, spec.workout, KeyRole.KEY,
                   session_types.dose(kind, size), spec.intensity, intent=intent,
                   session_type=kind.slug, level=served, size=size)


def _keys(template: Preparation, weeks: Sequence[Week], server: _Server,
          climbing: Mapping[str, bool]) -> list[Key]:
    keys: list[Key] = []
    tapered = 0
    for spec in template.phases:
        phase_weeks = [week for week in weeks if week.phase == spec.name]
        if not spec.keys or not phase_weeks:
            continue
        exposures: list[list[int]] = [[] for _ in spec.keys]
        turn = 0
        for week in phase_weeks:
            tapered += week.phase == PlanPhase.TAPER
            count = min(week.qualities, len(spec.keys))
            position = 0
            for offset in range(count):
                index = (turn + offset) % len(spec.keys)
                key = server.serve(spec.keys[index], week, position + 1,
                                   climbs=climbing[week.label], cut=tapered)
                if key is None:
                    continue
                position += 1
                if not week.deload:
                    exposures[index].append(len(keys))
                keys.append(key)
            turn += max(count, 1)
        for key_spec, loaded in zip(spec.keys, exposures, strict=True):
            for index in loaded[-key_spec.flagship:] if key_spec.flagship else []:
                keys[index] = replace(keys[index], role=KeyRole.FLAGSHIP)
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


def _turns(phases: Sequence[PlanPhase], deloads: set[int],
           qualities: Sequence[int]) -> list[_Turn]:
    """Each week's turn: build weeks alternate between the volume and the doses."""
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
        else:
            turns.append(_Turn.VOLUME if volume_next else _Turn.DOSES)
            volume_next = not volume_next
    return turns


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
        quality = _qualities(template, levers, phase)
        if inputs.qualities_max is not None:
            quality = min(quality, inputs.qualities_max)
        qualities.append(min(quality, qualities[-1]) if index in deloads and qualities
                         else quality)
    turns = _turns(phases, deloads, qualities)
    climbs = turns.count(_Turn.VOLUME)
    peak, peak_risks = _peak(template, inputs, climbs)
    if levers.peak_km is not None:
        peak = max(min(peak, levers.peak_km), inputs.start_km)
    risks += peak_risks
    if inputs.held_km < template.min_held_km:
        risks.append(Risk(TrameRisk.BELOW_DOMAIN, inputs.held_km, template.min_held_km))
    long_peak = min(template.long_run_km_max, peak * max(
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
            week_long = min(long_run, template.long_run_km_max,
                            volume * share if share else long_run)
            long_run = built_long = week_long
        segment = None
        if spec and spec.segments and turn != _Turn.DELOAD and week_long:
            own = [week for week in range(len(phases)) if phases[week] == phase]
            position = own.index(index) / max(len(own) - 1, 1)
            share_low, share_high = spec.segments.share.low, spec.segments.share.high
            segment = Segment(_km(week_long * (share_low + (share_high - share_low)
                                              * position)), spec.segments.intensity)
        weeks.append(Week(label, phase, turn == _Turn.DELOAD, _km(week_volume), _km(week_long),
                          qualities[index], segment))
    climbing = {label: turn == _Turn.DOSES for label, turn in zip(labels, turns, strict=True)}
    server = _Server(catalogue, inputs, goal)
    keys = _keys(template, weeks, server, climbing)
    if not inputs.calibrated and weeks:
        keys = [Key(weeks[0].label, 0, "test", KeyRole.TEST),
                *(key for key in keys if not (key.week == weeks[0].label and key.position == 1))]
    firsts, first_risks = _firsts(goal, labels, turns, keys, inputs.transitions_max)
    return Trame(CycleKind.PREPARATION, template.slug, candidate, tuple(weeks),
                 tuple(sorted((*keys, *firsts), key=lambda key: (key.week, key.position))),
                 tuple(risks + server.risks + first_risks), inputs, levers, goal)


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


def general(template: General, inputs: Inputs, catalogue: SessionTypes) -> Trame:
    """A block of the general preparation at the template's level."""
    held = max(inputs.held_km, inputs.start_km)
    band = _band(template.volume_pct, held, template.band_from_km)
    ramp = template.ramp_max_pct if template.ramp_max_pct is not None else inputs.ramp_max_pct
    volume = inputs.start_km
    weeks: list[Week] = []
    keys: list[Key] = []
    server = _Server(catalogue, inputs)
    qualities = (template.qualities if inputs.qualities_max is None
                 else min(template.qualities, inputs.qualities_max))
    for index, label in enumerate(_labels(inputs.origin, template.block_weeks)):
        # The progress level climbs to the top of its band; the others hold within it,
        # climbing to its bottom at the ramp, coming down to its top at once.
        target = (band.high if template.ramp_max_pct is not None
                  else min(max(volume, band.low), band.high))
        volume = min(target, volume * (1 + ramp / 100)) if target > volume else target
        long_run = min(inputs.start_long_km * (1 + inputs.long_step_max_pct / 100) ** index,
                       volume * template.long_run_share_max)
        week = Week(label, PlanPhase.GENERAL, False, _km(volume), _km(long_run), qualities)
        held = bool(weeks) and week.volume_km <= weeks[-1].volume_km
        weeks.append(week)
        for spec in template.keys[:qualities]:
            position = sum(1 for key in keys if key.week == label) + 1
            key = server.serve(spec, week, position, climbs=held)
            if key is not None:
                keys.append(key)
    return Trame(CycleKind.GENERAL, str(template.level), "", tuple(weeks), tuple(keys),
                 tuple(server.risks), inputs)


def recovery(template: Recovery, inputs: Inputs) -> Trame:
    """The weeks after a race: no quality session, a volume back within its band."""
    held = max(inputs.held_km, inputs.start_km)
    count = int(template.weeks.low) or 1
    weeks = []
    for index, label in enumerate(_labels(inputs.origin, count)):
        position = index / max(count - 1, 1)
        pct = template.volume_pct.low + (template.volume_pct.high - template.volume_pct.low) \
            * position
        volume = held * pct / 100
        weeks.append(Week(label, PlanPhase.RECOVERY, False, _km(volume),
                          _km(volume * template.long_run_share_max), 0))
    return Trame(CycleKind.RECOVERY, f"recovery-{template.distance_km_max:g}", "",
                 tuple(weeks), (), (), inputs)


def rebuild(template: Rebuild, inputs: Inputs) -> Trame:
    """The way back after a break: from the floor to the volume held, at the ramp."""
    held = max(inputs.held_km, inputs.start_km)
    volume = max(inputs.start_km, held * template.floor_pct / 100)
    weeks = []
    for label in _labels(inputs.origin, REBUILD_WEEKS_MAX):
        weeks.append(Week(label, PlanPhase.REBUILD, False, _km(volume),
                          _km(volume * template.long_run_share_max), 0))
        if volume >= held:
            break
        volume = min(held, volume * (1 + template.ramp_max_pct / 100))
    return Trame(CycleKind.REBUILD, "rebuild", "", tuple(weeks), (), (), inputs)
