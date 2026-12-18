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
- the easy runs before a second quality (`_composed`): a week with the test or a flagship
  session runs it alone; a second quality beside a long run ending on a portion gives way
  to the portion in the specific block, the portion to it elsewhere; a week runs no more
  quality sessions than the days it runs leave room for (`WeekRule`), the easier
  threshold going first; the reminder a type keeps for more runs comes back to the flat;
- easy runs that bring the week to its volume: as many as the runs a week the version was
  shaped on leave beside its key sessions and its long run (as many as the week before had
  for a version that does not say them), each at least the rulebook's minutes, a deload's
  too, one fewer when they cannot; the last one takes its minimum from the long run when
  that stays at least as long; the short jog its runs ask for when the others still reach
  the minimum beside it; never more than the open days hold, never past the volume, which
  they share by half kilometres, then tenths; the week's reminder rides on one of them;
- the strength the trame gives the week (`plan_generator.StrengthWeek`): as many
  sessions, each the routine the strength program serves its dose class with
  (`program.Program.serve`), reduced at one set fewer, the exercises of the traits the
  phase drops left out, the plyometrics kept in the first sessions its habits allow; none
  in the days before the race the taper keeps free; after days without strength in the
  ledger, the first one reduced and without eccentric or plyometric work. A version
  generated before the trame said strength, or a program without `[serve]`, carries the
  strength sessions of the week before, on the same weekdays;
- every session placed on the athlete's days by the reorganisation's search
  (`redline.analysis.reorganize`), from the day of writing in a week begun: the same
  filters, the same ranking, the shape of the week read from each key session's role, a
  run by its distance at the easy pace, a type with a window on one of its days before the
  race. A session the days cannot hold is left out, an easy run first, then the last
  strength session, then a key session (the easier threshold first), and the evidence
  names it; none is ever written on a closed day.

A key session's distance is estimated: its work at the middle of its rendered pace band
(`redline.model.pacing`), at the easy pace without one, its recoveries at the easy pace,
plus a warm-up and a cool-down. The draft carries no decision: the coach's revision says what
settled it. With one, the draft always passes the gate: that is a tested invariant.
"""

from __future__ import annotations

import datetime as dt
import functools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from redline.coach.fr import fitness as fitness_words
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
    week_shape,
)
from redline.model import cycles as cycle_model
from redline.model import efforts as effort_model
from redline.model import program as strength_program
from redline.model import race as race_model
from redline.model.cycles import CycleVersion
from redline.model.pacing import Pacing
from redline.model.plan_generator import Key, Trame, Week
from redline.model.program import DAMAGING, Program
from redline.model.progression import Dose
from redline.model.session_types import SessionTypes
from redline.model.vocabulary import (
    KeyRole,
    PaceDomain,
    PlanPhase,
    SessionPriority,
    SessionStatus,
    SlotRole,
    StrengthDose,
    StrengthTrait,
)
from redline.model.week_days import Request
from redline.model.weekly_plan import QualityHold, active, is_quality, race_km

from . import cycle_inputs, cycle_report, ledger, pain_rules, reorganize, triggered_deload

#: A key session's warm-up and cool-down, in km.
AROUND_KEY_KM = 4.0
#: The pace a key session's distance is estimated at without an easy pace, in s/km.
DEFAULT_PACE_S = 360.0
#: A trame's figures are rounded to 0.1 km: the sessions' sum is above it past this.
VOLUME_GAP_KM = 0.05
#: The trame's kilometres the week leaves unplaced past which the evidence says so.
VOLUME_DEFICIT_KM = 0.5
#: The weekdays sessions start on before the search places them (0 = Monday).
KEY_DAYS = (1, 3, 5)
EASY_DAYS = (0, 2, 4, 5, 1, 3)
LONG_DAY = 6
STRENGTH_DAYS = (0, 3, 2, 4)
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
    #: The pace a segment of a session served in blocks, or a floated recovery, runs at
    #: in the week, in s/km, from its domain and its seconds: the middle of its rendered
    #: band; None without one, and the segment is estimated at the easy pace.
    segment_pace: Callable[[PaceDomain, float | None], float | None] = lambda _d, _s: None
    #: The last day a strength session may go: the taper keeps the days before the race
    #: free of it; None: any day of the week.
    strength_until: dt.date | None = None
    #: The last strength session the ledger holds before the week, if any.
    last_strength: dt.date | None = None
    #: The ledger shows no strength session for the program's `reintroduce_after_days`:
    #: the first one of the week comes back reduced, without damage.
    reintroduce: bool = False
    #: The windows open on the day of writing that remove quality (rules n2, n3, n4): a
    #: quality session the draft places in one is written cancelled.
    holds: tuple[QualityHold, ...] = ()
    #: The shortest easy run the draft writes, in km: the rulebook's minutes at the easy
    #: pace.
    easy_min_km: float = 0.0
    #: The demanding days just outside the week (`reorganize.neighbours`): the search
    #: keeps a hard session off the day after the week before's long run.
    beside: frozenset[dt.date] = frozenset()
    #: What the days the week runs make of its quality sessions.
    rule: cycle_templates.WeekRule = field(default_factory=cycle_templates.WeekRule)
    #: The first day a session may go: the day of writing, for a week already begun;
    #: None: the week's Monday.
    first_day: dt.date | None = None
    #: The day of the race the cycle prepares, which a type with a window is placed by.
    race_on: dt.date | None = None
    #: The RPE each session is expected to cost (`redline.analysis.expected_rpe`): the
    #: search weighs a placement's load with it; None: a placement weighs nothing.
    effort: reorganize.Effort | None = None

    @property
    def open_days(self) -> tuple[dt.date, ...]:
        """The days of the week from its first day that the athlete's days leave open."""
        first = self.first_day or iso_week.monday(self.week)
        return tuple(date for date in iso_week.dates(self.week)
                     if date >= first and not self.request.day(date).closed)

    @property
    def serves_strength(self) -> bool:
        """Whether the week's strength comes from the trame rather than the week before."""
        return (self.bound.strength is not None and self.program is not None
                and self.program.serve is not None)


@dataclass(frozen=True)
class Served:
    """What a run serving a key session carries: its dose or its blocks with their size,
    and the level of its intent."""

    dose: Dose | None
    level: int | None
    blocks: tuple[session_types.Block, ...] | None = None
    size: int | None = None


def _served(key: Key, frame: Frame) -> Served:
    """What a key session is served at: the trame's, or the lineage's level when it stands
    lower, the type's size rendered at it. A fixed form keeps the trame's: it has no
    smaller size."""
    kept = Served(key.dose, key.level, key.blocks, key.size)
    kind = frame.catalogue.named(key.session_type or "")
    lineage = frame.lineages.get(str(key.intent))
    if kind is None or key.level is None or lineage is None or lineage >= key.level:
        return kept
    size = session_types.size_at(kind, lineage, frame.catalogue.levels, frame.bound.volume_km)
    if size is None:
        return kept
    if key.blocks is not None:
        return Served(None, lineage, session_types.expand(kind, size), size)
    return Served(session_types.dose(kind, size), lineage)


def _key_km(dose: Dose | None, pace_s: float, work_pace_s: float) -> float:
    """A key session's distance: its work at `work_pace_s`, its recoveries at `pace_s`."""
    if dose is None:
        return AROUND_KEY_KM
    reps = dose.get("reps") or 1
    work = reps * (dose.get("rep_seconds") or 0)
    recovery = (reps - 1) * (dose.get("recovery_seconds") or 0)
    return round(AROUND_KEY_KM + work / work_pace_s + recovery / pace_s, 1)


def _test_km(pace_s: float) -> float:
    """The calibration test's distance: its all-out efforts and the jogged recovery
    between them at `pace_s`, plus a warm-up and a cool-down."""
    efforts = sum(effort_model.TEST_EFFORTS_M) / 1000
    recovery = effort_model.TEST_RECOVERY_MINUTES * 60 / pace_s
    return round(AROUND_KEY_KM + efforts + recovery, 1)


def _stretch_km(seconds: float | None, metres: float | None, pace_s: float) -> float:
    return metres / 1000 if metres is not None else (seconds or 0) / pace_s


def _blocks_km(blocks: Sequence[session_types.Block], pace_s: float, frame: Frame) -> float:
    """A session served in blocks: each segment at its rendered pace, a jogged or walked
    recovery at `pace_s`, a floated one at its domain's; the last recovery is the
    cool-down's, already counted around the key session."""
    work, recoveries = 0.0, []
    for block in blocks:
        for _ in range(int(block.repeat)):
            for segment in block.segments:
                pace = frame.segment_pace(segment.domain, segment.seconds) or pace_s
                work += _stretch_km(segment.seconds, _metres(segment.metres), pace)
                recovery = segment.recovery
                floated = (frame.segment_pace(recovery.domain, recovery.seconds)
                           if recovery is not None and recovery.domain is not None else None)
                recoveries.append(0.0 if recovery is None else _stretch_km(
                    recovery.seconds, recovery.metres, floated or pace_s))
    return round(AROUND_KEY_KM + work + sum(recoveries[:-1]), 1)


def _metres(value: int | str | None) -> float | None:
    return None if value is None else float(value)


def _portioned(session: dict, week: Week) -> dict:
    """The long run with the portion its week ends it on, if any."""
    segment = week.segment
    if segment is None or segment.domain is None:
        return session
    return {**session, "portion_km": segment.km, "portion_domain": str(segment.domain),
            **({"portion_rising": True} if segment.rising else {})}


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
    served = _served(key, frame)
    estimated = (_blocks_km(served.blocks, pace, frame) if served.blocks is not None
                 else _key_km(served.dose, pace, frame.work_paces.get(key.position, pace)))
    typed = {**session, "key_position": key.position,
             "distance_target_km": km if km is not None else estimated}
    if served.dose is not None:
        for name in ("reps", "rep_seconds", "recovery_seconds"):
            if served.dose.get(name) is not None:
                typed[name] = _int(served.dose.get(name))
    if key.session_type is not None and served.level is not None:
        typed["session_type"], typed["level"] = key.session_type, served.level
    if served.blocks is not None:
        typed["blocks"] = session_types.payload(served.blocks)
        if served.size is not None:
            typed["size"] = served.size
    return typed


def _quality(key: Key) -> bool:
    return key.role != KeyRole.FIRST and key.slot_role != SlotRole.REMINDER


def _days_run(frame: Frame) -> int:
    """The days the week the draft would write runs on: its runs, the race aside, on the
    days left open, a day counting once."""
    open_days = [date for date in frame.open_days
                 if frame.race is None or date != frame.race[0]]
    runs = sum(session["kind"] == "run" and session["workout"] != session_kinds.RACE
               for session in _sessions(frame))
    return min(runs, len(open_days))


def _without(frame: Frame, key: Key) -> Frame:
    return replace(frame, keys=tuple(other for other in frame.keys if other != key))


def _composed(frame: Frame) -> tuple[Frame, list[str]]:
    """The week the draft writes: the trame's, its easy runs placed before a second
    quality, and the evidence of each session it leaves out.

    - a week with the calibration test or a flagship session runs it alone: no second
      quality, an easy long run;
    - a second quality beside a long run ending on a portion: the specific block keeps the
      portion and turns the easier threshold into an easy run, any other phase keeps the
      threshold and runs the long run easy;
    - more quality sessions than the days the week runs leave room for (`WeekRule`): the
      easier threshold goes first, then the others from the last; one left out stays out;
    - the reminder a type keeps for more runs than the week has is served from the type
      of its intent the week allows (`_reminder_at`), or left out without one.
    """
    evidence: list[str] = []
    moderate = next((key for key in frame.keys if key.slot_role == SlotRole.MODERATE), None)
    anchor = next((key for key in frame.keys if key.role in (KeyRole.TEST, KeyRole.FLAGSHIP)),
                  None)
    segment = frame.bound.segment
    portion = segment is not None and segment.domain is not None and frame.race is None
    if anchor is not None:
        named = session_labels.name(anchor.workout)
        if moderate is not None and moderate != anchor:
            frame = _without(frame, moderate)
            evidence.append(text.DRAFT_ANCHOR_ALONE.format(
                title=session_labels.name(moderate.workout), anchor=named))
        if portion:
            frame = replace(frame, bound=replace(frame.bound, segment=None))
            evidence.append(text.DRAFT_LONG_EASY_ANCHOR.format(anchor=named))
    elif moderate is not None and portion:
        if frame.bound.phase == PlanPhase.SPECIFIC:
            frame = _without(frame, moderate)
            evidence.append(text.DRAFT_LONG_CARRIES.format(title=session_labels.name(
                moderate.workout)))
        else:
            frame = replace(frame, bound=replace(frame.bound, segment=None))
            evidence.append(text.DRAFT_SECOND_KEEPS)
    while True:
        quality = [key for key in frame.keys if _quality(key)]
        days = _days_run(frame)
        if len(quality) <= frame.rule.qualities(days):
            break
        left = next((key for key in quality if key.slot_role == SlotRole.MODERATE),
                    quality[-1])
        frame = _without(frame, left)
        evidence.append(text.DRAFT_FREQUENCY.format(
            title=session_labels.name(left.workout), days=days,
            allowed=frame.rule.qualities(days)))
    reminder = next((key for key in frame.keys if key.slot_role == SlotRole.REMINDER), None)
    if reminder is not None:
        days = _days_run(frame)
        served = _reminder_at(frame, reminder, days)
        if served is None:
            frame = _without(frame, reminder)
        elif served != reminder:
            frame = replace(frame, keys=tuple(served if key == reminder else key
                                              for key in frame.keys))
        if served != reminder:
            evidence.append(text.DRAFT_REMINDER.format(days=days))
    return frame, evidence


def _reminder_at(frame: Frame, key: Key, days: int) -> Key | None:
    """The reminder a week of `days` days of running serves: its own when its type allows
    them, else the first type of its intent and phase that does, at the bottom of its
    range; None without one."""
    kind = frame.catalogue.named(key.session_type or "")
    if kind is None or kind.min_runs is None or days >= kind.min_runs:
        return key
    if key.intent is None:
        return None
    other = next((other for other in frame.catalogue.serving(key.intent)
                  if frame.bound.phase in other.phases
                  and (other.min_runs is None or days >= other.min_runs)), None)
    if other is None:
        return None
    size = session_types.size_at(other, 0, frame.catalogue.levels, frame.bound.volume_km)
    if size is None:
        return None
    simple = session_types.repeated(other)
    return replace(key, session_type=other.slug, level=0, size=size,
                   dose=session_types.dose(other, size) if simple else None,
                   blocks=None if simple else session_types.expand(other, size))


def _sessions(frame: Frame) -> list[dict]:
    prefix = frame.week.lower()
    pace = frame.easy_pace_s or DEFAULT_PACE_S
    sessions: list[dict] = []
    keys = [key for key in frame.keys if _quality(key)]
    reminder = next((key for key in frame.keys if key.slot_role == SlotRole.REMINDER), None)
    for index, key in enumerate(keys):
        day = _day(frame.week, KEY_DAYS[index % len(KEY_DAYS)])
        if key.role == KeyRole.TEST:
            sessions.append({**_run(f"{prefix}-test",
                                    text.DRAFT_TEST.format(protocol=fitness_words.test_protocol()),
                                    session_kinds.TEST, day, _test_km(pace),
                                    demanding=session_kinds.BY_SLUG[session_kinds.TEST].demanding,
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
        sessions.append(_portioned(_run(
            f"{prefix}-long", session_labels.name(session_kinds.LONG), session_kinds.LONG,
            _day(frame.week, LONG_DAY), frame.bound.long_run_km, demanding=True,
            priority=SessionPriority.KEY), frame.bound))
    # The trame's volume leaves the race aside, as the taper does: the easy runs share what
    # the other sessions leave of it.
    left = frame.bound.volume_km - sum(session["distance_target_km"] for session in sessions
                                       if session["date"] <= _day(frame.week, 6)
                                       and session["workout"] != session_kinds.RACE)
    if frame.runs is None:
        count = min(max(frame.easy_runs, 1), len(EASY_DAYS))
    else:
        count = min(max(frame.runs - len(sessions), 0), len(EASY_DAYS))
    short = frame.short_jog_km if count > 1 else None
    minimum = frame.easy_min_km
    if short is not None and (left - short) / (count - 1) < minimum:
        # The short jog is the week's last run: it goes when the others cannot all reach
        # the minimum beside it.
        short = None
    if short is not None:
        left -= short
        count -= 1
    # A deload shortens its runs down to the minimum, then runs fewer: a run shorter than
    # it is a day kept for the count, not training.
    while count > 1 and left / count < minimum:
        count -= 1
    long_run = next((session for session in sessions
                     if session["workout"] == session_kinds.LONG), None)
    if count and left < minimum and long_run is not None:
        # The last easy run goes after the long run's length: the long run gives it its
        # minimum when it stays at least as long.
        left = _spared(long_run, left, minimum)
    longest = frame.bound.run_km_max
    if longest is not None and count:
        # A recovery week spreads its volume over more runs rather than one past its longest.
        days = len(EASY_DAYS) - (1 if short is not None else 0)
        count = min(max(count, math.ceil(left / longest)), days)
    easy: list[dict] = []
    if count and (left <= 0 or left < minimum):
        count = 0
    if count:
        easy = [_run(f"{prefix}-easy-{index + 1}", session_labels.name(session_kinds.EASY),
                     session_kinds.EASY, _day(frame.week, EASY_DAYS[index]), each,
                     demanding=False, priority=SessionPriority.SUPPORT)
                for index, each in enumerate(_shares(left, count, longest))]
        if short is not None:
            easy.append(_run(f"{prefix}-easy-{count + 1}", session_labels.name(session_kinds.EASY),
                             session_kinds.EASY, _day(frame.week, EASY_DAYS[count]), short,
                             demanding=False, priority=SessionPriority.SUPPORT))
    # The days left open hold so many runs: the easy runs past them are left out, the
    # short jog first, never lengthening the others.
    room = (len(frame.open_days) * frame.rules.runs_per_day
            - sum(session["kind"] == "run" for session in sessions))
    del easy[max(room, 0):]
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
    if frame.serves_strength:
        sessions += [_strength(frame, index, served)
                     for index, served in enumerate(_strength_served(frame))]
        return sessions
    for session in frame.strength:
        moved = dt.date.fromisoformat(session["date"]) + dt.timedelta(days=7)
        sessions.append({key: value for key, value in session.items()
                         if key != "db_id"}
                        | {"id": f"{prefix}-{session['id'].split('-', 1)[-1]}",
                           "date": moved.isoformat(), "status": SessionStatus.PLANNED})
    return sessions


def _spared(long_run: dict, left: float, minimum: float) -> float:
    """Shorten the long run so an easy run reaches `minimum`, when the long run stays at
    least that long, its portion shortened in proportion; what the easy runs share."""
    km = float(long_run["distance_target_km"])
    shorter = math.floor((km - (minimum - left)) * 10) / 10
    if shorter < minimum:
        return left
    long_run["distance_target_km"] = shorter
    if long_run.get("portion_km"):
        long_run["portion_km"] = math.floor(long_run["portion_km"] * shorter / km * 10) / 10
    return left + km - shorter


def _shares(left: float, count: int, longest: float | None) -> list[float]:
    """`left` km over `count` easy runs: half kilometres, then what remains by tenths on
    the first ones, never past `left`, nor past `longest`."""
    tenths = math.floor(left * 10 + 1e-6)
    cap = None if longest is None else math.floor(longest * 2) * 5
    each = tenths // (5 * count) * 5
    if cap is not None and each >= cap:
        return [cap / 10] * count
    shares = [each] * count
    rest = tenths - each * count
    for index in range(count):
        step = min(5, rest)
        if cap is not None:
            step = min(step, cap - shares[index])
        shares[index] += step
        rest -= step
    return [share / 10 for share in shares]


def _strength_served(frame: Frame) -> list[dict]:
    """What each strength session of the week serves, in the week's order: its title,
    its routine and its modulation (`weekly_plan.STRENGTH_SPEC_SCHEMA`)."""
    week, program = frame.bound.strength, frame.program
    assert week is not None and program is not None and program.serve is not None
    if frame.strength_until is not None and frame.strength_until < iso_week.monday(frame.week):
        return []
    plyometrics = program.habits.plyometrics_per_week
    served = []
    for index in range(week.sessions):
        back = index == 0 and frame.reintroduce
        dose = (StrengthDose.REDUCED if back and week.dose == StrengthDose.FULL
                else week.dose)
        routine = program.serve[dose]
        avoided = set(week.drop_traits) | (set(DAMAGING) if back else set())
        if (StrengthTrait.PLYOMETRIC not in avoided
                and program.carrying(routine, (StrengthTrait.PLYOMETRIC,))):
            if plyometrics > 0:
                plyometrics -= 1
            else:
                avoided.add(StrengthTrait.PLYOMETRIC)
        spec: dict = {"half_dose": True} if dose == StrengthDose.REDUCED else {}
        drop = program.carrying(routine, avoided)
        if drop:
            spec["drop"] = drop
        served.append({"title": program.session(routine)["title"], "routine": routine,
                       "strength": spec})
    return served


def _strength(frame: Frame, index: int, served: dict) -> dict:
    return {"id": f"{frame.week.lower()}-strength-{index + 1}", "title": served["title"],
            "date": _day(frame.week, STRENGTH_DAYS[index % len(STRENGTH_DAYS)]),
            "kind": session_kinds.family(session_kinds.STRENGTH),
            "workout": session_kinds.STRENGTH, "routine": served["routine"],
            "status": SessionStatus.PLANNED,
            "demanding": session_kinds.BY_SLUG[session_kinds.STRENGTH].demanding,
            "priority": SessionPriority.SUPPORT, "strength": served["strength"],
            "sources": list(SOURCES)}


def _in_order(frame: Frame, sessions: list[dict]) -> list[dict]:
    """The strength sessions the search kept, each serving in date order what the week
    serves in its order: the reintroduced one and the plyometrics go first wherever the
    search put them."""
    if not frame.serves_strength:
        return sessions
    kept = sorted((session for session in sessions
                   if session["workout"] == session_kinds.STRENGTH),
                  key=lambda session: (session["date"], session["id"]))
    dressed = {session["id"]: {**session, **served}
               for session, served in zip(kept, _strength_served(frame), strict=False)}
    return [dressed.get(session["id"], session) for session in sessions]


def _placed(frame: Frame, sessions: list[dict]) -> tuple[list[dict], list[dict]]:
    """The sessions on the athlete's days, as the reorganisation's best variant puts
    them, and the ones it leaves out."""
    roles = {key.position: key.slot_role for key in frame.keys if key.slot_role is not None}
    if frame.first_day is not None:
        # A week begun: what was written for a day gone starts on the day of writing, so
        # the search moves it rather than keeping it in the past.
        first = frame.first_day.isoformat()
        sessions = [{**session, "date": max(session["date"], first)} for session in sessions]
    searched = reorganize.items(
        sessions, [], frame.program, frame.effort,
        roles={session["id"]: roles[session["key_position"]] for session in sessions
               if session.get("key_position") in roles},
        pace_s=frame.easy_pace_s or DEFAULT_PACE_S)
    if frame.strength_until is not None:
        searched = [replace(item, latest=frame.strength_until) if item.strength
                    else item for item in searched]
    windows = _windows(frame, sessions)
    searched = [replace(item, earliest=windows[item.id][0], latest=windows[item.id][1])
                if item.id in windows else item for item in searched]
    # The race is on its day: the search places the week around it, never moves it.
    pins = {session["id"]: dt.date.fromisoformat(session["date"]) for session in sessions
            if session["workout"] == session_kinds.RACE}
    request = replace(frame.request, pins={**frame.request.pins, **pins})
    found = reorganize.reorganise(searched, iso_week.dates(frame.week),
                                  frame.first_day or iso_week.monday(frame.week), request,
                                  frame.rules, beside=frame.beside, lighten=True)
    if not found.variants:
        # No placement at all, even lightened: the sessions stay where they were written,
        # those on a closed day left out, never written on it.
        open_days = {date.isoformat() for date in frame.open_days}
        return ([session for session in sessions if session["date"] in open_days],
                [session for session in sessions if session["date"] not in open_days])
    best = found.variants[0]
    placement, dropped = dict(best.placement), set(best.dropped)
    return ([{**session, "date": placement[session["id"]].isoformat()}
             if session["id"] in placement else session
             for session in sessions if session["id"] not in dropped],
            [session for session in sessions if session["id"] in dropped])


def _windows(frame: Frame, sessions: list[dict]) -> dict[str, tuple[dt.date, dt.date]]:
    """The days each session of a type with a window may fall on before the race
    (`session_types.window_dates`): the week only preselects it, the day decides."""
    found = {}
    for session in sessions:
        kind = frame.catalogue.named(session.get("session_type") or "")
        dates = (session_types.window_dates(kind, frame.race_on) if kind is not None
                 else None)
        if dates is not None:
            found[session["id"]] = dates
    return found


def draft(frame: Frame, stamp: str) -> dict:
    """The week's draft, as a first revision written at `stamp`."""
    frame, composed = _composed(frame)
    written = _sessions(frame)
    placed, dropped = _placed(frame, written)
    sessions = sorted(_in_order(frame, placed),
                      key=lambda session: (session["date"], session["id"]))
    cancelled = _held(frame, sessions)
    runs = [session for session in sessions
            if session["kind"] == "run" and session["status"] != SessionStatus.CANCELLED]
    summed = round(sum(session.get("distance_target_km") or 0 for session in runs)
                   - race_km(runs), 1)
    volume = min(frame.bound.volume_km, summed)
    evidence = [text.DRAFT_EVIDENCE.format(week=frame.week), *composed]
    if summed > frame.bound.volume_km + VOLUME_GAP_KM:
        evidence.append(text.DRAFT_ABOVE.format(summed=summed, bound=frame.bound.volume_km))
    elif frame.bound.volume_km - summed > VOLUME_DEFICIT_KM:
        evidence.append(text.DRAFT_DEFICIT.format(
            missing=round(frame.bound.volume_km - summed, 1)))
    if frame.serves_strength and frame.reintroduce and any(
            session["workout"] == session_kinds.STRENGTH for session in sessions):
        evidence.append(text.DRAFT_STRENGTH_BACK.format(day=frame.last_strength)
                        if frame.last_strength is not None else text.DRAFT_STRENGTH_FIRST)
    evidence += cancelled
    fewer = (frame.runs or 0) - len([session for session in written
                                     if session["kind"] == "run"])
    if frame.runs is not None and fewer > 0:
        evidence.append(text.DRAFT_FEWER_RUNS.format(
            runs=frame.runs, fewer=fewer,
            minutes=rulebook.current().parameters.easy_min_minutes))
    shape = week_shape.of(sessions)
    if shape.long_runs and not shape.easy_runs and frame.race is None:
        evidence.append(text.DRAFT_NO_EASY.format(
            minutes=rulebook.current().parameters.easy_min_minutes))
    windows = _windows(frame, dropped)
    if windows:
        evidence += [text.DRAFT_WINDOW.format(title=session["title"], first=windows[session["id"]][0],
                                              last=windows[session["id"]][1])
                     for session in dropped if session["id"] in windows]
    dropped = [session for session in dropped if session["id"] not in windows]
    if dropped:
        evidence.append(text.DRAFT_DROPPED.format(sessions=", ".join(
            f"{session['title']} ({session['id']})" for session in dropped)))
    revision: dict = {
        "revision": 1, "computed_at": stamp, "reason": text.DRAFT_REASON.format(week=frame.week),
        "evidence": evidence, "constraints": [], "sessions": sessions,
    }
    if runs:
        revision["volume_target_km"] = max(volume, 1.0)
    return revision


def _held(frame: Frame, sessions: list[dict]) -> list[str]:
    """Cancel, in place, every quality session inside a hold, which the gate refuses;
    return the evidence that says so, each hold's fact copied as the gate asks."""
    evidence: list[str] = []
    for session in sessions:
        if not is_quality(session):
            continue
        hold = next((hold for hold in frame.holds
                     if hold.start.isoformat() <= session["date"] <= hold.end.isoformat()),
                    None)
        if hold is not None:
            session["status"] = SessionStatus.CANCELLED
            evidence += [text.DRAFT_HELD.format(title=session["title"],
                                                day=dt.date.fromisoformat(session["date"]),
                                                rule=hold.rule, end=hold.end), hold.fact]
    return evidence


def without_past(revision: dict, written_on: dt.date) -> dict:
    """The draft as the planner writes it on `written_on`: a session dated before that
    day, which nobody can run any more, is written cancelled, and the evidence says so.
    The volume target stays: what was run in those days belongs to the week."""
    day = written_on.isoformat()
    past = {session["id"] for session in revision["sessions"]
            if session["date"] < day and session["status"] != SessionStatus.CANCELLED}
    if not past:
        return revision
    sessions = [{**session, "status": SessionStatus.CANCELLED} if session["id"] in past
                else session for session in revision["sessions"]]
    titles = ", ".join(session["title"] for session in sessions if session["id"] in past)
    return {**revision, "sessions": sessions,
            "evidence": [*revision["evidence"], text.DRAFT_PAST.format(sessions=titles)]}


#: The easy runs a week has when the week before says nothing.
EASY_RUNS = 2


def _previous(store: Any, week: str) -> list[dict]:
    """The live sessions of the week before's active revision."""
    return live(store, iso_week.shift(week, -1))


def live(store: Any, week: str) -> list[dict]:
    """The live sessions of `week`'s active revision; none before it is written."""
    plan = store.load_plan(week)
    if plan is None:
        return []
    return [session for session in active(plan)["sessions"]
            if session.get("status") != SessionStatus.CANCELLED]


def _program() -> Program | None:
    try:
        return strength_program.load(paths.vault_root())
    except strength_program.ProgramError:
        return None


def _work_paces(keys: list[Key], trame: Trame, pacing: Pacing) -> dict[int, float]:
    """The middle of each key session's rendered pace band, by position."""
    paces = {}
    for key in keys:
        rendered = pacing.key(key, trame)
        if rendered is not None and rendered.pace_s is not None:
            paces[key.position] = (rendered.pace_s.low + rendered.pace_s.high) / 2
    return paces


def _segment_pace(pacing: Pacing, trame: Trame, week: str
                  ) -> Callable[[PaceDomain, float | None], float | None]:
    """The middle of a segment's rendered pace band in `week`, from its domain."""
    def pace(domain: PaceDomain, seconds: float | None) -> float | None:
        rendered = pacing.segment(domain, trame, week, seconds)
        if rendered is None or rendered.pace_s is None:
            return None
        return (rendered.pace_s.low + rendered.pace_s.high) / 2
    return pace


def frame(store: Any, week: str, today: dt.date,
          version: CycleVersion | None = None) -> Frame | None:
    """The frame of `week`'s draft, read from the store; from the taken version that holds
    the week, else from `version` (a forecast or a proposal); None when neither holds it."""
    version = store.cycle_for_week(week) or version
    bound = version.week(week) if version is not None else None
    if version is None or bound is None:
        return None
    book = rulebook.current()
    program = _program()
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
    pacing = cycle_report.pacing(store, goal.goal if goal is not None else None)
    race = None
    if goal is not None and iso_week.of(goal.on) == week:
        race = (goal.on, goal.run_km, goal.name or session_labels.name(session_kinds.RACE))
    strength = bound.strength
    until = None
    if strength is not None and strength.last_days_before_race and goal is not None:
        latest = goal.on - dt.timedelta(days=strength.last_days_before_race)
        until = latest if latest <= dates[-1] else None
    ledgered = ledger.parse_ledger(store)
    last = None
    if strength is not None and program is not None:
        last = max((row.date for row in ledgered
                    if row.type == session_kinds.STRENGTH and row.date < dates[0]), default=None)
    rows = [row for row in ledgered if row.date <= today]
    zones = [zone.slug for zone in ledger.pain_zones(store)]
    deloads, _, _ = triggered_deload.current(store, rows, zones, today)
    holds = pain_rules.quality_holds(rows, store.daily_rows(), zones, deloads, today)
    back = (program is not None and strength is not None
            and (last is None
                 or (dates[0] - last).days >= program.habits.reintroduce_after_days))
    from redline.analysis import expected_rpe
    config = expected_rpe.settings()
    effort = (functools.partial(expected_rpe.history(store, ledgered, config).planned, day=today)
              if config is not None else None)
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
                         hard_before_long=runs is None or runs >= rule.hard_apart_from_runs,
                         placement=program.placement if program else strength_program.FREE),
        program, race,
        cycle_model.firsts_due(version.trame, week, cycle_inputs.firsts_done(store)), runs,
        rule.short_jog_km(runs, version.trame.hypotheses.easy_pace_s),
        _work_paces(version.keys_of(week), version.trame, pacing),
        _segment_pace(pacing, version.trame, week), until, last, back, tuple(holds),
        parameters.easy_min_minutes * 60 / (version.trame.hypotheses.easy_pace_s
                                            or DEFAULT_PACE_S),
        reorganize.neighbours(week, before, live(store, iso_week.shift(week, 1))),
        rule=rule,
        first_day=today if today > dates[0] else None,
        race_on=goal.on if goal is not None else None,
        effort=effort)
