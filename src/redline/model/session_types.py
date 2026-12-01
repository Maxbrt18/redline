"""Session types: the catalogue of quality sessions a plan may serve, version 1.

A type is a declared format serving one intent (`SessionIntent`), with a fatigue class:
- its blocks, each repeating its segments; a segment runs for seconds or metres at an
  effort domain (`PaceDomain`), never at a pace, and is recovered by a jog, a walk, or a
  float at a domain for the alternations run without stopping;
- exactly one free parameter, its size (`SizeUnit`): the repetitions of one block, the
  metres of one segment, or the minutes of fast volume, written `"size"` where it goes;
  everything else in the form is fixed, and a fixed form has no size at all;
- its conditions: the phases it belongs to, its window in days before the race, the goal
  race distances it serves, the weekly volume it needs;
- its control: the RPE aimed at, the reserve kept, the RPE that stops it.

What progresses is an intent's level, on the catalogue's one scale from 0 to `levels`;
each type translates the level into its own size (`size_at`), so serving another type of
the same intent keeps the level reached. A fixed form is served from its entry level.

A key session is served as a type `eligible` for its slot: its intent, phase, window,
race, weekly volume and entry level. A type of one repeated segment (`repeated`) is
carried by a planned session's dose (`dose`); any other is carried as its blocks expanded
at its size (`expand`), frozen with the plan as a payload (`payload`, `blocks_of`), so a
later catalogue never changes a plan taken.

An instance declares its own `session_types.toml` at its vault root, which replaces the
engine's as a whole; `version` says which format it follows.
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Literal

from . import formats
from .cycle_templates import PREPARATION_PHASES, Range
from .errors import ConfigError
from .progression import Dose
from .schema import Field, Schema, SchemaError, field
from .vocabulary import (
    FatigueClass,
    PaceDomain,
    PlanPhase,
    RecoveryKind,
    SessionIntent,
    SizeUnit,
)

DEFAULT = Path(__file__).with_name("session_types.default.toml")
INSTANCE_NAME = "session_types.toml"
VERSION = 1
#: Where a type's size goes: one block's `repeat`, or one segment's `metres`.
SIZE: Final = "size"
#: Where the size marker goes for each unit; a fixed form has none.
SIZE_PLACES = {SizeUnit.REPS: "repeat", SizeUnit.FAST_MINUTES: "repeat",
               SizeUnit.METRES: "metres"}
REPEAT_MAX = 50
WEEK_DAYS = 7
METRES_RANGE = (50, 42195)

Sized = Literal["size"]


class CatalogueError(ConfigError):
    """Unreadable or non-conforming session-type catalogue."""


# ------------------------------------------------------------------ the declaration


def _range(name: str, kind: type, low: float, high: float, note: str = "") -> Field:
    return field(name, list, required=False, minimum=2, maximum=2,
                 item=field(name, kind, minimum=low, maximum=high), note=note)


def _ordered(*names: str) -> Callable[[dict], list[str]]:
    def check(data: dict) -> list[str]:
        return [f"{name} {data[name]} is not a [minimum, maximum] range" for name in names
                if data.get(name) is not None and data[name][0] > data[name][1]]
    return check


def _count_or_size(value: Any, low: int, high: int) -> bool:
    return value == SIZE or (isinstance(value, int) and not isinstance(value, bool)
                             and low <= value <= high)


def _either(data: dict, first: str, second: str) -> list[str]:
    given = [name for name in (first, second) if data.get(name) is not None]
    return [] if len(given) == 1 else [f"{first} or {second}, one of them"]


def _recovery_check(data: dict) -> list[str]:
    problems = _either(data, "seconds", "metres")
    floated = data["kind"] == RecoveryKind.FLOAT
    if floated and data.get("domain") is None:
        problems.append("a float recovery names its domain")
    if not floated and data.get("domain") is not None:
        problems.append(f"a {data['kind']} recovery has no domain")
    if data.get("domain") == PaceDomain.BY_DURATION:
        problems.append("a recovery is not run by_duration")
    return problems


RECOVERY = Schema("recovery", [
    field("kind", str, choices=tuple(RecoveryKind)),
    field("seconds", int, required=False, minimum=1, maximum=1800),
    field("metres", int, required=False, minimum=METRES_RANGE[0], maximum=5000),
    field("domain", str, required=False, choices=tuple(PaceDomain),
          note="the effort a float recovery is run at"),
], check=_recovery_check)


def _segment_check(data: dict) -> list[str]:
    problems = _either(data, "seconds", "metres")
    metres = data.get("metres")
    if metres is not None and not _count_or_size(metres, *METRES_RANGE):
        problems.append(f"metres {metres!r}: an integer from {METRES_RANGE[0]} to "
                        f"{METRES_RANGE[1]}, or \"size\"")
    if data["domain"] == PaceDomain.BY_DURATION and data.get("seconds") is None:
        problems.append("a by_duration segment is given in seconds: its duration sets "
                        "its effort")
    return problems + _ordered("grade_pct")(data)


SEGMENT = Schema("segment", [
    field("domain", str, choices=tuple(PaceDomain)),
    field("seconds", int, required=False, minimum=1, maximum=7200),
    field("metres", object, required=False, note="an integer, or \"size\""),
    field("recovery", dict, required=False, schema=RECOVERY,
          note="after the segment; after the session's last one, the cool-down starts"),
    _range("grade_pct", float, 0, 30, note="the grade the segment is run on"),
], check=_segment_check)


def _block_check(data: dict) -> list[str]:
    if not _count_or_size(data["repeat"], 1, REPEAT_MAX):
        return [f"repeat {data['repeat']!r}: an integer from 1 to {REPEAT_MAX}, or \"size\""]
    return []


BLOCK = Schema("block", [
    field("repeat", object, note="an integer, or \"size\""),
    field("segments", list, minimum=1, maximum=12, item=field("segment", dict, schema=SEGMENT)),
    field("progressive", bool, required=False,
          note="each repetition a little faster than the one before"),
], check=_block_check)


def _size_check(data: dict) -> list[str]:
    if data["unit"] == SizeUnit.FIXED:
        return [f"a fixed size has no {name}" for name in ("range", "step", "max_by_weekly_km")
                if data.get(name) is not None]
    if data.get("range") is None:
        return [f"a {data['unit']} size declares its range"]
    low, high = data["range"]
    step = data.get("step") or 1
    if low >= high:
        return [f"range {data['range']}: the minimum below the maximum"]
    if (high - low) % step:
        return [f"range {data['range']} is not a whole number of steps of {step}"]
    return []


SIZE_SCHEMA = Schema("size", [
    field("unit", str, choices=tuple(SizeUnit)),
    _range("range", int, 1, 100000, note="the size at level 0, and at the top level"),
    field("step", int, required=False, minimum=1, note="the size moves by whole steps"),
    field("max_by_weekly_km", list, required=False, minimum=1, maximum=12,
          item=field("max_by_weekly_km", list, minimum=2, maximum=2),
          note="[from weekly km, largest size] pairs: the size allowed from each volume on"),
], check=_size_check)


def _markers(data: dict) -> list[str]:
    """Where a type's raw declaration writes the size marker."""
    places = []
    for block in data["blocks"]:
        if block["repeat"] == SIZE:
            places.append("repeat")
        places += ["metres" for segment in block["segments"] if segment.get("metres") == SIZE]
    return places


def _fast_parts(blocks: Sequence[tuple[int | str, Sequence[int | None]]]) -> tuple[int, int]:
    """The seconds of fast volume outside the sized block, and in one repetition of it."""
    fixed = sum(repeat * sum(seconds or 0 for seconds in segments)
                for repeat, segments in blocks if isinstance(repeat, int))
    per_rep = sum(sum(seconds or 0 for seconds in segments)
                  for repeat, segments in blocks if repeat == SIZE)
    return fixed, per_rep


def _fast_minutes_check(data: dict) -> list[str]:
    segments = [segment for block in data["blocks"] for segment in block["segments"]]
    if any(segment.get("seconds") is None for segment in segments):
        return ["a fast_minutes size counts minutes: every segment is given in seconds"]
    fixed, per_rep = _fast_parts([(block["repeat"], [segment["seconds"]
                                                     for segment in block["segments"]])
                                  for block in data["blocks"]])
    size = data["size"]
    problems = [f"{minutes} fast minutes is not reached by whole repetitions of "
                f"{per_rep:g} s after {fixed:g} s" for minutes in size["range"]
                if minutes * 60 <= fixed or (minutes * 60 - fixed) % per_rep]
    if ((size.get("step") or 1) * 60) % per_rep:
        problems.append(f"a step of {size.get('step') or 1} minute(s) is not a whole number "
                        f"of {per_rep:g} s repetitions")
    return problems


def _caps_check(data: dict) -> list[str]:
    size = data["size"]
    caps = size.get("max_by_weekly_km")
    if not caps:
        return []
    low, high = size["range"]
    step = size.get("step") or 1
    problems = []
    volumes, largest = [pair[0] for pair in caps], [pair[1] for pair in caps]
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and value >= 0 for value in volumes):
        return [f"max_by_weekly_km {caps}: each volume a number of km"]
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in largest):
        return [f"max_by_weekly_km {caps}: each largest size an integer"]
    if volumes != sorted(set(volumes)):
        problems.append(f"max_by_weekly_km {caps}: volumes rising")
    if largest != sorted(largest):
        problems.append(f"max_by_weekly_km {caps}: the largest size never falls as the "
                        "volume rises")
    if volumes[0] > (data.get("min_weekly_km") or 0):
        problems.append(f"max_by_weekly_km starts at {volumes[0]:g} km: every volume the "
                        "type serves has its largest size")
    problems += [f"max_by_weekly_km: {value} is outside the range {size['range']} or off "
                 f"its steps of {step}" for value in largest
                 if not low <= value <= high or (value - low) % step]
    return problems


def _type_check(data: dict) -> list[str]:
    slug = data["slug"]
    problems = _ordered("window_days", "race_km", "rpe")(data)
    phases = data["phases"]
    if len(set(phases)) < len(phases):
        problems.append(f"phases {phases}: each once")
    goal = any(segment["domain"] == PaceDomain.GOAL_PACE
               for block in data["blocks"] for segment in block["segments"])
    raced = [name for name in ("window_days", "race_km") if data.get(name) is not None]
    raced += ["a goal_pace segment"] if goal else []
    outside = [phase for phase in phases if PlanPhase(phase) not in PREPARATION_PHASES]
    if raced and outside:
        problems.append(f"{', '.join(raced)} need(s) a race: no phase {', '.join(outside)}")
    if data.get("flagship") and data["fatigue"] != FatigueClass.HEAVY:
        problems.append("a flagship session is heavy")
    if data.get("stop_rpe") is not None and data.get("rpe") is not None \
            and data["stop_rpe"] < data["rpe"][1]:
        problems.append(f"stop_rpe {data['stop_rpe']:g} below the RPE aimed at {data['rpe']}")
    unit = SizeUnit(data["size"]["unit"])
    markers = _markers(data)
    if unit == SizeUnit.FIXED:
        if markers:
            problems.append("a fixed form writes no \"size\"")
        if data.get("entry_level") is None:
            problems.append("a fixed form declares its entry_level")
    else:
        if markers != [SIZE_PLACES[unit]]:
            problems.append(f"a {unit} size is written \"size\" once, as a "
                            f"{SIZE_PLACES[unit]}; found {len(markers)}")
        if data.get("entry_level") is not None:
            problems.append("entry_level belongs to a fixed form: a sized one starts at 0")
        if not problems and unit == SizeUnit.FAST_MINUTES:
            problems += _fast_minutes_check(data)
        if not problems:
            problems += _caps_check(data)
    return [f"{slug}: {problem}" for problem in problems]


TYPE = Schema("[[type]]", [
    field("slug", str, pattern=formats.SLUG),
    field("intent", str, choices=tuple(SessionIntent)),
    field("fatigue", str, choices=tuple(FatigueClass)),
    field("phases", list, minimum=1, maximum=len(PlanPhase),
          item=field("phase", str, choices=tuple(PlanPhase))),
    _range("window_days", int, 0, 180, note="the days before the race it may fall on"),
    _range("race_km", float, 1, 400, note="the goal race distances it serves"),
    field("min_weekly_km", float, required=False, minimum=0),
    field("min_runs", int, required=False, minimum=1, maximum=7,
          note="the fewest runs a week the type is served from"),
    _range("rpe", float, 1, 10, note="the effort aimed at, on the 1-10 scale"),
    field("reserve_pct", int, required=False, minimum=0, maximum=50,
          note="the share of the session left in reserve"),
    field("stop_rpe", float, required=False, minimum=1, maximum=10,
          note="the session stops when the effort goes past it"),
    field("flagship", bool, required=False),
    field("entry_level", int, required=False, minimum=0),
    field("blocks", list, minimum=1, maximum=12, item=field("block", dict, schema=BLOCK)),
    field("size", dict, schema=SIZE_SCHEMA),
], check=_type_check)

DECLARATION = Schema(INSTANCE_NAME, [
    field("version", int),
    field("levels", int, minimum=1, maximum=12,
          note="the top of the one level scale every intent climbs"),
    field("type", list, minimum=1, maximum=200, item=field("type", dict, schema=TYPE)),
])


# ------------------------------------------------------------------ the objects


@dataclass(frozen=True)
class Recovery:
    kind: RecoveryKind
    seconds: int | None = None
    metres: int | None = None
    #: The effort a float recovery is run at; None for a jog or a walk.
    domain: PaceDomain | None = None


@dataclass(frozen=True)
class Segment:
    domain: PaceDomain
    seconds: int | None = None
    metres: int | Sized | None = None
    #: After the segment; after the session's last one, the cool-down starts instead.
    recovery: Recovery | None = None
    grade_pct: Range | None = None


@dataclass(frozen=True)
class Block:
    repeat: int | Sized
    segments: tuple[Segment, ...]
    #: Each repetition a little faster than the one before.
    progressive: bool = False


@dataclass(frozen=True)
class Size:
    unit: SizeUnit
    #: The size at level 0 and at the top level; None for a fixed form.
    low: int | None = None
    high: int | None = None
    step: int = 1
    #: (from weekly km, largest size): the size allowed from each volume on.
    max_by_weekly_km: tuple[tuple[float, int], ...] = ()


@dataclass(frozen=True)
class SessionType:
    slug: str
    intent: SessionIntent
    fatigue: FatigueClass
    phases: tuple[PlanPhase, ...]
    blocks: tuple[Block, ...]
    size: Size
    window_days: Range | None = None
    race_km: Range | None = None
    min_weekly_km: float | None = None
    rpe: Range | None = None
    reserve_pct: int | None = None
    stop_rpe: float | None = None
    flagship: bool = False
    #: The level a fixed form is served from; None for a sized one, served from 0.
    entry_level: int | None = None
    #: The fewest runs a week the type is served from; None: any number.
    min_runs: int | None = None


@dataclass(frozen=True)
class SessionTypes:
    #: The top of the one level scale every intent climbs, from 0.
    levels: int
    types: tuple[SessionType, ...]

    def named(self, slug: str) -> SessionType | None:
        return next((kind for kind in self.types if kind.slug == slug), None)

    def serving(self, intent: SessionIntent) -> tuple[SessionType, ...]:
        """The types of an intent, in declaration order."""
        return tuple(kind for kind in self.types if kind.intent == intent)


# ------------------------------------------------------------------ the rendering


def largest_size(kind: SessionType, weekly_km: float) -> int | None:
    """The largest size a weekly volume allows the type; None for a fixed form."""
    size = kind.size
    if size.high is None:
        return None
    allowed = [largest for volume, largest in size.max_by_weekly_km if weekly_km >= volume]
    caps = allowed or [largest for _, largest in size.max_by_weekly_km[:1]]
    return min(size.high, caps[-1]) if caps else size.high


def size_at(kind: SessionType, level: int, levels: int, weekly_km: float) -> int | None:
    """The type's size at an intent's level, from 0 to `levels`: its minimum at 0, the
    largest the weekly volume allows at the top, by whole steps from the minimum, half
    up. The scale narrows under a lower volume rather than stopping short, so the size
    never falls as the level rises. None for a fixed form, served whole."""
    if not 0 <= level <= levels:
        raise ValueError(f"level {level} outside 0 to {levels}")
    top = largest_size(kind, weekly_km)
    low, step = kind.size.low, kind.size.step
    if top is None or low is None:
        return None
    steps = math.floor(Fraction((top - low) * level, levels * step) + Fraction(1, 2))
    return low + steps * step


def expand(kind: SessionType, size: int | None) -> tuple[Block, ...]:
    """The type's blocks at a size, every `"size"` replaced: the repetitions of a reps
    size, the metres of a metres size, the repetitions that give the fast minutes."""
    unit = kind.size.unit
    if (unit == SizeUnit.FIXED) != (size is None):
        raise ValueError(f"{kind.slug}: a {unit} type takes "
                         f"{'no' if unit == SizeUnit.FIXED else 'a'} size")
    if size is None:
        return kind.blocks
    count = size
    if unit == SizeUnit.FAST_MINUTES:
        fixed, per_rep = _fast_parts([(block.repeat, [segment.seconds
                                                      for segment in block.segments])
                                      for block in kind.blocks])
        count = (size * 60 - fixed) // per_rep
    return tuple(replace(block, repeat=count if block.repeat == SIZE else block.repeat,
                         segments=tuple(replace(segment, metres=size)
                                        if segment.metres == SIZE else segment
                                        for segment in block.segments))
                 for block in kind.blocks)


def repeated(kind: SessionType) -> bool:
    """Whether the type is one block of one segment repeated by its size, given in
    seconds and recovered by a jog or a walk in seconds: the shape a planned session's
    dose (`reps`, `rep_seconds`, `recovery_seconds`) carries whole, and the one a key
    session is served in."""
    if kind.size.unit != SizeUnit.REPS or len(kind.blocks) != 1:
        return False
    [block] = kind.blocks
    if len(block.segments) != 1:
        return False
    [segment] = block.segments
    recovery = segment.recovery
    return segment.seconds is not None and (recovery is None or (
        recovery.kind != RecoveryKind.FLOAT and recovery.seconds is not None))


def dose(kind: SessionType, size: int) -> Dose:
    """The dose of a repeated type at a size: its repetitions, their length, their
    recovery."""
    if not repeated(kind):
        raise ValueError(f"{kind.slug}: not one repeated segment")
    [block] = kind.blocks
    [segment] = block.segments
    values = [("reps", float(size)), ("rep_seconds", float(segment.seconds or 0))]
    if segment.recovery is not None and segment.recovery.seconds is not None:
        values.append(("recovery_seconds", float(segment.recovery.seconds)))
    return Dose(tuple(values))


@dataclass(frozen=True)
class Serving:
    """Where a key session is served: its intent, its phase, its week's volume, the level
    it is served at, and for a preparation the race and the week's distance to it."""

    intent: SessionIntent
    phase: PlanPhase
    weekly_km: float
    level: int
    #: The days from the week's Monday to the race; None outside a preparation.
    days_to_race: int | None = None
    race_km: float | None = None
    #: The runs a week the trame is shaped on; None: not declared.
    runs: int | None = None


def eligible(catalogue: SessionTypes, slot: Serving) -> tuple[SessionType, ...]:
    """The types that may serve the slot, in declaration order: its intent, its phase, a
    window that one day of the week falls in, the race it serves, the weekly volume and
    the runs a week it needs, and the level it is served from."""
    return tuple(kind for kind in catalogue.serving(slot.intent)
                 if slot.phase in kind.phases
                 and _in_window(kind, slot) and _serves_race(kind, slot)
                 and slot.weekly_km >= (kind.min_weekly_km or 0)
                 and (kind.min_runs is None or slot.runs is None or slot.runs >= kind.min_runs)
                 and slot.level >= (kind.entry_level or 0))


def _in_window(kind: SessionType, slot: Serving) -> bool:
    window = kind.window_days
    if window is None:
        return True
    days = slot.days_to_race
    return days is not None and days - (WEEK_DAYS - 1) <= window.high and days >= window.low


def _serves_race(kind: SessionType, slot: Serving) -> bool:
    return kind.race_km is None or (slot.race_km is not None
                                    and kind.race_km.low <= slot.race_km <= kind.race_km.high)


def payload(blocks: Sequence[Block]) -> list[dict[str, Any]]:
    """Expanded blocks as stored: plain values, a field left out when absent."""
    return [{"repeat": int(block.repeat), **({"progressive": True} if block.progressive else {}),
             "segments": [_segment_payload(segment) for segment in block.segments]}
            for block in blocks]


def _segment_payload(segment: Segment) -> dict[str, Any]:
    found: dict[str, Any] = {"domain": str(segment.domain)}
    if segment.seconds is not None:
        found["seconds"] = segment.seconds
    if segment.metres is not None:
        found["metres"] = int(segment.metres)
    if segment.recovery is not None:
        recovery = segment.recovery
        found["recovery"] = {"kind": str(recovery.kind), **{
            name: value for name, value in (("seconds", recovery.seconds),
                                            ("metres", recovery.metres),
                                            ("domain", recovery.domain and str(recovery.domain)))
            if value is not None}}
    if segment.grade_pct is not None:
        found["grade_pct"] = [segment.grade_pct.low, segment.grade_pct.high]
    return found


def blocks_of(stored: Sequence[dict[str, Any]]) -> tuple[Block, ...]:
    """The blocks of a stored payload (`payload`)."""
    return tuple(Block(int(block["repeat"]),
                       tuple(_segment(segment) for segment in block["segments"]),
                       bool(block.get("progressive"))) for block in stored)


def fast_seconds(blocks: Sequence[Block]) -> int:
    """The seconds of fast volume of expanded blocks given in seconds: their segments,
    without their recoveries."""
    return sum(int(block.repeat) * sum(segment.seconds or 0 for segment in block.segments)
               for block in blocks)


def _optional_range(values: Sequence[float] | None) -> Range | None:
    return None if values is None else Range.of(values)


def _recovery(data: dict | None) -> Recovery | None:
    if data is None:
        return None
    domain = data.get("domain")
    return Recovery(RecoveryKind(data["kind"]), data.get("seconds"), data.get("metres"),
                    PaceDomain(domain) if domain else None)


def _segment(data: dict) -> Segment:
    return Segment(PaceDomain(data["domain"]), data.get("seconds"), data.get("metres"),
                   _recovery(data.get("recovery")), _optional_range(data.get("grade_pct")))


def _size(data: dict) -> Size:
    low, high = data.get("range") or (None, None)
    return Size(SizeUnit(data["unit"]), low, high, data.get("step") or 1,
                tuple((float(volume), largest)
                      for volume, largest in data.get("max_by_weekly_km") or ()))


def _type(data: dict) -> SessionType:
    stop, weekly = data.get("stop_rpe"), data.get("min_weekly_km")
    return SessionType(
        data["slug"], SessionIntent(data["intent"]), FatigueClass(data["fatigue"]),
        tuple(PlanPhase(phase) for phase in data["phases"]),
        tuple(Block(block["repeat"], tuple(_segment(segment) for segment in block["segments"]),
                    bool(block.get("progressive"))) for block in data["blocks"]),
        _size(data["size"]), _optional_range(data.get("window_days")),
        _optional_range(data.get("race_km")), None if weekly is None else float(weekly),
        _optional_range(data.get("rpe")), data.get("reserve_pct"),
        None if stop is None else float(stop), bool(data.get("flagship")),
        data.get("entry_level"), data.get("min_runs"))


def parse(text: str, source: Path) -> SessionTypes:
    """The catalogue of a declaration. Every problem is reported at once."""
    try:
        payload = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise CatalogueError(f"{source} unreadable: {exc}") from None
    if payload.get("version") != VERSION:
        raise CatalogueError(f"{source}: version {payload.get('version')}; this engine reads "
                             f"version {VERSION} of the session types: rewrite the file in "
                             f"version {VERSION}")
    try:
        DECLARATION.validate(payload, str(source))
    except SchemaError as exc:
        raise CatalogueError(str(exc)) from None
    found = SessionTypes(payload["levels"], tuple(_type(item) for item in payload["type"]))
    slugs = [kind.slug for kind in found.types]
    problems = [f"duplicate session type: {slug}" for slug in sorted(set(slugs))
                if slugs.count(slug) > 1]
    problems += [f"{kind.slug}: entry_level {kind.entry_level} beyond the top level "
                 f"{found.levels}" for kind in found.types
                 if kind.entry_level is not None and kind.entry_level > found.levels]
    if problems:
        raise CatalogueError("\n  - ".join([f"{source}:", *problems]))
    return found


@lru_cache(maxsize=8)
def _read(path: Path, modified_ns: int) -> SessionTypes:
    """A declaration read once while its file is unchanged."""
    return parse(path.read_text(encoding="utf-8"), path)


def _cached(path: Path) -> SessionTypes:
    return _read(path, path.stat().st_mtime_ns)


def load_instance(vault: Path) -> SessionTypes | None:
    """The instance's session types, or None when it declares none."""
    path = vault / INSTANCE_NAME
    return _cached(path) if path.is_file() else None


def load(vault: Path) -> SessionTypes:
    """The instance's session types when it declares them, else the engine's."""
    return load_instance(vault) or _cached(DEFAULT)
