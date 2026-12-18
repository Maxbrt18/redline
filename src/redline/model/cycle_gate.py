"""A weekly revision held to its week in the cycle version: what the gate refuses.

The version that holds a week bounds it (`Frame`):
- its volume, its long run and its number of quality sessions, each quality session of a
  workout among the week's key sessions;
- a session that runs a key session (`key_position`) keeps its workout, a type with a
  window on one of its days before the race; it is served from
  a session type of the key session's intent the phase allows, its own or another, freely
  (`session_type`), at most at the key session's level, its dose's work at most that
  type's at the level; its `rep_pace_s` stays within the pace band rendered from the
  calibration in force at the length of the repetitions it runs (`redline.model.pacing`).
  A test or a first time serves no type: it bounds its workout only.

A taper week is bounded by the last week before the taper, never by its own figures: its
cut is the taper band's (`redline.analysis.taper`), which bounds the taper's mean drop and
accepts a first week that drops little.

A plan may always ask less, and what the previous revision of the week already held is
carried, not judged again. One step beyond is the bounded override (`cycle_overrides`), as
for a dose above its lineage's ceiling: a typed reason, an open prediction sealed on it,
never on the same target the week before, never declared without being used. The volume
and the long run take it in the general preparation only, at most one ramp step above the
week; a key session served from a type, one level above its own; a repetition's pace has
no step but its band. Beyond, the version is changed instead.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import session_kinds, session_types, week_shape
from .cycle_templates import WeekRule
from .cycles import CycleVersion
from .pacing import Pacing
from .plan_generator import Key, Week, work
from .progression import Dose
from .session_types import SessionTypes
from .vocabulary import CycleKind, OverrideTarget, PlanPhase, SessionStatus, SizeUnit

#: A trame's figures are rounded to 0.1 km: a bound is met within this.
EPSILON_KM = 0.05
#: Two doses of the same work, to the second.
EPSILON_S = 0.5
#: The dose variables a planned session states, as the key sessions name them.
DOSE_VARIABLES = ("reps", "rep_seconds", "recovery_seconds")
TYPE_VARIABLES = ("session_type", "level", "size", "blocks")
PORTION_VARIABLES = ("portion_km", "portion_domain", "portion_rising")


@dataclass(frozen=True)
class Frame:
    """What a week is held to: its version and week, what its intensities are rendered
    through today (the catalogue of session types among them), the open predictions and
    what the week before overrode, by target and workout."""

    version: CycleVersion
    week: Week
    pacing: Pacing
    open_predictions: frozenset[str] = frozenset()
    overridden_before: frozenset[tuple[OverrideTarget, str]] = frozenset()
    #: What the days a week runs make of its quality sessions; None: not held to it.
    rule: WeekRule | None = None

    @property
    def catalogue(self) -> SessionTypes:
        return self.pacing.catalogue

    @property
    def keys(self) -> list[Key]:
        return [key for key in self.version.trame.keys if key.week == self.week.label]

    def key_at(self, position: int) -> Key | None:
        return next((key for key in self.keys if key.position == position), None)


def _live(revision: dict | None) -> list[dict]:
    return [session for session in (revision or {}).get("sessions") or []
            if session.get("status") != SessionStatus.CANCELLED]


def _distance(session: dict) -> float | None:
    value = session.get("distance_cap_km") or session.get("distance_target_km")
    return None if value is None else float(value)


def _dose(session: dict) -> Dose | None:
    if session.get("reps") is None or session.get("rep_seconds") is None:
        return None
    return Dose(tuple((name, float(session[name])) for name in DOSE_VARIABLES
                      if session.get(name) is not None))


def _changed(session: dict, before: dict | None, names: tuple[str, ...]) -> bool:
    return before is None or any(session.get(name) != before.get(name) for name in names)


class _Overrides:
    """The overrides a revision declares, and those its checks used."""

    def __init__(self, revision: dict) -> None:
        self.declared = {(OverrideTarget(item["target"]), item.get("session") or ""): item
                         for item in revision.get("cycle_overrides") or []}
        self.used: set[tuple[OverrideTarget, str]] = set()

    def take(self, target: OverrideTarget, session: str = "") -> dict | None:
        found = self.declared.get((target, session))
        if found is not None:
            self.used.add((target, session))
        return found


def _bound(frame: Frame) -> Week:
    """The week whose volume and long run bound the revision: the last week before the
    taper for a taper week, else the week itself."""
    if frame.week.phase != PlanPhase.TAPER:
        return frame.week
    before = [week for week in frame.version.trame.weeks
              if week.phase != PlanPhase.TAPER and week.label < frame.week.label]
    return before[-1] if before else frame.week


def _recovery_errors(week: Week, live: list[dict], before: dict[str, dict], where: str,
                     tail: str) -> list[str]:
    """A recovery week runs easy: no long run, and no run past the longest of its week."""
    problems = []
    for session in live:
        old = before.get(session["id"])
        if session.get("workout") == session_kinds.LONG:
            if old is None or old.get("workout") != session_kinds.LONG:
                problems.append(f"{where}.{session['id']}: a recovery week has no long run, "
                                "only easy runs" + tail)
            continue
        distance, longest = _distance(session), week.run_km_max
        if (longest is not None and session.get("workout") in session_kinds.RUN
                and distance is not None and distance > longest + EPSILON_KM
                and (old is None or (_distance(old) or 0) < distance)):
            problems.append(f"{where}.{session['id']}: a run of {distance:g} km, above the "
                            f"{longest:g} km a recovery run reaches" + tail)
    return problems


def errors(frame: Frame, revision: dict, previous: dict | None) -> list[str]:
    """Why the revision does not hold to its week; empty when it does."""
    week, version = frame.week, frame.version
    bound = _bound(frame)
    where = f"{week.label} revision {revision.get('revision')}"
    tail = (f" -- cycle {version.kind} version {version.version} (`redline cycle show`); "
            "change the version rather than exceed its week")
    general = version.kind == CycleKind.GENERAL
    overrides = _Overrides(revision)
    live, before = _live(revision), {session["id"]: session for session in _live(previous)}
    problems: list[str] = []

    def beyond(target: OverrideTarget, value: float, bound: float, step_pct: float,
               what: str, session: str = "") -> None:
        found = overrides.take(target, session)
        step = bound * (1 + step_pct / 100)
        if found is not None and general and value <= step + EPSILON_KM:
            problems.extend(_override_errors(frame, found, target, session, where))
            return
        why = ("" if found is None else
               f" (an override reaches {step:.1f} km at most)" if general else
               " (an override is for the general preparation only)")
        problems.append(f"{where}{what}: above the {bound:g} km of the week{why}" + tail)

    inputs = version.trame.hypotheses
    volume, held = revision.get("volume_target_km"), (previous or {}).get("volume_target_km")
    if (volume is not None and volume > bound.volume_km + EPSILON_KM
            and (held is None or volume > held)):
        beyond(OverrideTarget.VOLUME, volume, bound.volume_km, inputs.ramp_max_pct,
               f".volume_target_km {volume:g} km")
    if week.phase == PlanPhase.RECOVERY:
        problems += _recovery_errors(week, live, before, where, tail)
    for session in live:
        if session.get("workout") != session_kinds.LONG or week.phase == PlanPhase.RECOVERY:
            continue
        distance, old = _distance(session), before.get(session["id"])
        if (distance is not None and distance > bound.long_run_km + EPSILON_KM
                and (old is None or (_distance(old) or 0) < distance)):
            beyond(OverrideTarget.LONG_RUN, distance, bound.long_run_km,
                   inputs.long_step_max_pct, f".{session['id']}: long run of {distance:g} km")
        if _changed(session, old, PORTION_VARIABLES):
            problems += _portion_errors(week, session, f"{where}.{session['id']}", tail)
    quality = [session for session in live if session.get("workout") in session_kinds.QUALITY]
    held_quality = [session for session in before.values()
                    if session.get("workout") in session_kinds.QUALITY]
    if len(quality) > week.qualities and len(quality) > len(held_quality):
        problems.append(f"{where}: {len(quality)} quality sessions for {week.qualities} in "
                        "the week" + tail)
    if frame.rule is not None:
        problems += frequency_errors(frame.rule, revision, previous, where)
    families = {key.workout for key in frame.keys if key.workout in session_kinds.QUALITY}
    for session in quality:
        old = before.get(session["id"])
        if session["workout"] not in families and (
                old is None or old.get("workout") != session["workout"]):
            problems.append(f"{where}.{session['id']}: {session['workout']} is not a key "
                            f"session of the week ({', '.join(sorted(families)) or 'none'})"
                            + tail)
    for session in live:
        if session.get("key_position") is not None:
            problems += _key_errors(frame, session, before.get(session["id"]), overrides,
                                    where, tail)
    for target, named in sorted(set(overrides.declared) - overrides.used):
        problems.append(f"{where}: an override of the {target}"
                        + (f" of {named}" if named else "")
                        + " that nothing goes beyond; declare none")
    return problems


def frequency_errors(rule: WeekRule, revision: dict, previous: dict | None,
                     where: str) -> list[str]:
    """The quality sessions the days the week runs leave room for (`WeekRule`), counted on
    the week as written (`week_shape`). Only a revision that writes the week a first time,
    or adds a quality session, is refused: one that cancels, moves or shortens is written
    even when the week already stands above, so a session cancelled or done is never
    held hostage by the plan around it."""
    shape = week_shape.of(revision.get("sessions") or [])
    if not shape.excess(rule):
        return []
    if previous is not None and (
            shape.qualities <= week_shape.of(previous.get("sessions") or []).qualities):
        return []
    return [f"{where}: {shape.qualities} quality sessions on {shape.run_days} days of "
            f"running, which leave room for {shape.qualities_allowed(rule)}; an easy run "
            "goes before a second quality session (cycle templates, [week])"]


def _key_errors(frame: Frame, session: dict, before: dict | None, overrides: _Overrides,
                where: str, tail: str) -> list[str]:
    position = int(session["key_position"])
    at = f"{where}.{session['id']}"
    key = frame.key_at(position)
    if key is None:
        return [f"{at}: no key session at position {position} in the week" + tail]
    if session.get("workout") != key.workout:
        return [f"{at}: runs the key session {position}, a {key.workout}, as a "
                f"{session.get('workout')}" + tail]
    problems: list[str] = []
    if _changed(session, before, ("key_position", *DOSE_VARIABLES, *TYPE_VARIABLES)):
        problems += ([] if key.session_type is None else
                     _level_errors(frame, key, session, overrides, at, tail))
    if _changed(session, before, ("date", "session_type")):
        problems += _window_errors(frame, session, at, tail)
    pace = session.get("rep_pace_s")
    rendered = frame.pacing.key(key, frame.version.trame, session.get("rep_seconds"))
    band = rendered.pace_s if rendered is not None else None
    if (pace is not None and band is not None
            and _changed(session, before, ("key_position", "rep_pace_s"))
            and not min(band.low, band.high) - EPSILON_S <= pace
            <= max(band.low, band.high) + EPSILON_S):
        found = overrides.take(OverrideTarget.REP_PACE, session["id"])
        if found is not None:
            problems += _override_errors(frame, found, OverrideTarget.REP_PACE, key.workout,
                                         at)
        else:
            problems.append(f"{at}: rep_pace_s {pace} outside the key session's band "
                            f"({min(band.low, band.high):.0f}-{max(band.low, band.high):.0f} "
                            "s/km)" + tail)
    return problems


def _window_errors(frame: Frame, session: dict, at: str, tail: str) -> list[str]:
    """A type with a window falls on one of its days before the race: the week only
    preselects it (`session_types.eligible`), the day decides."""
    kind = frame.catalogue.named(session.get("session_type") or "")
    goal = frame.version.trame.goal
    dates = (session_types.window_dates(kind, goal.on) if kind is not None and goal is not None
             else None)
    if dates is None or dates[0].isoformat() <= str(session.get("date")) <= dates[1].isoformat():
        return []
    return [f"{at}: {session.get('session_type')} falls from {dates[0]} to {dates[1]} before the "
            f"race, not on {session.get('date')}" + tail]


def _portion_errors(week: Week, session: dict, at: str, tail: str) -> list[str]:
    """A long run's portion: the week's at most, at its effort, rising only where the
    week's rises; none where the week's long run is easy."""
    km = session.get("portion_km")
    if km is None:
        return []
    segment = week.segment
    if segment is None:
        return [f"{at}: the week's long run is easy; it ends on no portion" + tail]
    problems = []
    if segment.domain is not None and session.get("portion_domain") != str(segment.domain):
        problems.append(f"{at}: portion_domain {session.get('portion_domain')} is not the "
                        f"week's {segment.domain}" + tail)
    if float(km) > segment.km + EPSILON_KM:
        problems.append(f"{at}: a portion of {float(km):g} km above the week's "
                        f"{segment.km:g} km" + tail)
    if session.get("portion_rising") and not segment.rising:
        problems.append(f"{at}: the week's portion holds its effort; it does not rise" + tail)
    return problems


def _level_errors(frame: Frame, key: Key, session: dict, overrides: _Overrides, at: str,
                  tail: str) -> list[str]:
    """A key session served from a type: a type of its intent the phase allows, at most
    its level, the work at most the type's there, or for a type served in blocks its size
    at most the type's there (a fixed form, its entry level reached) and its blocks the
    type's at that size; one level above with an override."""
    slug = session.get("session_type")
    if slug is None:
        return [f"{at}: runs a key session served from {key.session_type}; name its "
                "session_type and level" + tail]
    kind = frame.catalogue.named(slug)
    if kind is None or kind.intent != key.intent or frame.week.phase not in kind.phases:
        return [f"{at}: session_type {slug} is not a {key.intent} type of the "
                f"{frame.week.phase} ({key.session_type} at level {key.level})" + tail]
    assert key.level is not None
    level, dose = int(session["level"]), _dose(session)
    blocked = not session_types.repeated(kind)
    if blocked:
        size = session.get("size")
        try:
            expanded = session_types.payload(session_types.expand(kind, size))
        except ValueError:
            return [f"{at}: {slug} is served in blocks; give its size"
                    if kind.size.unit != SizeUnit.FIXED else
                    f"{at}: {slug} is a fixed form; it takes no size"]
        if session.get("blocks") != expanded:
            return [f"{at}: the blocks are not those of {slug} at size {size}" + tail]

    def within(ceiling: int) -> bool:
        if level > ceiling or ceiling > frame.catalogue.levels:
            return False
        if (kind.entry_level or 0) > ceiling:
            return False
        largest = session_types.size_at(kind, ceiling, frame.catalogue.levels,
                                        frame.week.volume_km)
        if blocked:
            return largest is None or int(session["size"]) <= largest
        return (dose is None or largest is None
                or work(dose) <= work(session_types.dose(kind, largest)) + EPSILON_S)

    if within(key.level):
        return []
    found = overrides.take(OverrideTarget.KEY_DOSE, session["id"])
    if found is not None and within(key.level + 1):
        return _override_errors(frame, found, OverrideTarget.KEY_DOSE, key.workout, at)
    return [f"{at}: {slug} at level {level}"
            + (f" ({work(dose):g} s of work)" if dose is not None else "")
            + (f" (size {session['size']})" if blocked and session.get("size") else "")
            + f" above the key session's level {key.level}" + tail]


def _override_errors(frame: Frame, override: dict, target: OverrideTarget, workout: str,
                     where: str) -> list[str]:
    problems = []
    if override["prediction"] not in frame.open_predictions:
        problems.append(f"{where}: the {target} override's prediction "
                        f"{override['prediction']} is not an open prediction")
    if (target, workout) in frame.overridden_before:
        problems.append(f"{where}: the {target} was already overridden the week before; "
                        "never twice in a row")
    return problems
