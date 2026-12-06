"""The strength program: the exercises an instance prescribes and the routines that order
them, declared in one TOML file.

An instance declares its own `strength.toml` at its vault root, which replaces the
engine's `strength.default.toml` as a whole; `version` says which format it follows.

- `[[exercise]]` -- one movement as it is PRESCRIBED TO THE ATHLETE: what its card prints,
  its dose, the traits the plan reads (`StrengthTrait`), and the lineage the progression
  engine follows on it (`progression`, an `exercise_lineage_schema` entry).
- `[[routine]]` -- a session: its title, the rule printed at the foot of its card, and the
  ORDER of its exercises, each one a slug or a slug with the dose this routine prescribes
  instead.
- `[placement]` -- where a strength session may go in a week, read the same way by the
  plan's gate and by the reorganisation's search (`Placement.breaches`).
- `[serve]` -- the routine each dose class of the cycle templates (`StrengthDose`) is
  served with: the one link between the method and this catalogue.
- `[habits]` -- how the draft spreads the week's strength: the sessions that keep the
  plyometrics, and the days without strength after which a session is reintroduced.

WHERE A DOSE LIVES. On the exercise, because this is not a movement library: it is one
athlete's prescriptions. A routine may override a dose when it deliberately prescribes
something else; the exception says it is one.

Why an exercise is there, and its sources, is prose: it lives in the vault's
`coaching/exercises.md` (`vault_layout.EXERCISES`), which no code reads.
"""

from __future__ import annotations

import datetime as dt
import tomllib
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from . import formats, session_kinds
from .dose import DOSE_SCHEMA, Dose
from .errors import ConfigError
from .notes import NoteError
from .progression import STRENGTH_FAMILIES, exercise_lineage_schema
from .schema import Schema, SchemaError, field
from .vocabulary import StrengthCompanion, StrengthDose, StrengthTrait

DEFAULT = Path(__file__).with_name("strength.default.toml")
INSTANCE_NAME = "strength.toml"
VERSION = 1
STATUSES = ("active", "retired")
WEEK = r"W\d{2}"


class ProgramError(ConfigError):
    """Unreadable or non-conforming strength program."""


LOAD_SCHEMA = Schema("charge", [
    field("kg", float, minimum=0, maximum=100),
    field("count", int, minimum=1, maximum=2),
])
PRESCRIBED_LOAD_SCHEMA = Schema("prescribed load", [field("exercise", str), *LOAD_SCHEMA.fields])
DISPLAY_FIELDS = [
    field("cue", str, required=False, minimum=8, maximum=140),
    field("equipment", list, required=False, maximum=5,
          item=field("equipment item", str, minimum=2, maximum=80)),
    field("load", dict, required=False, schema=LOAD_SCHEMA),
]

EXERCISE_SCHEMA = Schema("[[exercise]]", [
    field("slug", str, pattern=formats.SLUG,
          note="the id the ledger and the strength reports keep: never renamed"),
    *DISPLAY_FIELDS,
    field("name", str, minimum=3, maximum=90,
          note="as it prints on the card, readable at arm's length"),
    field("target", str, required=False, maximum=60,
          note="the grey line under the name, on the card"),
    field("how", list, required=False, maximum=4,
          item=field("cue", str, minimum=8, maximum=110),
          note=("THE MOVE: the execution cues, one per line, as they are reread between two "
                "sets -- not the why")),
    field("dose", dict, schema=DOSE_SCHEMA),
    field("since", str, required=False, pattern=WEEK,
          note="ISO week it entered the program, e.g. W32"),
    field("status", str, required=False, choices=STATUSES, default="active"),
    field("traits", list, required=False,
          item=field("trait", str, choices=tuple(StrengthTrait)),
          note="what the plan reads of the exercise: a plyometric one jumps or lands, and "
               "weighs on the legs like an impact"),
    field("progression", dict, required=False, schema=exercise_lineage_schema(),
          note="the lineage the progression engine follows on this exercise"),
])

ROUTINE_SCHEMA = Schema("[[routine]]", [
    field("slug", str, pattern=formats.SLUG,
          note="the routine's id, the one the plan and the ledger cite"),
    field("title", str, note="the title printed at the top of the card"),
    field("rule", str, minimum=10, maximum=200,
          note=("the rule printed at the foot of the card -- what the athlete reads DURING the "
                "session")),
    field("exercises", list, minimum=1, item=field("exercise", object),
          note="the slugs, IN ORDER (the order is not negotiable)"),
    field("duration_min", int, required=False, minimum=5, maximum=120),
    field("variants", dict, required=False,
          note="the declared variants, e.g. degraded"),
    field("status", str, required=False, choices=STATUSES, default="active"),
])

PLACEMENT_SCHEMA = Schema("[placement]", [
    field("gap_days", dict,
          note="the fewest days between a strength session and a session of each planned "
               "kind, either way: {strength = 2}"),
    field("not_eve_of_demanding", bool,
          note="never the day before a demanding session"),
    field("share_day_with", list, item=field("companion", str, choices=tuple(StrengthCompanion)),
          note="the sessions a strength session may share a day with, after them"),
])

SERVE_SCHEMA = Schema("[serve]", [
    field(str(dose), str, pattern=formats.SLUG,
          note=f"the routine a {dose} strength session is served with")
    for dose in StrengthDose
])

HABITS_SCHEMA = Schema("[habits]", [
    field("plyometrics_per_week", int, minimum=0, maximum=7,
          note="the strength sessions of a week that keep their plyometrics, the first ones"),
    field("reintroduce_after_days", int, minimum=1, maximum=90,
          note="the days without a strength session after which the next one is served "
               "reduced, without eccentric or plyometric exercises"),
])

#: What the draft avoids in a session served minimal or reintroduced.
DAMAGING = frozenset({StrengthTrait.PLYOMETRIC, StrengthTrait.ECCENTRIC})

DECLARATION = Schema(INSTANCE_NAME, [
    field("version", int),
    field("placement", dict, schema=PLACEMENT_SCHEMA),
    field("serve", dict, schema=SERVE_SCHEMA),
    field("habits", dict, schema=HABITS_SCHEMA),
    field("exercise", list, minimum=1, item=field("exercise", dict)),
    field("routine", list, minimum=1, item=field("routine", dict)),
])


@dataclass(frozen=True)
class Placed:
    """A session of a week as a placement rule reads it."""

    id: str
    date: dt.date
    workout: str
    demanding: bool


@dataclass(frozen=True)
class Placement:
    """Where a strength session may go: the gaps by kind, the eve of a demanding session,
    the sessions it may share a day with. Day by day, as the plan is."""

    gap_days: tuple[tuple[str, int], ...]
    not_eve_of_demanding: bool
    share_day_with: frozenset[StrengthCompanion]

    def breaches(self, sessions: Iterable[Placed], hard_days: Iterable[dt.date] = (),
                 judged: Container[str] | None = None) -> list[str]:
        """Each rule a strength session of `sessions` breaks, named; `hard_days` are days
        demanding outside the plan, such as another sport the athlete declared. With
        `judged`, only those strength sessions are judged: one already done stays as it
        went."""
        placed = list(sessions)
        hard = {*hard_days, *(other.date for other in placed if other.demanding)}
        gaps = dict(self.gap_days)
        problems: list[str] = []
        for one in placed:
            if one.workout != session_kinds.STRENGTH or (judged is not None
                                                         and one.id not in judged):
                continue
            for other in placed:
                if other is one:
                    continue
                days = abs((other.date - one.date).days)
                gap = gaps.get(other.workout)
                if gap is not None and days < gap and (other.workout != one.workout
                                                       or (judged is not None
                                                       and other.id not in judged)
                                                       or one.id < other.id):
                    problems.append(f"strength {one.id} {days} day(s) from {other.workout} "
                                    f"{other.id}, at least {gap}")
                if other.date == one.date and other.workout != session_kinds.STRENGTH:
                    companion = (StrengthCompanion.DEMANDING if other.demanding
                                 else StrengthCompanion.EASY)
                    if companion not in self.share_day_with:
                        problems.append(f"strength {one.id} on the day of {companion} "
                                        f"session {other.id}")
            if self.not_eve_of_demanding and one.date + dt.timedelta(days=1) in hard:
                problems.append(f"strength {one.id} on the eve of a demanding day "
                                f"({one.date + dt.timedelta(days=1)})")
        return problems

# An entry of `exercises:` is a slug, or a slug plus the dose this session
# prescribes instead. Kept out of SESSION_SCHEMA because it is the one field
# accepting two shapes -- same treatment as Span in dose.py.
OVERRIDE_SCHEMA = Schema("session exercise", [
    field("exercise", str),
    field("dose", dict, schema=DOSE_SCHEMA),
])

# A declared variant of a session -- the degraded version of A, for instance.
# Data, in the session note, so the coach PICKS one instead of improvising a
# list of exercises every morning.
VARIANT_SCHEMA = Schema("variant", [
    field("when", str, note="the condition that triggers it, for a human"),
    field("drop", list, required=False, item=field("slug", str)),
    field("add", list, required=False, item=field("slug", str)),
])

# The pain gate of the day's session. It is DATA WRITTEN BY THE COACH in the morning,
# never a rule the page invents: the coach decides what the strength note's condition
# means today. The page reads a zone, a threshold, a list and a sentence and interprets
# nothing. Without `zone`, the threshold applies to every monitored zone: a single one
# above it is enough.
#
# The page asks again although the coach already asked in the morning: the link often
# sits in the phone for hours before the first exercise, and the morning state is not
# the evening state.
GATE_SCHEMA = Schema("guardrail", [
    field("zone", str, required=False, pattern=formats.SLUG,
          note="the monitored zone the threshold looks at; absent, all of them"),
    field("pain_max", int, minimum=0, maximum=10,
          note="ABOVE this figure, the guardrail triggers"),
    field("drop", list, required=False, item=field("slug", str),
          note="the exercises dropped when it triggers"),
    field("say", str, minimum=10, maximum=200,
          note="what the page shows, word for word, when it triggers"),
])

# What Claude writes each morning. Small, closed, validated: a SELECTION of the
# program, never a re-encoding of it.
SELECTION_SCHEMA = Schema("session of the day", [
    field("loads", list, required=False, maximum=20,
          item=field("charge", dict, schema=PRESCRIBED_LOAD_SCHEMA),
          note="loads prescribed per exercise: {exercise, kg, count}"),
    field("session", str, note="the routine, as its note declares it (`routine:`)"),
    field("date", str, required=False, note="the card's subtitle"),
    field("sid", str, required=False, note="id, defaults to the PNG name"),
    field("variant", str, required=False, note="a variant DECLARED by the session"),
    field("half_dose", bool, required=False,
          note="half dose: one set fewer everywhere"),
    field("drop", list, required=False, item=field("slug", str),
          note="one-off drops, e.g. plyometrics after a big D+"),
    field("add", list, required=False, item=field("addition", dict),
          note="exception: an exercise outside the program, with a TYPED dose"),
    field("note", str, required=False, maximum=300, note="the card's bottom line"),
    field("duration_min", int, required=False, minimum=5, maximum=120),
    field("gate", dict, required=False, schema=GATE_SCHEMA,
          note="the day's pain guardrail: {zone?, pain_max, drop, say}"),
])

ADDED_SCHEMA = Schema("addition", [
    *DISPLAY_FIELDS,
    field("name", str, minimum=3, maximum=90),
    field("target", str, required=False, maximum=60),
    field("how", list, required=False, maximum=4,
          item=field("cue", str, minimum=8, maximum=110)),
    field("dose", dict, schema=DOSE_SCHEMA),
])


@dataclass(frozen=True)
class Prescription:
    """One exercise as this session prescribes it: identity from the note, dose
    from the note unless the session said otherwise."""

    slug: str
    name: str
    dose: Dose
    target: str = ""
    since: str | None = None
    cue: str = ""
    equipment: tuple[str, ...] = ()
    load: dict | None = None

    @classmethod
    def from_note(cls, slug: str, note: dict, dose: Dose) -> Prescription:
        return cls(slug, note["name"], dose, note.get("target") or "", note.get("since"),
                   note.get("cue", ""), tuple(note.get("equipment") or []), note.get("load"))

    def but_dose(self, dose: Dose) -> Prescription:
        """The same prescription with another dose."""
        return replace(self, dose=dose)

    def row(self) -> dict:
        """What a card or a generated table needs. Nothing else."""
        return {"slug": self.slug, "name": self.name, "target": self.target,
                "dose": self.dose.human(), "rest_s": self.dose.rest_s}


#: What a program built in code places by: no rule at all.
FREE = Placement((), False, frozenset(StrengthCompanion))


@dataclass(frozen=True)
class Habits:
    """How the draft spreads a week's strength (`[habits]`)."""

    plyometrics_per_week: int = 1
    reintroduce_after_days: int = 14


HABITS = Habits()


class Program:
    def __init__(self, exercises: dict, sessions: dict, placement: Placement = FREE,
                 serve: Mapping[StrengthDose, str] | None = None,
                 habits: Habits = HABITS) -> None:
        self.exercises, self.sessions, self.placement = exercises, sessions, placement
        #: The routine of each dose class; None: a program built in code serves nothing.
        self.serve, self.habits = serve, habits

    def session(self, key: str) -> dict:
        if key not in self.sessions:
            known = ", ".join(sorted(self.sessions))
            raise NoteError(f'unknown session {key!r} (known: {known})')
        return self.sessions[key]

    def slugs(self, key: str) -> list[str]:
        """The routine's exercises, in order."""
        return [entry if isinstance(entry, str) else entry.get("exercise")
                for entry in self.session(key)["exercises"]]

    def traits(self, slug: str) -> frozenset[StrengthTrait]:
        return frozenset(StrengthTrait(trait)
                         for trait in self.exercises.get(slug, {}).get("traits") or ())

    def carrying(self, key: str, traits: Iterable[StrengthTrait]) -> list[str]:
        """The routine's exercises that carry one of `traits`, in order."""
        wanted = frozenset(traits)
        return [slug for slug in self.slugs(key) if self.traits(slug) & wanted]

    def impact(self, key: str, drop: tuple[str, ...] = ()) -> bool:
        """Whether the routine still jumps or lands once `drop` is taken out of it."""
        return any(StrengthTrait.PLYOMETRIC in self.traits(slug)
                   for slug in self.slugs(key) if slug not in drop)

    @property
    def lineages(self) -> dict[str, dict]:
        """The lineage each exercise declares on itself, keyed by its slug
        (`Lineages.with_exercises`)."""
        return {slug: exercise["progression"] for slug, exercise in self.exercises.items()
                if exercise.get("progression")}

    def prescriptions(self, key: str) -> list:
        """The session, resolved, in order."""
        out = []
        for index, entry in enumerate(self.session(key)["exercises"]):
            where = f"{key}.exercises[{index}]"
            if isinstance(entry, str):
                slug, dose_data = entry, None
            elif isinstance(entry, dict):
                clean = OVERRIDE_SCHEMA.validate(entry, where)
                slug, dose_data = clean["exercise"], clean["dose"]
            else:
                raise NoteError(f'{where}: a slug or an object {{exercise, dose}} expected')
            if slug not in self.exercises:
                known = ", ".join(sorted(self.exercises))
                raise NoteError(f"{where}: exercise {slug!r} not found (known: {known})")
            note = self.exercises[slug]
            dose = Dose.read(dose_data, where) if dose_data else Dose.read(note["dose"], slug)
            out.append(Prescription.from_note(slug, note, dose))
        return out

    def build(self, selection: dict) -> dict:
        """A selection of the program -> the session of the day, resolved.

        The morning run picks and modulates, it does not retype the exercises and their
        doses. Everything here is validated, and every refusal names what it expected.
        """
        choice = SELECTION_SCHEMA.validate(selection, "session of the day")
        session = self.session(choice["session"])
        prescriptions = self.prescriptions(choice["session"])

        drop = list(choice.get("drop") or [])
        extra: list = []
        if choice.get("variant"):
            name = choice["variant"]
            declared = (session.get("variants") or {})
            if name not in declared:
                known = ", ".join(sorted(declared)) or "none"
                raise NoteError(f"variant {name!r} not declared by session {choice["session"]} (declared: {known})")
            variant = VARIANT_SCHEMA.validate(declared[name], f"variant {name}")
            drop += variant.get("drop") or []
            extra = variant.get("add") or []

        unknown = [slug for slug in drop if slug not in {p.slug for p in prescriptions}]
        if unknown:
            raise NoteError(f"`drop`: {", ".join(unknown)} is not in session {choice["session"]}")
        kept = [p for p in prescriptions if p.slug not in drop]

        for slug in extra:
            if slug not in self.exercises:
                raise NoteError(f"variant: exercise {slug!r} not found")
            note = self.exercises[slug]
            kept.append(Prescription.from_note(slug, note, Dose.read(note["dose"], slug)))

        for index, added in enumerate(choice.get("add") or []):
            clean = ADDED_SCHEMA.validate(added, f"add[{index}]")
            kept.append(Prescription.from_note(
                "", clean, Dose.read(clean["dose"], f"add[{index}]")))

        if choice.get("half_dose"):
            kept = [p.but_dose(p.dose.fewer_sets()) for p in kept]

        seen_loads = set()
        for entry in choice.get("loads") or []:
            clean = PRESCRIBED_LOAD_SCHEMA.validate(entry, "loads")
            slug = clean["exercise"]
            if slug in seen_loads or slug not in {p.slug for p in kept}:
                raise NoteError(f'loads: exercise missing or duplicated: {slug}')
            seen_loads.add(slug)
            kept = [replace(p, load={"kg": clean["kg"], "count": clean["count"]})
                    if p.slug == slug else p for p in kept]

        gate = choice.get("gate")
        if gate:
            # A gate naming an exercise absent from the session would never fire and
            # nobody would notice: same refusal as for "drop", for the same reason.
            unknown = [slug for slug in (gate.get("drop") or [])
                       if slug not in {p.slug for p in kept}]
            if unknown:
                raise NoteError(f"`gate.drop`: {", ".join(unknown)} is not in session {choice["session"]} as it is served")

        return {
            "sid": choice.get("sid") or "",
            "session": choice["session"],
            "title": session["title"],
            "rule": session["rule"],
            "date": choice.get("date", ""),
            "duration_min": choice.get("duration_min") or session.get("duration_min") or 30,
            "note": choice.get("note", ""),
            "gate": gate,
            "exercises": kept,
        }


def parse(text: str, source: Path) -> Program:
    """The program of a declaration. Raises ProgramError naming every problem -- never a
    partial program."""
    try:
        payload = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ProgramError(f"{source} unreadable: {exc}") from None
    if payload.get("version") != VERSION:
        raise ProgramError(f"{source}: version {payload.get('version')}; this engine reads "
                           f"version {VERSION} of the strength program: rewrite the file in "
                           f"version {VERSION}")
    try:
        DECLARATION.validate(payload, str(source))
    except SchemaError as exc:
        raise ProgramError(str(exc)) from None
    problems: list[str] = []
    exercises: dict[str, dict] = {}
    for index, raw in enumerate(payload["exercise"]):
        try:
            clean = EXERCISE_SCHEMA.validate(raw, f"exercise[{index}]")
        except SchemaError as exc:
            problems.extend(exc.problems)
            continue
        if clean["slug"] in exercises:
            problems.append(f"exercise {clean['slug']!r} declared twice")
        exercises[clean["slug"]] = clean
    sessions: dict[str, dict] = {}
    for index, raw in enumerate(payload["routine"]):
        try:
            clean = ROUTINE_SCHEMA.validate(raw, f"routine[{index}]")
        except SchemaError as exc:
            problems.extend(exc.problems)
            continue
        routine = clean["slug"]
        if routine in sessions:
            problems.append(f"routine {routine!r} declared twice")
        sessions[routine] = clean
    raw = payload["placement"]
    problems += [f"[placement].gap_days expects {{planned kind: days}} ({kind}: {days})"
                 for kind, days in raw["gap_days"].items()
                 if kind not in session_kinds.PLANNED or type(days) is not int or days < 1]
    placement = Placement(tuple(sorted(raw["gap_days"].items())), raw["not_eve_of_demanding"],
                          frozenset(StrengthCompanion(item) for item in raw["share_day_with"]))
    serve = {StrengthDose(dose): routine for dose, routine in payload["serve"].items()}
    habits = Habits(**payload["habits"])
    found = Program(exercises, sessions, placement, serve, habits)
    for routine in sessions:
        try:
            found.prescriptions(routine)
        except NoteError as exc:
            problems.append(str(exc))
    for dose, routine in serve.items():
        if routine not in sessions or sessions[routine]["status"] != "active":
            problems.append(f"[serve].{dose}: {routine!r} is not an active routine")
    minimal = serve[StrengthDose.MINIMAL]
    if minimal in sessions and not problems:
        damaging = found.carrying(minimal, DAMAGING)
        if damaging:
            problems.append(f"[serve].minimal: routine {minimal} keeps "
                            f"{', '.join(damaging)}, plyometric or eccentric")
    for slug, exercise in exercises.items():
        family = (exercise.get("progression") or {}).get("family")
        measure = exercise["dose"]["measure"]
        if family is not None and STRENGTH_FAMILIES.get(measure) != family:
            problems.append(f"exercise {slug}: family {family} does not follow a {measure} dose")
    if problems:
        raise ProgramError("\n  - ".join([f"{source}:", *problems]))
    return found


@lru_cache(maxsize=8)
def _read(path: Path, _mtime_ns: int) -> Program:
    """A declaration read once while its file is unchanged."""
    return parse(path.read_text(encoding="utf-8"), path)


def location(vault: Path) -> Path:
    """The instance's program if it declares one, else the engine's."""
    own = vault / INSTANCE_NAME
    return own if own.is_file() else DEFAULT


def load(vault: Path) -> Program:
    """The instance's strength program when it declares one, else the engine's. Raises
    ProgramError listing every problem."""
    path = location(vault)
    return _read(path, path.stat().st_mtime_ns)
