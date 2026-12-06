"""Progression: how a dose moves from one exposure to the next, declared and auditable.

One engine serves every family of sessions that should progress: a strength exercise, a
threshold session, the carbohydrate target of a long run, the easy volume the gate opens.
A family declares, as data, the method:

- its **ladder**: the dose variables in the order they move, and whether a variable
  returns to its minimum when the next one steps up (double progression);
- its **criteria**: what an exposure must show, each read from typed signals, each with
  what its failure calls for (hold or step down);
- its **rule**: ordered clauses mapping the verdicts of the latest exposures to a move;
- the **vetoes** that stop a rise whatever the rule says.

A lineage is one thing followed from exposure to exposure (an exercise, a workout, the
fuelling of long runs). It names its family and gives the bounds and steps of each ladder
variable, plus the fixed parameters its criteria refer to.

The engine (`redline.analysis.progression`) turns a lineage's history into a proposal
that cites the clause, the verdicts and the facts behind them. A rise never passes a veto,
and a reading that was not taken never passes a criterion.
"""

from __future__ import annotations

import datetime as dt
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import formats, session_kinds
from .errors import ConfigError
from .schema import Field, Schema, SchemaError
from .schema import field as spec

DEFAULT = Path(__file__).with_name("progression.default.toml")


class Move(StrEnum):
    UP = "up"
    HOLD = "hold"
    DOWN = "down"


class Verdict(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    #: A reading the criterion needs was not taken, or is not in yet.
    UNKNOWN = "unknown"


class RiseOutcome(StrEnum):
    """What followed a session run one step above the dose before it."""

    TOLERATED = "tolerated"
    FAILED = "failed"
    #: A criterion that calls for a step down failed.
    HARMED = "harmed"
    #: Not attributable: disrupted, another lineage rose the same week, or a reading the
    #: verdict needs was not taken.
    UNREAD = "unread"


class Severity(StrEnum):
    """What the failure of a criterion calls for on its own."""

    HOLD = "hold"
    DOWN = "down"


class StepMode(StrEnum):
    """How far one step of a variable goes."""

    #: Exactly one step: the equipment or the format fixes it (a 2 kg dumbbell, one rep).
    EXACT = "exact"
    #: Any value up to one step: a ceiling, the prescriber picks within it.
    AT_MOST = "at_most"
    #: The rule grants a direction only; the magnitude is the prescriber's.
    FREE = "free"


class Direction(StrEnum):
    """Which way a ladder variable moves to make the session harder."""

    UP = "up"
    #: A shorter recovery: the value falls as the dose rises.
    DOWN = "down"


class Unit(StrEnum):
    """What one exposure of the family is."""

    SESSION = "session"
    WEEK = "week"


class Anchor(StrEnum):
    """Which dose of the latest exposure the next step starts from."""

    #: What was done when it is known, else what was prescribed.
    PERFORMED = "performed"
    PRESCRIBED = "prescribed"


class Signal(StrEnum):
    """The typed readings an exposure can carry, computed from the ledger."""

    SESSION_RPE = "session_rpe"
    #: The declared RPE minus the top of the range the dose run expects
    #: (`redline.analysis.expected_rpe`): above zero, the session cost more than its dose.
    RPE_OVER_RANGE = "rpe_over_range"
    #: The execution gaps the debrief verdict owes to the athlete (repetitions faster than
    #: their pace, a run above its prescription).
    EXECUTION_GAPS = "execution_gaps"
    #: Whole repetitions still possible at the same effort when the session stopped.
    RESERVE_REPS = "reserve_reps"
    #: The fewest repetitions of the working sets, every side counted apart.
    SET_REPS_MIN = "set_reps_min"
    #: The athlete's 0-10 difficulty of one exercise.
    DIFFICULTY = "difficulty"
    #: Peak pain during or right after the exposure, one reading per watched zone.
    EFFORT_PAIN = "effort_pain"
    #: Peak effort pain of the runs that follow the exposure, one reading per zone.
    FOLLOWING_PAIN = "following_pain"
    #: The next morning's wake trace minus the zone's rest baseline.
    WAKE_ABOVE_BASE = "wake_above_base"
    GUT_SYMPTOMS = "gut_symptoms"
    CARBS_TAKEN = "carbs_taken"
    #: The boxes of the gate, read over a closed week.
    WEEK_EFFORT_PEAK = "week_effort_peak"
    WEEK_PEAK_RISE = "week_peak_rise"
    WEEK_WAKES_ABOVE_BASE = "week_wakes_above_base"
    WEEK_WAKE_RISING = "week_wake_rising"
    WEEK_PERSISTENT_WAKES = "week_persistent_wakes"
    WEEK_EASY_HR_DRIFTS = "week_easy_hr_drifts"
    WEEK_SLEEP_DEBT = "week_sleep_debt"


class VetoKind(StrEnum):
    """A state outside the lineage that stops a rise."""

    #: The gate (rule po) did not open this week.
    GATE = "gate"
    #: Rules n3 and n4 removed quality.
    QUALITY_HOLD = "quality_hold"
    #: The weeks before a typed race.
    TAPER = "taper"
    #: A week its cycle plans low: a deload, a recovery or a rebuild (rule n2).
    ASSIMILATION = "assimilation"
    #: The week's rise budget is spent (rule n1, one change at a time in a routine).
    BUDGET = "budget"


class Disruption(StrEnum):
    """Why an exposure says little about the dose: a cause outside the training."""

    ILLNESS = "illness"
    HEAT = "heat"
    SCHEDULE = "schedule"
    EQUIPMENT = "equipment"
    TERRAIN = "terrain"
    OTHER = "other"


@dataclass(frozen=True)
class Dose:
    """A point of a ladder: one value per variable, in the ladder's order."""

    values: tuple[tuple[str, float], ...]

    @classmethod
    def of(cls, **values: float) -> Dose:
        return cls(tuple(values.items()))

    def get(self, name: str) -> float | None:
        return dict(self.values).get(name)

    def with_value(self, name: str, value: float) -> Dose:
        return Dose(tuple((key, value if key == name else current)
                          for key, current in self.values))

    def __str__(self) -> str:
        return ", ".join(f"{name}={value:g}" for name, value in self.values)


@dataclass(frozen=True)
class Variable:
    """A ladder variable as the family declares it: its place and its behaviour."""

    name: str
    mode: StepMode = StepMode.EXACT
    #: On a carry, the variable goes back to its easiest value (reps to their minimum
    #: after a load rise); otherwise it stays where it is (a ceiling of effort once raised).
    resets: bool = True
    direction: Direction = Direction.UP


@dataclass(frozen=True)
class Bound:
    """A lineage's range and step for one variable."""

    minimum: float
    maximum: float
    step: float


@dataclass(frozen=True)
class Reading:
    """One reading of an exposure. `value` None: expected, but not taken (yet)."""

    signal: Signal
    value: float | None
    #: A watched zone for a pain reading, empty otherwise.
    scope: str = ""
    #: The ledger fact the value comes from, cited by the proposal.
    fact: str = ""


@dataclass(frozen=True)
class Exposure:
    """One occurrence of a lineage, and what it showed."""

    on: dt.date
    prescribed: Dose | None
    performed: Dose | None
    readings: tuple[Reading, ...] = ()
    disrupted: Disruption | None = None

    def readings_of(self, signal: Signal) -> tuple[Reading, ...]:
        return tuple(reading for reading in self.readings if reading.signal == signal)

    def dose(self, anchor: Anchor) -> Dose | None:
        if anchor == Anchor.PERFORMED and self.performed is not None:
            return self.performed
        return self.prescribed


class Side(StrEnum):
    AT_MOST = "at_most"
    AT_LEAST = "at_least"


@dataclass(frozen=True)
class Criterion:
    """A test on one signal. Its threshold is a number, or the name of a dose variable
    or lineage parameter (`ref`), so that "RPE within the band" reads the band of the
    dose that was run."""

    id: str
    signal: Signal
    side: Side
    threshold: float | None = None
    ref: str | None = None
    severity: Severity = Severity.HOLD


@dataclass(frozen=True)
class Clause:
    """One line of a rule: a condition on the latest verdicts, and the move it gives.

    Exactly one condition is set. `passes_in_a_row` counts the latest exposures at the
    current dose where every criterion passed; `fails_in_a_row` the latest exposures
    with at least one failure, whatever their dose.
    """

    id: str
    move: Move
    fails_at_least: int | None = None
    severe: bool = False
    unknowns_at_least: int | None = None
    passes_in_a_row: int | None = None
    fails_in_a_row: int | None = None


@dataclass(frozen=True)
class Family:
    slug: str
    unit: Unit
    ladder: tuple[Variable, ...]
    criteria: tuple[Criterion, ...]
    rule: tuple[Clause, ...]
    #: Signals an exposure must carry, known, to count as evidence at all.
    requires: tuple[Signal, ...] = ()
    vetoes: tuple[VetoKind, ...] = ()
    anchor: Anchor = Anchor.PERFORMED
    #: Steps down from the last tolerated dose when the lineage comes back after a gap.
    reentry_steps: int = 1


@dataclass(frozen=True)
class Lineage:
    """One thing followed from exposure to exposure, in its family."""

    slug: str
    family: str
    bounds: tuple[tuple[str, Bound], ...]
    parameters: tuple[tuple[str, float], ...] = ()
    #: Lineages of one group share a rise budget (one exercise of a routine at a time).
    group: str = ""
    #: The intent a run lineage follows (`session_kinds.KEY_WORKOUTS`); empty for an
    #: exercise or the fuelling. Its level's bounds are the catalogue's.
    intent: str = ""

    def bound(self, name: str) -> Bound | None:
        return dict(self.bounds).get(name)

    def parameter(self, name: str) -> float | None:
        return dict(self.parameters).get(name)


@dataclass(frozen=True)
class Veto:
    """An active veto, as computed by the rule that owns it."""

    kind: VetoKind
    rule: str
    fact: str


@dataclass(frozen=True)
class Judgement:
    """One criterion judged on one exposure."""

    criterion: str
    verdict: Verdict
    severity: Severity
    #: The worst reading, as compared, and the threshold it was compared with.
    value: float | None = None
    threshold: float | None = None
    fact: str = ""


@dataclass(frozen=True)
class Proposal:
    """The next dose of a lineage, with everything that authorises it."""

    lineage: str
    family: str
    #: What the rule alone said, before any veto.
    rule_move: Move
    move: Move
    clause: str
    anchor: Dose | None
    dose: Dose | None
    #: The highest dose a plan may prescribe; None when nothing bounds it.
    ceiling: Dose | None
    judgements: tuple[Judgement, ...] = ()
    vetoes: tuple[Veto, ...] = ()
    #: Signals to ask for: the exposure cannot count until they are read.
    missing: tuple[Signal, ...] = ()
    #: Exposures that carried no required reading, left out of the evidence.
    unread: tuple[dt.date, ...] = ()
    #: The lineage comes back after a gap: the dose steps down, never up.
    reentry: bool = False
    #: The newest evidence is older than the transition window, while sessions were done
    #: since without their reading: it decides no move, the dose holds.
    stale: bool = False
    #: The rule's move fell off the ladder: a rise needs a new exercise or range, a step
    #: down an easier variant.
    ladder_end: bool = False
    #: Consecutive passes at the current dose, what the rise budget favours.
    streak: int = 0
    evidence: tuple[dt.date, ...] = field(default=())


THRESHOLDS = ("at_most", "at_least", "at_most_ref", "at_least_ref")


def _criterion_check(data: dict) -> list[str]:
    stated = [name for name in THRESHOLDS if data.get(name) is not None]
    return [] if len(stated) == 1 else [
        f"a criterion states exactly one threshold ({', '.join(THRESHOLDS)})"]


def _clause_check(data: dict) -> list[str]:
    conditions = [name for name in CONDITIONS if data.get(name) not in (None, False)]
    return [] if len(conditions) == 1 else [
        f"a clause states exactly one condition ({', '.join(CONDITIONS)})"]


CONDITIONS = ("fails_at_least", "severe", "unknowns_at_least", "passes_in_a_row",
              "fails_in_a_row")

FAMILY_SCHEMA = Schema("[[families]]", [
    spec("slug", str, pattern=formats.SLUG),
    spec("unit", str, choices=tuple(Unit)),
    spec("anchor", str, required=False, choices=tuple(Anchor)),
    spec("reentry_steps", int, required=False, minimum=0, maximum=4),
    spec("requires", list, required=False, item=spec("signal", str, choices=tuple(Signal))),
    spec("vetoes", list, required=False, item=spec("veto", str, choices=tuple(VetoKind))),
    spec("ladder", list, maximum=4, item=spec("variable", dict, schema=Schema(
        "[[families.ladder]]", [
            spec("name", str, pattern=r"[a-z][a-z0-9_]{0,39}"),
            spec("mode", str, required=False, choices=tuple(StepMode)),
            spec("resets", bool, required=False),
            spec("direction", str, required=False, choices=tuple(Direction)),
        ]))),
    spec("criteria", list, minimum=1, maximum=12, item=spec("criterion", dict, schema=Schema(
        "[[families.criteria]]", [
            spec("id", str, pattern=formats.SLUG),
            spec("signal", str, choices=tuple(Signal)),
            spec("at_most", float, required=False),
            spec("at_least", float, required=False),
            spec("at_most_ref", str, required=False, pattern=r"[a-z][a-z0-9_]{0,39}",
                 note="a dose variable or a lineage parameter"),
            spec("at_least_ref", str, required=False, pattern=r"[a-z][a-z0-9_]{0,39}",
                 note="a dose variable or a lineage parameter"),
            spec("severity", str, required=False, choices=tuple(Severity)),
        ], check=_criterion_check))),
    spec("rule", list, minimum=1, maximum=8, item=spec("clause", dict, schema=Schema(
        "[[families.rule]]", [
            spec("id", str, pattern=formats.SLUG),
            spec("move", str, choices=tuple(Move)),
            spec("fails_at_least", int, required=False, minimum=1, maximum=12),
            spec("severe", bool, required=False),
            spec("unknowns_at_least", int, required=False, minimum=1, maximum=12),
            spec("passes_in_a_row", int, required=False, minimum=1, maximum=8),
            spec("fails_in_a_row", int, required=False, minimum=1, maximum=8),
        ], check=_clause_check))),
])
DECLARATION_SCHEMA = Schema("progression.toml", [
    spec("families", list, minimum=1, maximum=24,
         item=spec("family", dict, schema=FAMILY_SCHEMA)),
])


class DeclarationError(ConfigError):
    """Unreadable or non-conforming progression declaration."""


def _criterion(data: dict) -> Criterion:
    name = next(name for name in THRESHOLDS if data.get(name) is not None)
    value = data[name]
    return Criterion(
        id=data["id"], signal=Signal(data["signal"]), side=Side(name.removesuffix("_ref")),
        threshold=None if name.endswith("_ref") else float(value),
        ref=value if name.endswith("_ref") else None,
        severity=Severity(data.get("severity") or Severity.HOLD))


def _family(data: dict) -> Family:
    return Family(
        slug=data["slug"], unit=Unit(data["unit"]),
        ladder=tuple(Variable(item["name"], StepMode(item.get("mode") or StepMode.EXACT),
                              item.get("resets", True),
                              Direction(item.get("direction") or Direction.UP))
                     for item in data["ladder"]),
        criteria=tuple(_criterion(item) for item in data["criteria"]),
        rule=tuple(Clause(id=item["id"], move=Move(item["move"]),
                          **{name: item[name] for name in CONDITIONS if name in item})
                   for item in data["rule"]),
        requires=tuple(Signal(item) for item in data.get("requires") or ()),
        vetoes=tuple(VetoKind(item) for item in data.get("vetoes") or ()),
        anchor=Anchor(data.get("anchor") or Anchor.PERFORMED),
        reentry_steps=data.get("reentry_steps", 1),
    )


def parse(text: str, source: Path) -> dict[str, Family]:
    """The families of a declaration, by slug. Every problem is reported at once."""
    try:
        payload = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise DeclarationError(f"{source} unreadable: {exc}") from None
    try:
        DECLARATION_SCHEMA.validate(payload, str(source))
    except SchemaError as exc:
        raise DeclarationError(str(exc)) from None
    families = [_family(item) for item in payload["families"]]
    slugs = [family.slug for family in families]
    if doubled := sorted({slug for slug in slugs if slugs.count(slug) > 1}):
        raise DeclarationError(f"{source}: duplicate family: {', '.join(doubled)}")
    return {family.slug: family for family in families}


@lru_cache(maxsize=1)
def default() -> dict[str, Family]:
    """The engine's generic families; an instance replaces them as a whole."""
    return parse(DEFAULT.read_text(encoding="utf-8"), DEFAULT)


# ------------------------------------------------------------------ the instance's lineages

#: The family an exercise sheet follows, by the measure of its dose (`dose.MEASURES`).
#: A sheet whose measure has no family here (`amrap`) cannot be a lineage.
STRENGTH_FAMILIES = {"reps": "strength-reps", "time": "strength-time",
                     "contacts": "strength-contacts"}

#: The families a run lineage may follow: its dose is typed on the planned session.
RUN_FAMILIES = ("intervals",)
#: The one variable of a run lineage: its intent's level.
LEVEL = "level"

#: The family of gut training: one lineage at most, the carbohydrate target of a fuelled
#: session, whatever its kind.
FUELLING_FAMILY = "fuelling"

#: Every family a declared lineage may follow.
LINEAGE_FAMILIES = (*STRENGTH_FAMILIES.values(), *RUN_FAMILIES, FUELLING_FAMILY)

#: The lineage parameters the criteria cite (`at_most_ref`), from `[progression]` and the
#: effort-pain scale of the rulebook.
PROGRESS_UP_TO = "difficulty_progress_up_to"
REGRESS_ABOVE = "difficulty_regress_above"
PAIN_CAP = "pain_cap"
RESERVE_MIN = "reserve_min"
FOLLOWING_PAIN_MAX = "following_pain_max"
GUT_MAX = "gut_max"


@dataclass(frozen=True)
class Lineages:
    """The `[progression]` table of the instance's `rulebook.toml`, parsed, joined by the
    exercise lineages the strength program declares on its exercises (`with_exercises`)."""

    lineages: tuple[Lineage, ...] = ()
    #: Rises the lineages of one group may take in one week.
    rises_per_group_week: int = 1
    #: The parameters every lineage's criteria cite; empty without a `[progression]` table.
    parameters: tuple[tuple[str, float], ...] = ()

    def of(self, slug: str) -> Lineage | None:
        return next((lineage for lineage in self.lineages if lineage.slug == slug), None)

    @property
    def exercises(self) -> tuple[Lineage, ...]:
        """The lineages that follow an exercise sheet: a strength family."""
        return tuple(lineage for lineage in self.lineages
                     if lineage.family in STRENGTH_FAMILIES.values())

    def with_exercises(self, entries: Mapping[str, Mapping[str, Any]]) -> Lineages:
        """These lineages joined by the exercise lineages of the strength program, keyed
        by exercise slug, each an entry of `exercise_lineage_schema`. Raises
        DeclarationError naming every problem."""
        if not entries:
            return self
        if not self.parameters:
            raise DeclarationError("an exercise lineage needs the [progression] table of the "
                                   "rulebook, whose parameters its criteria cite")
        problems, built = [], []
        for slug, entry in entries.items():
            if entry["family"] not in STRENGTH_FAMILIES.values():
                problems.append(f"lineage {slug}: an exercise follows a strength family "
                                f"({', '.join(STRENGTH_FAMILIES.values())})")
                continue
            lineage, found = _lineage({"slug": slug, **entry}, default(), self.parameters)
            built.append(lineage)
            problems.extend(found)
        taken = {lineage.slug for lineage in self.lineages}
        problems += [f"lineage {lineage.slug} declared twice" for lineage in built
                     if lineage.slug in taken]
        if problems:
            raise DeclarationError("\n  - ".join(["exercise lineages:", *problems]))
        return replace(self, lineages=(*self.lineages, *built))

    def fuelling(self) -> Lineage | None:
        """The gut-training lineage, when the instance declares one."""
        return next((lineage for lineage in self.lineages
                     if lineage.family == FUELLING_FAMILY), None)


def leveled(lineage: Lineage, levels: int) -> Lineage:
    """A run lineage with its level bounded by the catalogue's scale, from 0 to `levels`."""
    return replace(lineage, bounds=((LEVEL, Bound(0, levels, 1)),))


def _bound_check(data: dict) -> list[str]:
    problems = []
    if data["minimum"] > data["maximum"]:
        problems.append(f"minimum {data['minimum']:g} is above maximum {data['maximum']:g}")
    if data["step"] <= 0:
        problems.append(f"step {data['step']:g} must be positive")
    return problems


def _lineage_variables() -> tuple[str, ...]:
    """Every ladder variable a declared lineage may bound, in their declared order."""
    families = default()
    return tuple(dict.fromkeys(variable.name
                               for slug in LINEAGE_FAMILIES
                               for variable in families[slug].ladder))


def _bounds(where: str) -> list[Field]:
    bound = [spec(item.name, float) for item in fields(Bound)]
    return [spec(name, dict, required=False,
                 schema=Schema(f"{where}.{name}", bound, check=_bound_check))
            for name in _lineage_variables()]


@lru_cache(maxsize=1)
def exercise_lineage_schema() -> Schema:
    """The lineage an exercise of the strength program declares on itself: its family,
    its group, and the range and step of each variable."""
    return Schema("exercise progression", [
        spec("family", str, choices=tuple(STRENGTH_FAMILIES.values())),
        spec("group", str, required=False, pattern=formats.SLUG,
             note="lineages of one group share the weekly rise budget"),
        *_bounds("exercise progression"),
    ])


@lru_cache(maxsize=1)
def _lineages_schema() -> Schema:
    entry = Schema("[[progression.lineages]]", [
        spec("slug", str, pattern=formats.SLUG),
        spec("family", str, choices=LINEAGE_FAMILIES),
        spec("intent", str, required=False, choices=tuple(session_kinds.KEY_WORKOUTS),
             note="the intent whose level a run lineage follows; a run family only"),
        spec("group", str, required=False, pattern=formats.SLUG,
             note="lineages of one group share the weekly rise budget"),
        *_bounds("[[progression.lineages]]"),
    ])
    return Schema("[progression]", [
        spec("rises_per_group_week", int, minimum=0, maximum=7),
        spec(PROGRESS_UP_TO, int, minimum=0, maximum=10,
             note="a difficulty at or below this lets a hold rise"),
        spec(REGRESS_ABOVE, int, minimum=0, maximum=10,
             note="a difficulty above this steps the exercise back"),
        spec(RESERVE_MIN, int, required=False, minimum=0, maximum=5,
             note="whole repetitions a quality session keeps in reserve; with a run lineage"),
        spec(FOLLOWING_PAIN_MAX, float, required=False, minimum=0, maximum=10,
             note="effort pain the runs after a quality session may reach; with a run "
                  "lineage"),
        spec(GUT_MAX, float, required=False, minimum=0, maximum=10,
             note="gut symptoms a fuelled session may leave for the next target to rise; "
                  "with a fuelling lineage"),
        spec("lineages", list, maximum=60, item=spec("lineage", dict, schema=entry)),
    ])


def _lineage(entry: dict, families: dict[str, Family],
             parameters: tuple[tuple[str, float], ...]) -> tuple[Lineage, list[str]]:
    family = families[entry["family"]]
    ladder = {variable.name for variable in family.ladder}
    bounds = tuple((name, Bound(**{key: float(value) for key, value in entry[name].items()}))
                   for name in _lineage_variables() if entry.get(name) is not None)
    where = f"lineage {entry['slug']}"
    problems = [f"{where}: {name} is not a variable of {family.slug} "
                f"({', '.join(sorted(ladder))})"
                for name, _ in bounds if name not in ladder]
    first = family.ladder[0]
    run = family.slug in RUN_FAMILIES
    if run and bounds:
        problems.append(f"{where}: a run lineage's level is bounded by the catalogue of "
                        "session types; declare no bound")
    elif not run and first.mode != StepMode.FREE and first.name not in dict(bounds):
        problems.append(f"{where}: {family.slug} moves {first.name} first, which it bounds")
    if run != bool(entry.get("intent")):
        problems.append(f"{where}: a run lineage names the intent it follows, and only it")
    return Lineage(entry["slug"], family.slug, bounds, parameters,
                   entry.get("group") or "", entry.get("intent") or ""), problems


def parse_lineages(raw: dict | None, pain_cap: float) -> Lineages:
    """The `[progression]` table, or none declared. Every problem is reported at once."""
    if raw is None:
        return Lineages()
    try:
        clean = _lineages_schema().validate(raw)
    except SchemaError as exc:
        raise DeclarationError("\n  - ".join(["[progression]:", *exc.problems])) from None
    problems = []
    if clean[PROGRESS_UP_TO] > clean[REGRESS_ABOVE]:
        problems.append(f"{PROGRESS_UP_TO} {clean[PROGRESS_UP_TO]} is above "
                        f"{REGRESS_ABOVE} {clean[REGRESS_ABOVE]}")
    parameters = ((PROGRESS_UP_TO, float(clean[PROGRESS_UP_TO])),
                  (REGRESS_ABOVE, float(clean[REGRESS_ABOVE])), (PAIN_CAP, pain_cap),
                  *((name, float(clean[name]))
                    for name in (RESERVE_MIN, FOLLOWING_PAIN_MAX, GUT_MAX)
                    if clean.get(name) is not None))
    if any(entry["family"] in RUN_FAMILIES for entry in clean["lineages"]) and any(
            clean.get(name) is None for name in (RESERVE_MIN, FOLLOWING_PAIN_MAX)):
        problems.append(f"a run lineage needs {RESERVE_MIN} and {FOLLOWING_PAIN_MAX}")
    fuelled = [entry for entry in clean["lineages"] if entry["family"] == FUELLING_FAMILY]
    if fuelled and clean.get(GUT_MAX) is None:
        problems.append(f"a fuelling lineage needs {GUT_MAX}")
    if len(fuelled) > 1:
        problems.append("one fuelling lineage at most: the gut is trained once")
    problems += [f"lineage {entry['slug']}: an exercise lineage is declared on its exercise, "
                 "in the strength program (strength.toml)" for entry in clean["lineages"]
                 if entry["family"] in STRENGTH_FAMILIES.values()]
    built = []
    for entry in clean["lineages"]:
        lineage, found = _lineage(entry, default(), parameters)
        built.append(lineage)
        problems.extend(found)
    slugs = [lineage.slug for lineage in built]
    if doubled := sorted({slug for slug in slugs if slugs.count(slug) > 1}):
        problems.append(f"duplicate lineage: {', '.join(doubled)}")
    if problems:
        raise DeclarationError("\n  - ".join(["[progression]:", *problems]))
    return Lineages(tuple(built), clean["rises_per_group_week"], parameters)
