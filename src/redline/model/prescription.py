"""The typed prescription of a run: its relief, what its climbs and descents ask, its
structure, and the dose of its repetitions.

A planned run declares what the athlete reads before leaving and what is judged after:
the gain and loss allowed (`dplus_cap_m`, `dminus_cap_m`, an optional `dplus_target_m`),
the climb and descent intents and whether it carries prescribed efforts. Absent, a field
takes its default: easy climbs (hard on a hill session, whose climbs are the repetitions),
relaxed descents, a steady run. The write-time rules refuse a prescription that
contradicts itself before the run, such as a cap on the session's mean HR over efforts.

A session made of repetitions (`session_kinds.REPETITIONS`) may type its dose: how many
(`reps`), how long each (`rep_seconds`), the recovery between two (`recovery_seconds`)
and, off a hill, the pace of a repetition (`rep_pace_s`). The progression engine reads
this dose, and the debrief holds the repetitions run to their pace. A dose served from the
catalogue names its session type (`session_type`) and the level of its intent it is
served at (`level`), the two together: the run lineages follow that level. A type no dose
carries is served in blocks instead (`blocks`), its size apart (`size`, none for a fixed
form): the engine expands them from the catalogue (`with_blocks`), each segment at an
effort, never a typed pace. A dose one
step above the ceiling of its lineage declares why (`override_reason`) and the prediction
sealed on it (`override_prediction`); `redline.analysis.progression_runs` checks the rest.
"""

from __future__ import annotations

from collections.abc import Callable

from redline.coach.fr import plan as text

from . import session_kinds, session_types
from .session_types import SessionTypes
from .vocabulary import (
    ClimbIntent,
    DescentIntent,
    PaceDomain,
    SessionStatus,
    SessionStructure,
    SizeUnit,
)

#: The relief caps apply on foot; the intents to runs only.
RELIEF_FAMILIES = frozenset({"run", "hike"})
INTENT_FIELDS = ("climb_intent", "power_hike_from_pct", "descent_intent", "structure")
RELIEF_FIELDS = ("dplus_cap_m", "dplus_target_m", "dminus_cap_m")
DOSE_FIELDS = ("reps", "rep_seconds", "recovery_seconds", "rep_pace_s")
OVERRIDE_FIELDS = ("override_reason", "override_prediction")
TYPE_FIELDS = ("session_type", "level", "size", "blocks")
PORTION_FIELDS = ("portion_km", "portion_domain", "portion_rising")
FIELDS = (*RELIEF_FIELDS, *INTENT_FIELDS, *DOSE_FIELDS, *OVERRIDE_FIELDS, *TYPE_FIELDS,
          *PORTION_FIELDS)


def climb_intent(session: dict) -> ClimbIntent:
    declared = session.get("climb_intent")
    if declared is not None:
        return ClimbIntent(declared)
    return ClimbIntent.HARD if session.get("workout") == session_kinds.HILLS else ClimbIntent.EASY


def descent_intent(session: dict) -> DescentIntent:
    declared = session.get("descent_intent")
    return DescentIntent.RELAXED if declared is None else DescentIntent(declared)


def structure(session: dict) -> SessionStructure:
    declared = session.get("structure")
    return SessionStructure.STEADY if declared is None else SessionStructure(declared)


def has_efforts(session: dict) -> bool:
    """Prescribed efforts: their pace and their HR are the prescription's, not the
    athlete's choice."""
    return (structure(session) == SessionStructure.EFFORTS
            or climb_intent(session) == ClimbIntent.HARD)


def relief_of(session: dict) -> str:
    """The relief allowed, as the athlete reads it; empty when none is declared."""
    up, target, down = (session.get("dplus_cap_m"), session.get("dplus_target_m"),
                        session.get("dminus_cap_m"))
    if up is not None and up == down and target is None:
        return text.RELIEF_BOTH_CAP.format(cap=up)
    parts = []
    if target is not None and up is not None:
        parts.append(text.DPLUS_TARGET_AND_CAP.format(target=target, cap=up))
    elif target is not None:
        parts.append(text.DPLUS_TARGET.format(target=target))
    elif up is not None:
        parts.append(text.DPLUS_CAP.format(cap=up))
    if down is not None:
        parts.append(text.DMINUS_CAP.format(cap=down))
    return ", ".join(parts)


def _duration(seconds: int) -> str:
    minutes, rest = divmod(seconds, 60)
    if not minutes:
        return text.SECONDS.format(seconds=rest)
    return text.MINUTES.format(minutes=minutes) + (f" {rest:02d}" if rest else "")


def dose_of(session: dict) -> str:
    """The repetitions as the athlete reads them; empty when none is typed."""
    reps, seconds = session.get("reps"), session.get("rep_seconds")
    if reps is None or seconds is None:
        return ""
    line = text.REPS.format(reps=reps, duration=_duration(seconds))
    if session.get("recovery_seconds") is not None:
        line += text.RECOVERY.format(duration=_duration(session["recovery_seconds"]))
    if session.get("rep_pace_s") is not None:
        minutes, rest = divmod(session["rep_pace_s"], 60)
        line += text.REP_PACE.format(pace=f"{minutes}:{rest:02d}")
    return line


def _length(seconds: int | None, metres: int | None) -> str:
    if seconds is not None:
        return _duration(seconds)
    assert metres is not None, "a segment runs for seconds or metres"
    if metres >= 1000 and metres % 1000 == 0:
        return text.KILOMETRES.format(km=metres // 1000)
    return text.METRES.format(metres=metres)


#: What a segment is run at in words, from its domain and its seconds; None: its domain's
#: effort in words.
Effort = Callable[[PaceDomain, "int | None"], "str | None"]


def _effort(domain: str, seconds: int | None, effort: Effort | None) -> str:
    rendered = effort(PaceDomain(domain), seconds) if effort is not None else None
    return rendered or text.DOMAINS[domain]


def _segment_text(segment: dict, effort: Effort | None) -> str:
    line = text.SEGMENT.format(length=_length(segment.get("seconds"), segment.get("metres")),
                               effort=_effort(segment["domain"], segment.get("seconds"), effort))
    recovery = segment.get("recovery")
    if recovery is not None:
        kind = (_effort(recovery["domain"], recovery.get("seconds"), effort)
                if recovery.get("domain") else text.RECOVERY_KINDS[recovery["kind"]])
        line += text.SEGMENT_RECOVERY.format(
            length=_length(recovery.get("seconds"), recovery.get("metres")), kind=kind)
    return line


def blocks_of(session: dict, effort: Effort | None = None) -> list[str]:
    """The blocks of a session served in blocks as the athlete reads them, one line each,
    each segment at its effort in words unless `effort` renders it; empty for any other."""
    lines = []
    for block in session.get("blocks") or []:
        segments = text.SEGMENTS_JOINED.join(_segment_text(segment, effort)
                                             for segment in block["segments"])
        lines.append(segments if block["repeat"] == 1 else
                     text.BLOCK_REPEATED.format(repeat=block["repeat"], segments=segments))
    return lines


def with_blocks(previous: dict | None, current: dict, catalogue: SessionTypes) -> dict:
    """The revision with each session served in blocks given the blocks of its type at
    its size, expanded from `catalogue`. A session whose type and size the previous
    revision held keeps the blocks it had: a plan taken is never rewritten by a later
    catalogue."""
    before = {session["id"]: session for session in (previous or {}).get("sessions") or []}
    sessions = []
    for session in current.get("sessions") or []:
        kind = catalogue.named(session.get("session_type") or "")
        held = before.get(session.get("id"))
        if (kind is None or session_types.repeated(kind) or session.get("reps") is not None
                or (kind.size.unit == SizeUnit.FIXED) != (session.get("size") is None)):
            sessions.append(session)
        elif (held is not None and held.get("blocks") is not None
              and all(held.get(name) == session.get(name) for name in ("session_type", "size"))):
            sessions.append({**session, "blocks": held["blocks"]})
        else:
            sessions.append({**session, "blocks": session_types.payload(
                session_types.expand(kind, session.get("size")))})
    return {**current, "sessions": sessions}


def portion_of(session: dict) -> str:
    """The portion a long run ends on as the athlete reads it; empty without one."""
    km, domain = session.get("portion_km"), session.get("portion_domain")
    if km is None or domain is None:
        return ""
    template = text.PORTION_RISING if session.get("portion_rising") else text.PORTION
    return template.format(km=f"{float(km):g}".replace(".", ","), effort=text.DOMAINS[domain])


def readout(session: dict, effort: Effort | None = None) -> list[str]:
    """What the declared prescription asks, in reading order: repetitions or blocks, a
    long run's portion, relief, climbs, descents, efforts. A default the coach did not
    declare is not shown. `effort` renders each block's segments at their pace."""
    parts = [dose_of(session), *blocks_of(session, effort), portion_of(session),
             relief_of(session)]
    if session.get("climb_intent") is not None:
        parts.append(text.CLIMB_INTENTS[climb_intent(session)].format(
            grade=session.get("power_hike_from_pct")))
    if session.get("descent_intent") is not None:
        parts.append(text.DESCENT_INTENTS[descent_intent(session)])
    if session.get("structure") == SessionStructure.EFFORTS:
        parts.append(text.EFFORTS)
    return [part for part in parts if part]


def _mean_hr_cap_refused(session: dict) -> bool:
    return session.get("hr_cap_bpm") is not None and has_efforts(session)


def session_errors(session: dict, where: str) -> list[str]:
    """What a single planned session's typed prescription contradicts."""
    if session.get("status") == SessionStatus.CANCELLED:
        return []
    problems = []
    workout = session.get("workout")
    family = session_kinds.family(workout) if workout in session_kinds.BY_SLUG else None
    if family not in RELIEF_FAMILIES:
        problems += [f"{where}.{name}: only a run or a hike carries relief"
                     for name in RELIEF_FIELDS if session.get(name) is not None]
    if family != "run":
        problems += [f"{where}.{name}: only a run carries a climb or descent intent or a "
                     "structure" for name in INTENT_FIELDS if session.get(name) is not None]
        return problems
    target, cap = session.get("dplus_target_m"), session.get("dplus_cap_m")
    if target is not None and cap is not None and target > cap:
        problems.append(f"{where}: D+ target {target} m above the cap {cap} m")
    declared = session.get("climb_intent")
    if declared is not None and (declared == ClimbIntent.HARD) != (workout == session_kinds.HILLS):
        problems.append(f"{where}.climb_intent: hard climbs belong to a hill session, and a "
                        "hill session's climbs are hard")
    if (climb_intent(session) == ClimbIntent.POWER_HIKE) != (
            session.get("power_hike_from_pct") is not None):
        problems.append(f"{where}.power_hike_from_pct: the grade brisk walking starts at "
                        "goes with climb_intent=power_hike, and only with it")
    if session.get("structure") is not None and workout not in session_kinds.EASY_RUNS:
        problems.append(f"{where}.structure: only an easy or long run declares a structure; "
                        "a quality session's structure is its workout")
    return problems + _dose_errors(session, where) + _portion_errors(session, where)


def _dose_errors(session: dict, where: str) -> list[str]:
    declared = [name for name in (*DOSE_FIELDS, *OVERRIDE_FIELDS, *TYPE_FIELDS)
                if session.get(name) is not None]
    if not declared:
        return []
    workout = session.get("workout")
    if workout not in session_kinds.REPETITIONS:
        return [f"{where}.{name}: only a session of repetitions types its dose"
                for name in declared]
    problems = []
    if (session.get("reps") is None) != (session.get("rep_seconds") is None):
        problems.append(f"{where}: reps and rep_seconds go together")
    blocks = session.get("blocks") is not None
    if blocks:
        problems += [f"{where}.{name}: a session served in blocks types no repetitions; "
                     "each segment runs at its effort" for name in declared
                     if name in DOSE_FIELDS]
        if session.get("session_type") is None:
            problems.append(f"{where}.blocks: only a session type is served in blocks")
    elif session.get("reps") is None:
        problems += [f"{where}.{name}: needs reps and rep_seconds, or the blocks of its "
                     "session type" for name in declared
                     if name in ("recovery_seconds", "rep_pace_s", *OVERRIDE_FIELDS,
                                 *TYPE_FIELDS)]
    if session.get("size") is not None and not blocks:
        problems.append(f"{where}.size: the size of a session served in blocks; a dose "
                        "says its repetitions")
    if (session.get("override_reason") is None) != (session.get("override_prediction") is None):
        problems.append(f"{where}: override_reason and override_prediction go together")
    if (session.get("session_type") is None) != (session.get("level") is None):
        problems.append(f"{where}: session_type and level go together")
    if session.get("rep_pace_s") is not None and workout == session_kinds.HILLS:
        problems.append(f"{where}.rep_pace_s: a hill repetition is run by its effort; its "
                        "pace is the grade's")
    return problems


def _portion_errors(session: dict, where: str) -> list[str]:
    declared = [name for name in PORTION_FIELDS if session.get(name) is not None]
    if not declared:
        return []
    if session.get("workout") != session_kinds.LONG:
        return [f"{where}.{name}: only a long run ends on a portion" for name in declared]
    if (session.get("portion_km") is None) != (session.get("portion_domain") is None):
        return [f"{where}: portion_km and portion_domain go together"]
    if session.get("portion_rising") is not None and session.get("portion_km") is None:
        return [f"{where}.portion_rising: needs portion_km and portion_domain"]
    return []


def errors(previous: dict | None, current: dict, where: str = "revision") -> list[str]:
    """The typed prescription of a new revision. A mean HR cap over efforts the previous
    revision already held on the same session is carried, not given: refusing it would
    block every revision of a week planned before the rule."""
    before = {session["id"]: session for session in (previous or {}).get("sessions") or []}
    problems = []
    for session in current.get("sessions") or []:
        label = f"{where}.{session.get('id', '?')}"
        problems += session_errors(session, label)
        held = before.get(session.get("id"))
        if (session.get("status") != SessionStatus.CANCELLED and _mean_hr_cap_refused(session)
                and not (held is not None and _mean_hr_cap_refused(held)
                         and held.get("hr_cap_bpm") == session.get("hr_cap_bpm"))):
            problems.append(f"{label}.hr_cap_bpm: no cap on the session's mean HR over "
                            "prescribed efforts -- the efforts raise it by design; leave "
                            "hr_zone and hr_cap_bpm out")
    return problems
