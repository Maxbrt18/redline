"""Validation and rendering of the canonical weekly plans stored in PostgreSQL.

The Obsidian journals are read-only projections of them.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise

from redline.coach import dates
from redline.coach.fr import plan as text

from . import (
    formats,
    iso_week,
    paths,
    prescription,
    rulebook,
    session_kinds,
    transitions,
    typography,
)
from . import program as strength_program
from .program import GATE_SCHEMA as STRENGTH_GATE_SCHEMA
from .schema import Schema, SchemaError, field
from .vocabulary import (
    INTENT_STATUSES,
    SESSION_OVERRIDES,
    SETTLED_STATUSES,
    CarbMix,
    ClimbIntent,
    Cut,
    Decider,
    DescentIntent,
    OverrideReason,
    OverrideTarget,
    PaceDomain,
    SessionPriority,
    SessionStatus,
    SessionStructure,
)

STAMP_RE = r"20\d{2}-\d{2}-\d{2}T.+"
BLOCK = "WEEK_PLAN"
#: The program block of a journal before the projection fills it.
EMPTY_BLOCK = f"<!-- {BLOCK}_START -->\n<!-- {BLOCK}_END -->"

KINDS = tuple(dict.fromkeys(session_kinds.family(slug) for slug in session_kinds.PLANNED))
WORKOUTS = session_kinds.PLANNED
HARD_WORKOUTS = session_kinds.DEMANDING


STRENGTH_SPEC_SCHEMA = Schema("strength modulation", [
    field("loads", list, required=False, maximum=20,
          item=field("load", dict, schema=strength_program.PRESCRIBED_LOAD_SCHEMA)),
    field("variant", str, required=False,
          note="a variant declared by the workout note"),
    field("half_dose", bool, required=False),
    field("drop", list, required=False, item=field("slug", str)),
    field("note", str, required=False, maximum=300),
    field("duration_min", int, required=False, minimum=5, maximum=120),
    field("gate", dict, required=False, schema=STRENGTH_GATE_SCHEMA),
])

SESSION_SCHEMA = Schema("planned session", [
    field("id", str, pattern=formats.KEY),
    # Human-facing text is part of the persisted transaction. Renderers must
    # never maintain a second, incomplete taxonomy of workout labels.
    field("title", str, minimum=1),
    field("date", str, pattern=formats.DATE, note="YYYY-MM-DD"),
    field("start_time", str, required=False, pattern=formats.TIME,
          note="HH:MM, the athlete's local time; absent when no slot is set"),
    field("kind", str, choices=KINDS),
    field("workout", str, choices=WORKOUTS),
    field("routine", str, required=False, pattern=formats.SLUG,
          note="the strength routine, as its note declares it; strength only"),
    field("status", str, choices=tuple(SessionStatus)),
    field("distance_target_km", float, required=False, minimum=0),
    field("distance_cap_km", float, required=False, minimum=0),
    field("duration_cap_min", int, required=False, minimum=1),
    # Read in revisions written before the expected RPE; a new revision gives none
    # (`rpe_band_errors`). Never shown nor compared.
    field("rpe_min", int, required=False, minimum=0, maximum=10),
    field("rpe_max", int, required=False, minimum=0, maximum=10),
    field("hr_zone", str, required=False),
    field("hr_cap_bpm", int, required=False, minimum=80, maximum=220,
          note="cap on the session's AVERAGE heart rate, in bpm: the figure hr_zone "
               "states in words; required on write with hr_zone"),
    field("cadence_target", int, required=False, minimum=120, maximum=220),
    # The typed prescription of a run (`redline.model.prescription`): relief allowed,
    # what the climbs and descents ask, steady or with prescribed efforts.
    field("dplus_cap_m", int, required=False, minimum=0, maximum=10000,
          note="most elevation gain the route may hold, in metres"),
    field("dplus_target_m", int, required=False, minimum=0, maximum=10000,
          note="elevation gain the route should hold, in metres; at most dplus_cap_m"),
    field("dminus_cap_m", int, required=False, minimum=0, maximum=10000,
          note="most elevation loss the route may hold, in metres"),
    field("climb_intent", str, required=False, choices=tuple(ClimbIntent),
          note="what the climbs ask; absent, easy (hard on a hill session)"),
    field("power_hike_from_pct", int, required=False, minimum=3, maximum=40,
          note="the grade, in %, brisk walking starts at; with climb_intent=power_hike only"),
    field("descent_intent", str, required=False, choices=tuple(DescentIntent),
          note="what the descents ask; absent, relaxed"),
    field("reps", int, required=False, minimum=1, maximum=60,
          note="repetitions of a session made of them; with rep_seconds"),
    field("rep_seconds", int, required=False, minimum=10, maximum=3600,
          note="the duration of one repetition, in seconds"),
    field("recovery_seconds", int, required=False, minimum=0, maximum=1800,
          note="the recovery between two repetitions, in seconds"),
    field("rep_pace_s", int, required=False, minimum=120, maximum=900,
          note="the pace of a repetition, in s/km; not on a hill session"),
    field("override_reason", str, required=False, choices=tuple(OverrideReason),
          note="why the dose goes one step above its lineage's ceiling; with "
               "override_prediction"),
    field("override_prediction", str, required=False, pattern=formats.KEY,
          note="the key of the open prediction sealed on that step"),
    field("session_type", str, required=False, pattern=formats.SLUG,
          note="the session type of the catalogue the dose is served from; with level"),
    field("level", int, required=False, minimum=0, maximum=12,
          note="the level of its intent the session type is served at"),
    field("size", int, required=False, minimum=1, maximum=42195,
          note="the size of a session type served in blocks at its level: its repetitions, "
               "metres or fast minutes; absent for a fixed form"),
    field("portion_km", float, required=False, minimum=0.1, maximum=60,
          note="the kilometres a long run ends on at an effort; with portion_domain"),
    field("portion_domain", str, required=False, choices=tuple(PaceDomain),
          note="the effort a long run's portion runs at"),
    field("portion_rising", bool, required=False,
          note="the portion rises from the easy pace to its effort instead of holding it"),
    field("blocks", list, required=False, minimum=1, maximum=20,
          item=field("block", dict),
          note="the blocks of a session type no dose carries, expanded by the engine from "
               "session_type and size; never written by hand"),
    field("key_position", int, required=False, minimum=0, maximum=9,
          note="the key session of the week's cycle version this session runs, by its "
               "position in the week (0: the test)"),
    field("structure", str, required=False, choices=tuple(SessionStructure),
          note="an easy or long run run steady, or with prescribed efforts (a pyramid, "
               "strides, a structure set by the group); absent, steady"),
    field("demanding", bool),
    field("priority", str, required=False, choices=tuple(SessionPriority),
          note="what the session weighs when days run short: key is never dropped by a "
               "reorganisation, optional goes first; absent, key when demanding, support "
               "otherwise"),
    field("transition", str, required=False, pattern=formats.SLUG,
          note="a kind absent from the window of rule n8, one of the rulebook's; "
               "absent for a session already known"),
    field("location_label", str, required=False),
    field("carbs_target_g_h", int, required=False, minimum=0, maximum=150,
          note="experimental fuelling target in grams of carbohydrate per hour"),
    field("carbs_mix", str, required=False, choices=tuple(CarbMix),
          note="the sugars the target is taken as; required above the rulebook's mix "
               "threshold"),
    field("strength", dict, required=False, schema=STRENGTH_SPEC_SCHEMA,
          note="typed modulations; the session and its exercises come from the workout"),
    field("note", str, required=False),
    field("sources", list, minimum=1, item=field("source", str)),
])

GATE_WHEN = ("before", "after")


# A dated condition is typed so it cannot be prescribed around once due.
#
# `when` is the central question and is asked at write time. A dated gate is one of two
# very different things:
#
#   before -- a PRECONDITION. Its answer exists before the sessions it holds, and while
#             it is missing those sessions are not prescribed.
#   after  -- an OBSERVATION. Its answer exists only once the session is done. It
#             informs what follows and holds nothing, because it cannot hold anything
#             without waiting on itself.
#
# An observation written as a precondition would hold the very session it asks about.
# A gate must decide, and "before" requires a `holds` that NAMES the held sessions.
GATE_SCHEMA = Schema("dated gate", [
    field("id", str, pattern=formats.KEY),
    field("due", str, pattern=formats.DATE, note="YYYY-MM-DD"),
    field("when", str, choices=GATE_WHEN,
          note="before = precondition, holds the sessions of `holds`; "
               "after = observation, holds nothing"),
    field("holds", list, required=False, item=field("session", str),
          note="the ids of the sessions this gate holds -- "
               "required when when=before, forbidden when when=after"),
    field("question", str, minimum=10, note="what to ask the athlete that day"),
    field("on_fail", str, minimum=3, note="what becomes of the plan if the answer is bad"),
])

CHANGE_FIELDS = (
    "added", "removed", "title", "date", "start_time", "workout", "status",
    "distance_target_km", "distance_cap_km", "duration_cap_min", "rpe_min",
    "rpe_max", "hr_zone", "cadence_target", "demanding", "priority", "transition",
    # `calibration` stays valid: existing revisions carry it in their `changes`, and
    # they are re-read and validated in full.
    "calibration",
    "carbs_target_g_h", "carbs_mix", "location_label", "strength", "note",
    *prescription.FIELDS,
)

#: A restriction names its premise as a type. A restriction without a premise is the most
#: frequent prescription error, and free-text reminders did not prevent it. A free-text
#: `rule` cannot be verified; a rulebook identifier and an `evidence` fact can. `request`
#: covers what the athlete asked for directly.
REQUEST_RULE = "request"


def restriction_rules() -> tuple[str, ...]:
    """The premises of a restriction: the instance rulebook's rules, or a request."""
    return (*(rule.id for rule in rulebook.current().rules), REQUEST_RULE)


#: Prefixes of a FACT: what the ledger, Strava, an opinion or a gate said.
#: A rulebook rule applies only to a fact; a request comes from a message.
_FACT_TRIGGER = re.compile(r"^(?:observation|exposure|medical|gate|incident|strength|strava):")
_REQUEST_TRIGGER = re.compile(r"^(?:messenger|request|availability):")

def _known_rule(restriction: dict) -> list[str]:
    """The named rule exists in the instance rulebook, read at validation time."""
    if restriction["rule"] in restriction_rules():
        return []
    return [f"field `rule`: {restriction['rule']!r} unknown "
            f"(expected: {', '.join(restriction_rules())})"]


RESTRICTION_SCHEMA = Schema("restriction premise", [
    field("rule", str, minimum=1,
          note="the id of the rulebook rule that imposes the restriction, or request"),
    field("fact", str, minimum=3,
          note="an exact entry of evidence: the fact that triggers the rule"),
], check=_known_rule)

CHANGE_SCHEMA = Schema("session change evidence", [
    field("session_id", str, pattern=formats.KEY),
    field("fields", list, minimum=1,
          item=field("field", str, choices=CHANGE_FIELDS)),
    field("trigger", str, minimum=3,
          note="an exact entry of evidence that triggers this change"),
    field("context", str, minimum=3,
          note="the context or confirmed intent that gives the evidence its meaning"),
    field("rule", str, minimum=3,
          note="the coaching rule applied to this evidence"),
    # Optional on read: older revisions do not carry it.
    # Required on write for any restriction (`change_evidence_errors`).
    field("restriction", dict, required=False, schema=RESTRICTION_SCHEMA,
          note="required when the session is removed, cancelled or reduced"),
])

ALTERNATIVE_SCHEMA = Schema("rejected option", [
    field("option", str, minimum=3, note="the option considered and not chosen"),
    field("rejected_because", str, minimum=3, note="why it was set aside"),
])


def _decision_coherent(decision: dict) -> list[str]:
    by, rule = decision["by"], decision.get("rule")
    if by == Decider.RULE and not rule:
        return ["field `rule`: required when `by` is rule -- the rulebook id that decided"]
    if by != Decider.RULE and rule:
        return [f"field `rule`: only for `by` rule, not {by}"]
    if by == Decider.JUDGMENT and not decision["alternatives"]:
        return ["field `alternatives`: a judgment names at least one option it set aside"]
    return []


DECISION_SCHEMA = Schema("decision", [
    field("by", str, choices=tuple(Decider),
          note="rule (a rulebook rule left no choice), judgment, or request"),
    field("rule", str, required=False, minimum=1),
    field("alternatives", list, item=field("alternative", dict, schema=ALTERNATIVE_SCHEMA),
          note="the options considered and set aside, with the reason"),
], check=_decision_coherent)

def _override_coherent(override: dict) -> list[str]:
    named = override.get("session") is not None
    if named != (override.get("target") in SESSION_OVERRIDES):
        return ["field `session`: names the session of a key_dose or rep_pace override, "
                "and only theirs"]
    return []


#: One step beyond the week's cycle version (`redline.model.cycle_gate`), sealed on an
#: open prediction like a dose above its lineage's ceiling.
CYCLE_OVERRIDE_SCHEMA = Schema("cycle override", [
    field("target", str, choices=tuple(OverrideTarget)),
    field("session", str, required=False, pattern=formats.KEY,
          note="the id of the session, for key_dose and rep_pace"),
    field("reason", str, choices=tuple(OverrideReason)),
    field("prediction", str, pattern=formats.KEY,
          note="the key of the open prediction sealed on that step"),
], check=_override_coherent)

#: Computed by the engine when the revision is written (`analysis.decision_state`).
STATE_SNAPSHOT_SCHEMA = Schema("decision state", [
    field("as_of", str, pattern=formats.DATE),
    field("week_km_done", float, minimum=0),
    field("pain_max_7d", dict),
    field("daily", dict, required=False),
])

REVISION_SCHEMA = Schema("weekly revision", [
    field("revision", int, minimum=1),
    field("computed_at", str, pattern=STAMP_RE, note="ISO 8601 date-time"),
    field("reason", str, minimum=3),
    field("evidence", list, minimum=1, item=field("evidence", str)),
    field("constraints", list, item=field("constraint", str)),
    # Optional so history can be read; required at the `revise` boundary as soon as a
    # future prescription changes (see `change_evidence_errors`).
    field("changes", list, required=False,
          item=field("change", dict, schema=CHANGE_SCHEMA)),
    # Optional: older revisions carry none, and a week that conditions nothing on a date
    # is the normal case.
    field("gates", list, required=False,
          item=field("gate", dict, schema=GATE_SCHEMA)),
    # Optional on read: older revisions do not carry it.
    # Required on write once the week is running (`typed_target_errors`).
    field("volume_target_km", float, required=False, minimum=1, maximum=200,
          note="running volume targeted over the whole week, in km, the race aside"),
    field("sessions", list, minimum=1,
          item=field("session", dict, schema=SESSION_SCHEMA)),
    # Optional on read: older revisions carry neither. Required on write
    # (`decision_errors`); the snapshot is the engine's, never the model's.
    field("decision", dict, required=False, schema=DECISION_SCHEMA),
    field("state_snapshot", dict, required=False, schema=STATE_SNAPSHOT_SCHEMA),
    field("cycle_overrides", list, required=False, maximum=len(OverrideTarget) * 4,
          item=field("cycle override", dict, schema=CYCLE_OVERRIDE_SCHEMA)),
    # The engine's draft the first revision was written against; the service's, never the
    # model's (`redline.analysis.weekly_draft`).
    field("draft", dict, required=False),
])

#: What the coach proposes when the athlete asks for more than a reorganisation: one to
#: three full revisions of the week, none active until the athlete takes one.
PROPOSALS_SCHEMA = Schema("proposals", [
    field("proposals", list, minimum=1, maximum=3, item=field("proposal", dict, schema=Schema(
        "proposal", [
            field("title", str, minimum=3, maximum=80, note="what the proposal does, in a line"),
            field("body", str, minimum=10, maximum=400,
                  note="why, for the athlete, in two or three sentences"),
            field("revision", dict, note="the full next revision, as `revise` takes it"),
        ]))),
])

WEEKLY_PLAN_SCHEMA = Schema("weekly plan", [
    field("week", str, pattern=iso_week.PATTERN, note="YYYY-WNN"),
    field("revisions", list, minimum=1,
          item=field("revision", dict, schema=REVISION_SCHEMA)),
])


def now_stamp() -> str:
    """The real instant of the write, in local time with its offset.

    A single function, patchable in tests. `computed_at` is the engine's, never the
    model's: the model has no clock.
    """
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


# `title` and `note` are the ONLY two revision fields sent verbatim to the athlete --
# morning text message and program card. `reason`, `evidence` and `constraints` are the
# archive and are never sent. A schema that accepts any string in a field it PUBLISHES
# protects nothing.
#
# Append-only: already-written revisions cannot be repaired. The rule therefore judges
# only what is written from now on, otherwise an old revision would become invalid and
# block all prescription. ISO string comparison, like the rest of the module
# (`gate["due"] < written_on`): all `computed_at` values carry the same local offset.
def _text_errors(text: str, where: str, label: str, gate_ids: list[str]) -> list[str]:
    """`title`/`note`: what the athlete reads, judged as such."""
    problems = []
    for gate_id in gate_ids:
        if gate_id in text:
            problems.append(
                f"{where}: {label} cites the dated gate `{gate_id}` -- this text goes to "
                "the athlete's phone and to the card; the internal machinery stays in "
                "reason/evidence")
    return problems


def written_text_errors(revision: dict, where: str = "revision") -> list[str]:
    """The forbidden marks in the text of ONE revision about to be written.

    Called by `redline week-plan revise` on the NEW revision, never by `validate()`. History is
    append-only and `revise` validates the whole plan: the same rule in `semantic_errors`
    would reject today's revision because of an older text, blocking the coach on an
    uncorrectable fault. Here only what comes in is judged, and the program cleans up as
    it is revised.

    Every prose field is checked, not only `title`/`note`: `as_json()` renders the ENTIRE
    ACTIVE revision, so `reason`, `evidence`, `constraints` and the gate text are fed back
    to the coach on every prescriptive turn just like them.
    """
    problems = []
    for label in ("reason",):
        if revision.get(label):
            problems += typography.errors(revision[label], where, label)
    for label in ("evidence", "constraints"):
        for index, item in enumerate(revision.get(label) or []):
            problems += typography.errors(item, where, f"{label}[{index}]")
    for gate in revision.get("gates") or []:
        for label in ("question", "on_fail"):
            if gate.get(label):
                problems += typography.errors(
                    gate[label], f"{where}.gate[{gate.get('id', '?')}]", label)
        # Walking is never asked about: the athlete reports any discomfort unprompted.
        # A precondition holds no session: blocking gates do not fail on their criterion,
        # and session changes come from athlete messages. The condition is written in the
        # session itself, and the logbook's "clear" alert triggers it.
        if gate.get("when") == "before":
            problems.append(
                f"{where}.gate[{gate.get('id', '?')}]: a precondition no longer holds a "
                "session. Write the condition in the session's note (if the trace is clear "
                "this morning: rest); the notebook alerts on a clear trace. A gate is only "
                "for an observation (when=after).")
    for session in revision.get("sessions") or []:
        for label in ("title", "note"):
            if session.get(label):
                problems += typography.errors(
                    session[label], f"{where}.{session.get('id', '?')}", label)
    return problems


def intention_errors(revision: dict, where: str = "revision") -> list[str]:
    """Refuse to copy execution into a new revision.

    The read schema keeps ``done`` for historical plans and for views enriched from the
    cycles. The write boundary is deliberately narrower: a revision says what is planned
    or cancelled, never what happened.
    """
    return [
        f"{where}.{session.get('id', '?')}: status=done belongs to the session "
        "cycle. Keep status=planned; the rendering adds 'done' from PostgreSQL."
        for session in revision.get("sessions") or []
        if session.get("status") not in INTENT_STATUSES
    ]


def typed_target_errors(revision: dict, where: str = "revision") -> list[str]:
    """The target volume and the HR cap are typed, like a future date.

    "About 41 km over five outings" lived in `constraints`, so nowhere the code could see
    it: the logbook could not show "14.1 / ~41 km" without reading prose. A new revision
    that prescribes running gives it as a number; the ledger remains the only source of
    what was run.
    """
    runs = [session for session in revision.get("sessions") or []
            if session.get("kind") == "run" and session.get("status") != SessionStatus.CANCELLED]
    problems = []
    if runs and revision.get("volume_target_km") is None:
        problems.append(f"{where}.volume_target_km: missing -- the running volume targeted "
                        "over the whole week, in km (sessions already done included, the "
                        "race aside), the one the constraints state in prose")
    # Same for HR: "Z1-Z2, 130-157 bpm" is readable but not comparable. The logbook sets
    # the fact (Strava average HR) against this cap. It stays out of CHANGE_FIELDS: it
    # duplicates `hr_zone`, whose every change already requires evidence, and the first
    # addition on an existing session is not a new prescription.
    problems.extend(
        f"{where}.{session.get('id', '?')}.hr_cap_bpm: missing -- the AVERAGE heart "
        f"rate cap in bpm that hr_zone `{session['hr_zone']}` states in words"
        for session in revision.get("sessions") or []
        if session.get("status") != SessionStatus.CANCELLED and session.get("hr_zone")
        and session.get("hr_cap_bpm") is None)
    return problems


def race_km(sessions: list[dict]) -> float:
    """The km of the races among a week's sessions, a cancelled one aside."""
    return sum(session.get("distance_target_km") or 0.0 for session in sessions
               if session.get("workout") == session_kinds.RACE
               and session.get("status") != SessionStatus.CANCELLED)


def expected_km(revision: Mapping) -> float | None:
    """The km a week is expected to run: its volume target, which leaves the race aside as
    the trame and the taper do, plus the race. What the week ran is read against it."""
    target = revision.get("volume_target_km")
    if target is None:
        return None
    return round(target + race_km(revision.get("sessions") or []), 1)


def rpe_band_errors(current: dict, where: str = "revision") -> list[str]:
    """Refuse an RPE band given to a session: its RPE is computed from its dose and read
    after it (`redline.analysis.expected_rpe`), never prescribed."""
    return [
        f"{where}.{session.get('id', '?')}: no rpe_min/rpe_max -- a session's RPE is "
        "computed from its dose and read after it; prescribe the intensity with "
        "hr_zone/hr_cap_bpm, the relief and climb intents, or the session's note"
        for session in current.get("sessions") or []
        if session.get("rpe_min") is not None or session.get("rpe_max") is not None]


def easy_bound_errors(previous: dict | None, current: dict,
                      where: str = "revision") -> list[str]:
    """Refuse an easy run bounded by both its duration and a distance: together they
    prescribe a pace, and an easy run is set by its effort. Run faster at the same heart
    rate, it covers more kilometres in its duration: form, not a fault.

    A pair the previous revision already held on the same session is carried, not given.
    """
    def bounds(session: dict) -> tuple:
        return (session.get("duration_cap_min"), session.get("distance_cap_km"),
                session.get("distance_target_km"))

    before = {session["id"]: bounds(session)
              for session in (previous or {}).get("sessions") or []}
    return [
        f"{where}.{session.get('id', '?')}: an easy run takes its duration "
        "(duration_cap_min) or its distance, not both -- together they prescribe a pace, "
        "and an easy run is set by its heart rate and its effort"
        for session in current.get("sessions") or []
        if session.get("workout") == session_kinds.EASY
        and session.get("status") != SessionStatus.CANCELLED
        and session.get("duration_cap_min") is not None
        and (session.get("distance_cap_km") is not None
             or session.get("distance_target_km") is not None)
        and before.get(session.get("id")) != bounds(session)]


def _session_errors(session: dict, where: str) -> list[str]:
    problems = []
    target, cap = session.get("distance_target_km"), session.get("distance_cap_km")
    if target is not None and cap is not None and target > cap:
        problems.append(f"{where}: target {target:g} km above the cap {cap:g} km")
    workout = session.get("workout")
    duration = session.get("duration_cap_min", 0)
    if workout in session_kinds.BY_SLUG and session.get("kind") != session_kinds.family(workout):
        problems.append(f"{where}: kind must be {session_kinds.family(workout)} "
                        f"for {workout}")
    expected_hard = (workout in HARD_WORKOUTS
                     or (workout == session_kinds.EASY
                         and duration > rulebook.current().parameters.hard_min_hours * 60))
    if session.get("demanding") != expected_hard:
        problems.append(
            f"{where}: demanding must be {str(expected_hard).lower()} for {workout}")
    if session.get("kind") == "run" and target is None and cap is None and duration == 0:
        problems.append(f"{where}: a run requires a target, a cap or a duration")
    if session.get("transition") and session.get("kind") == "rest":
        problems.append(f"{where}: a rest day is not a transition")
    if session.get("carbs_mix") is not None and session.get("carbs_target_g_h") is None:
        problems.append(f"{where}: carbs_mix only goes with a carbs_target_g_h")
    if session.get("carbs_target_g_h") is not None and workout not in session_kinds.FUELLED:
        problems.append(f"{where}: a fuelling target is only tested on "
                        + " or ".join(sorted(session_kinds.FUELLED)))
    is_strength = workout == session_kinds.STRENGTH
    for name in ("strength", "routine"):
        if session.get(name) is not None and not is_strength:
            problems.append(f"{where}: {name} only applies to a strength session")
    if is_strength and session.get("routine") is None:
        problems.append(f"{where}: routine missing -- the strength routine its note declares")
    if is_strength and session.get("strength") is None:
        problems.append(
            f"{where}: strength missing. Even without a modulation, write strength={{}} "
            "to freeze the card's prescription")
    return problems


def _strength_program_errors(session: dict, where: str) -> list[str]:
    """Resolve a strength prescription against its real program.

    The schema proves the shape of ``strength``; only ``Program.build`` can prove that
    its variant and exercises exist. Only the active revision is validated: append-only
    history may hold an old error that cannot be fixed, but a new revision must
    never activate it.
    """
    if session.get("workout") != session_kinds.STRENGTH or not session.get("routine"):
        return []
    selection = {
        "session": session["routine"],
        "date": session["date"],
        "sid": session["id"],
        **(session.get("strength") or {}),
    }
    try:
        strength_program.load(paths.vault_root()).build(selection)
    except Exception as exc:
        return [f"{where}.strength: cannot be prescribed -- {exc}"]
    return []


def _gate_typing_errors(gate: dict, where: str, sessions: list[dict]) -> list[str]:
    """`when` and `holds`: what a dated gate may hold.

    `when` is required. "Before" requires a `holds` naming the held sessions -- writing
    "I hold session A" next to a question asking how session A went is a visible
    contradiction.
    """
    problems = []
    when = gate["when"]
    holds = gate.get("holds")

    if when == "after" and holds:
        problems.append(
            f"{where}: when=after with `holds` -- an observation holds nothing. Its "
            "answer comes AFTER the sessions; it cannot be their condition.")
    if when == "before" and not holds:
        problems.append(
            f"{where}: when=before without `holds` -- name the sessions this gate "
            "holds. A gate that holds everything also holds the one whose answer it "
            "waits for.")

    known = {session["id"]: session["date"] for session in sessions}
    for session_id in holds or []:
        if session_id not in known:
            problems.append(
                f"{where}: `holds` cites `{session_id}`, which is not a session of "
                "this revision")
            continue
        # Holding a session already past when the question is asked has no effect: it
        # happened. That signals an observation was intended.
        if known[session_id] < gate["due"]:
            problems.append(
                f"{where}: holds `{session_id}` of {known[session_id]}, before the due "
                f"date {gate['due']} -- that session will already have happened. A "
                "condition that comes after its session is an observation (when=after).")
    return problems


def semantic_errors(plan: dict, where: str = "weekly_plan",
                    today: dt.date | None = None) -> list[str]:
    """Cross-revision and coaching invariants not expressible field by field."""
    problems = WEEKLY_PLAN_SCHEMA.errors(plan, where)
    if problems:
        return problems
    week = plan["week"]
    allowed = {day.isoformat() for day in iso_week.dates(week)}
    # The session and spacing rules are prescription guards, read with today's vocabulary,
    # rulebook and strength program: they judge the revision in force of a week still to
    # run. A closed week, or a revision replaced, has nothing left to prescribe, and the
    # rules may have changed since -- judging it that way would make its archive unreadable.
    prescribable = iso_week.sunday(week) >= (today or dt.date.today())
    revisions = plan["revisions"]
    numbers = [revision["revision"] for revision in revisions]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append(f"{where}: revisions not contiguous ({numbers})")
    for revision in revisions:
        prefix = f"{where}.revision[{revision['revision']}]"
        gates = revision.get("gates") or []
        gate_ids = [gate["id"] for gate in gates]
        written_on = revision["computed_at"][:10]
        sessions = revision["sessions"]
        ids = [session["id"] for session in sessions]
        if len(ids) != len(set(ids)):
            problems.append(f"{prefix}: duplicate session ids")
        problems.extend(transitions.per_week_errors(sessions, prefix))
        judged = revision is revisions[-1] and prescribable
        for session in sessions:
            if session["date"] not in allowed:
                problems.append(
                    f"{prefix}.{session['id']}: date {session['date']} outside {week}")
            if judged:
                problems.extend(_session_errors(session, f"{prefix}.{session['id']}"))
                problems.extend(_strength_program_errors(
                    session, f"{prefix}.{session['id']}"))
            for label in ("title", "note"):
                if session.get(label):
                    problems.extend(_text_errors(
                        session[label], f"{prefix}.{session['id']}", label, gate_ids))
        if judged:
            problems.extend(_spacing_errors(sessions, prefix))
            problems.extend(_quality_count_errors(sessions, prefix))

        if len(gate_ids) != len(set(gate_ids)):
            problems.append(f"{prefix}: duplicate dated gate ids")
        for gate in gates:
            where_gate = f"{prefix}.gate[{gate['id']}]"
            # A gate belongs to the week that carries it. A condition landing past Sunday
            # has a different owner -- `redline.deadlines`, whose overdue check already
            # exists -- otherwise it would sit in a plan nothing looks at once the week is
            # over.
            if gate["due"] not in allowed:
                problems.append(
                    f"{where_gate}: due date {gate['due']} outside {week} -- "
                    "a condition beyond Sunday goes to PostgreSQL through "
                    "redline fact-write deadline")
            if gate["due"] < written_on:
                problems.append(
                    f"{where_gate}: due date {gate['due']} before the revision "
                    f"was computed ({written_on})")
            problems.extend(_gate_typing_errors(gate, where_gate, sessions))

        hard_days = sorted({dt.date.fromisoformat(s["date"]) for s in sessions
                            if judged and s["status"] != SessionStatus.CANCELLED
                            and s["demanding"]})
        for first, second in pairwise(hard_days):
            if (second - first).days == 1:
                problems.append(
                    f"{prefix}: consecutive demanding days {first} and {second}")
    return problems


def _quality_count_errors(sessions: list[dict], prefix: str) -> list[str]:
    """Rule n1: no more quality sessions in the week than the rulebook allows."""
    most = rulebook.current().parameters.quality_sessions_per_week
    if most is None:
        return []
    quality = [session["id"] for session in sessions
               if session["status"] != SessionStatus.CANCELLED and is_quality(session)]
    if len(quality) <= most:
        return []
    return [f"{prefix}: {len(quality)} quality sessions ({', '.join(quality)}), rule n1 "
            f"allows {most} per week"]


def _spacing_errors(sessions: list[dict], prefix: str) -> list[str]:
    """Where the strength program lets a strength session go (`program.Placement`), read
    the way the reorganisation's search reads it."""
    try:
        placement = strength_program.load(paths.vault_root()).placement
    except strength_program.ProgramError:
        return []   # the program error itself is reported by _strength_program_errors
    active = [strength_program.Placed(session["id"], dt.date.fromisoformat(session["date"]),
                                      session["workout"], session["demanding"])
              for session in sessions if session["status"] != SessionStatus.CANCELLED]
    return [f"{prefix}: {problem}" for problem in placement.breaches(active)]


def validate(plan: dict, where: str = "weekly_plan",
             today: dt.date | None = None) -> dict:
    problems = semantic_errors(plan, where, today)
    if problems:
        raise SchemaError(problems)
    return plan


def active(plan: dict) -> dict:
    validate(plan)
    return plan["revisions"][-1]


#: What a revision says about itself rather than about the week: a patched revision never
#: inherits them, so the coach states its own reason, evidence, changes and decision, and
#: the engine stamps the rest (`plan_revision.checked`).
OWN_FIELDS = frozenset({"revision", "computed_at", "reason", "evidence", "changes",
                        "decision", "state_snapshot", "draft"})

#: The key that removes a session from a patched revision.
REMOVE = "remove"


def patched(base: dict, patch: dict, number: int) -> dict:
    """The revision `number` made of `base` and the fields `patch` names.

    Week-level fields absent from the patch are kept; the base's own fields are not
    (`OWN_FIELDS`). A patched session is merged field by field onto the base session of
    the same `id`; an unknown `id` adds a session, and `"remove": true` drops one. A
    revision then goes through the same checks as a full one: the patch only spares the
    coach from rewriting what does not change.
    """
    if not isinstance(patch, dict):
        raise SchemaError(["patch: a JSON object"])
    revision = {key: value for key, value in base.items() if key not in OWN_FIELDS}
    revision.update({key: value for key, value in patch.items() if key != "sessions"})
    revision["revision"] = number
    sessions = {session["id"]: dict(session) for session in base["sessions"]}
    for item in patch.get("sessions") or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise SchemaError(["patch: each session names its `id`"])
        if item.get(REMOVE) is True:
            if sessions.pop(item["id"], None) is None:
                raise SchemaError([f"patch: no session {item['id']} to remove"])
            continue
        sessions.setdefault(item["id"], {}).update(
            {key: value for key, value in item.items() if key != REMOVE})
    revision["sessions"] = list(sessions.values())
    return revision


def scheduled(sessions: list[dict]) -> list[dict]:
    """What is on the program: everything except what was cancelled.

    DESCRIPTIVE view -- it tells the week's story, completed sessions included. It is the
    one used by the journal, the card and the hot-cache.
    """
    return [session for session in sessions if session["status"] != SessionStatus.CANCELLED]


def remaining(sessions: list[dict], *, since: str = "") -> list[dict]:
    """What REMAINS to do from `since`: the PRESCRIPTIVE view.

    A completed or cancelled session commits to nothing, and that rule lives in one place
    only: a rendering never redefines what a session to do is, nor filters on date alone;
    it asks here.

    `since` is an INCLUSIVE bound: the current day stays prescribable until its session
    is done.
    """
    return [session for session in sessions
            if session["status"] not in SETTLED_STATUSES
            and session.get("date", "") >= since]


def due_gates(plan: dict, today: dt.date | None = None) -> list[dict]:
    """The dated gates whose day has come, of BOTH kinds.

    These are the questions to ask today and nothing else: `blocking_gates` says which
    ones hold a prescription. Confusing the two closes a door every time a question is
    asked.

    An answer is only obtained by ASKING the question: a due gate is the normal state of
    the morning it falls on, never a failure. Treating it as a broken program makes
    persistence reject the turn and drop the very message that asks the question.
    """
    return due_gates_of(active(plan), today)


def due_gates_of(revision: dict, today: dt.date | None = None) -> list[dict]:
    """The due gates of ONE revision, when it is already at hand.

    The service holds the active revision as JSON and has no plan to give `due_gates`.
    Keeping its own date comparison and its own partition by `when` would duplicate what
    this module declares, on exactly the boundary where a disagreement would show.
    """
    as_of = today or dt.date.today()
    return [gate for gate in (revision.get("gates") or [])
            if isinstance(gate, dict)
            and dt.date.fromisoformat(gate["due"]) <= as_of]


def split_by_when(gates: list[dict]) -> tuple[list[dict], list[dict]]:
    """(preconditions, observations) -- two instructions, never one bundle.

    Merging them lets an observation carry a precondition's ban on prescribing: the coach
    would ask the question AND hold the card of the session it is asked about.
    """
    return ([gate for gate in gates if gate["when"] == "before"],
            [gate for gate in gates if gate["when"] == "after"])


def blocking_gates(plan: dict, today: dt.date | None = None) -> list[dict]:
    """The due gates that really HOLD a prescription.

    `due_gates` returns both kinds, and treating the whole result as a block freezes the
    week on an observation whose answer requires doing the frozen session. Validation and
    persistence consult this function, not `due_gates`: a question asked is not a door
    closed.
    """
    return split_by_when(due_gates(plan, today))[0]


def gate_reasons(plan: dict, today: dt.date | None = None) -> list[str]:
    """The text of the due gates, as served to the coach."""
    return [text.GATE_REASON.format(due=gate["due"], question=gate["question"],
                                    on_fail=gate["on_fail"])
            for gate in blocking_gates(plan, today)]


def revision_json(revision: dict) -> str:
    return json.dumps(revision, ensure_ascii=False, indent=2)


def as_json(plan: dict) -> str:
    return revision_json(active(plan))




def distance_of(session: dict) -> str:
    """What COMMITS in distance or duration, in reading order.

    Single source. The text message, the journal and hot-cache, and the PNG card each used
    to carry their own version; a field added to `SESSION_SCHEMA` now needs one edit here
    and every rendering receives it.
    """
    target, cap = session.get("distance_target_km"), session.get("distance_cap_km")
    if target is not None and cap is not None:
        return text.DISTANCE_TARGET_AND_CAP.format(target=f"{target:g}", cap=f"{cap:g}")
    if cap is not None:
        return text.DISTANCE_CAP.format(cap=f"{cap:g}")
    if target is not None:
        return text.DISTANCE_TARGET.format(target=f"{target:g}")
    if session.get("duration_cap_min"):
        return text.DURATION_CAP.format(minutes=session["duration_cap_min"])
    return ""


def details_of(session: dict, *, cadence_unit: str = "", note: bool = True) -> list[str]:
    """Everything a session commits to, in order, without its title or status.

    The order is part of the contract: distance, HR zone, cadence, the typed
    prescription (relief, climbs, descents, efforts), fuelling, note. Each
    rendering only decides its separator and markup -- and `cadence_unit` is the one real
    difference, the journal naming the unit that the text message and the card leave
    implicit. `note=False` leaves the free-text note out, for a render that names only
    what changed.
    """
    details = [distance_of(session)]
    if session.get("hr_zone"):
        details.append(session["hr_zone"])
    if session.get("cadence_target"):
        details.append(text.CADENCE.format(cadence=session["cadence_target"], unit=cadence_unit))
    details += prescription.readout(session)
    if session.get("carbs_target_g_h") is not None:
        details.append(" ".join(filter(None, (
            text.CARBS.format(grams=session["carbs_target_g_h"]),
            text.CARBS_MIX.get(session.get("carbs_mix") or "")))))
    if note and session.get("note"):
        details.append(session["note"])
    return [part for part in details if part]


def _session_line(session: dict) -> str:
    day = dt.date.fromisoformat(session["date"])
    label = dates.weekday(day).capitalize()
    suffix = " · ".join(details_of(session, cadence_unit=text.CADENCE_UNIT))
    status = text.DONE if session["status"] == SessionStatus.DONE else session["status"]
    if session.get("transition"):
        status += text.WITH_TRANSITION.format(label=transitions.label(session["transition"]))
    line = text.SESSION_LINE.format(day=label, date=f"{day:%d/%m}", title=session["title"],
                                    status=status)
    return line + (f" · {suffix}" if suffix else "")


def render_journal(plan: dict) -> str:
    revision = active(plan)
    lines = [text.JOURNAL_TITLE.format(revision=revision["revision"]), "",
             text.JOURNAL_COMPUTED.format(computed_at=revision["computed_at"],
                                          reason=revision["reason"]), ""]
    if revision.get("volume_target_km") is not None:
        lines += [text.VOLUME_TARGET.format(km=f"{revision['volume_target_km']:g}"), ""]
    lines.extend(_session_line(session) for session in revision["sessions"])
    gates = revision.get("gates") or []
    for kind in GATE_WHEN:
        due = [gate for gate in gates if gate["when"] == kind]
        if not due:
            continue
        lines += ["", text.GATE_SECTIONS[kind], ""]
        lines.extend(text.GATE_LINE.format(day=gate["due"][8:], month=gate["due"][5:7],
                                           question=gate["question"], on_fail=gate["on_fail"])
                     for gate in due)
    attention = revision.get("constraints") or []
    if attention:
        lines += ["", text.ATTENTION + " · ".join(attention)]
    lines += ["", text.GENERATED]
    return "\n".join(lines)


def journal_skeleton(week: str, today: dt.date) -> str:
    """The journal of a week that has a program but no file yet.

    Creating it cannot be left to the model: the projector only writes into an existing
    file, so a program without a journal is canonical in the database yet invisible in
    Obsidian. The structure follows the existing journals; the program block is filled
    right after by the projection.
    """
    monday, sunday = iso_week.monday(week), iso_week.sunday(week)
    span = (f"{monday.day}-{dates.day_month(sunday)}" if monday.month == sunday.month
            else f"{dates.day_month(monday)} - {dates.day_month(sunday)}")
    frontmatter = f"---\ntype: weekly-review\nweek: {week}\nupdated: {today.isoformat()}\n---\n\n"
    return frontmatter + text.JOURNAL_SKELETON.format(
        week=week, span=span, block=EMPTY_BLOCK)


def with_block(journal: str) -> str:
    """`journal` with an empty program block where the skeleton puts it, under its title,
    when it has none: a journal written before the week had a program. Nothing else in
    it moves."""
    if f"<!-- {BLOCK}_START -->" in journal:
        return journal
    lines = journal.split("\n")
    title = next((index for index, line in enumerate(lines) if line.startswith("# ")), None)
    if title is not None:
        at = title + 1
    elif lines[0] == "---" and "---" in lines[1:]:
        at = lines.index("---", 1) + 1
    else:
        at = 0
    head, rest = lines[:at], lines[at:]
    while rest and not rest[0]:
        rest = rest[1:]
    return "\n".join([*head, *([""] if head else []), EMPTY_BLOCK, "", *rest])


def render_hot_cache(plan: dict) -> str:
    revision = active(plan)
    sessions = scheduled(revision["sessions"])
    compact = "; ".join(
        f"{dates.weekday(dt.date.fromisoformat(s['date']), 'abbreviated')} {s['title']}"
        + (text.HOT_CACHE_CAP.format(cap=f"{s['distance_cap_km']:g}")
           if s.get("distance_cap_km") is not None else "")
        for s in sessions)
    return text.HOT_CACHE.format(week=plan["week"], revision=revision["revision"],
                                 sessions=compact, file=plan["week"].lower())


#: A revision is read back before it is narrated.
#:
#: The coach composes the session table from memory and sends it on stdin; the CLI renders
#: the week as it IS, day by day, empty days and cancelled sessions included -- the only
#: rendering that shows them to the coach before it speaks. The diff says what moved, the
#: week says what results, and neither can be deduced from the other: an omission is only
#: visible in the second.
def _revision_index(revision: dict | None) -> dict[str, dict]:
    return {s["id"]: s for s in (revision or {}).get("sessions", [])}


def _day_label(stamp: str) -> str:
    day = dt.date.fromisoformat(stamp)
    return f"{dates.weekday(day, 'abbreviated')} {day:%d/%m}"


def _comparable(session: dict) -> tuple:
    """What deserves a change flag: what COMMITS, not prose."""
    return (session.get("title"), session.get("workout"), session.get("status"),
            session.get("distance_target_km"), session.get("distance_cap_km"),
            session.get("rpe_min"), session.get("rpe_max"), session.get("demanding"),
            session.get("transition"))


def changed_session_fields(previous: dict | None, current: dict,
                           as_of: str) -> dict[str, set[str]]:
    """The fields of each session not over before `as_of` that differ from `previous`:
    the `fields` a `changes` entry must name."""
    before, after = _revision_index(previous), _revision_index(current)
    changed: dict[str, set[str]] = {}
    for session_id in before.keys() | after.keys():
        old, new = before.get(session_id), after.get(session_id)
        relevant_dates = [session["date"] for session in (old, new) if session]
        if not relevant_dates or max(relevant_dates) < as_of:
            continue
        if old is None:
            changed[session_id] = {"added"}
            continue
        if new is None:
            changed[session_id] = {"removed"}
            continue
        # `done` is not an intent: `load_plan` sets it from the cycle, and
        # `intention_errors` requires `planned` on write. A session done earlier today
        # must therefore not count as "changed", or it would demand an impossible
        # justification and block every revision of the day.
        if old.get("status") == SessionStatus.DONE and new.get("status") == SessionStatus.PLANNED:
            old = {**old, "status": SessionStatus.PLANNED}
        fields = {name for name in CHANGE_FIELDS if name not in {"added", "removed"}
                  and old.get(name) != new.get(name)}
        if fields:
            changed[session_id] = fields
    return changed


def restrictions(old: dict, new: dict | None) -> list[Cut]:
    """What, from one revision to the next, REMOVES from a future session.

    Adding, moving or lengthening is not one: only restriction needs a typed premise.
    An already cancelled session cannot be restricted further.
    """
    if old.get("status") == SessionStatus.CANCELLED:
        return []
    if new is None:
        return [Cut.REMOVED]
    if new.get("status") == SessionStatus.CANCELLED:
        return [Cut.CANCELLED]
    found = []
    old_cap, new_cap = old.get("distance_cap_km"), new.get("distance_cap_km")
    if new_cap is not None and (
            (old_cap is not None and new_cap < old_cap)
            or (old_cap is None and old.get("distance_target_km") is not None
                and new_cap < old["distance_target_km"])):
        found.append(Cut.DISTANCE_CAP_LOWERED)
    old_target, new_target = old.get("distance_target_km"), new.get("distance_target_km")
    if old_target is not None and new_target is not None and new_target < old_target:
        found.append(Cut.DISTANCE_TARGET_LOWERED)
    old_minutes, new_minutes = old.get("duration_cap_min"), new.get("duration_cap_min")
    if old_minutes is not None and new_minutes is not None and new_minutes < old_minutes:
        found.append(Cut.DURATION_CAP_LOWERED)
    if old.get("workout") in HARD_WORKOUTS and new.get("workout") not in HARD_WORKOUTS:
        found.append(Cut.HARD_REPLACED)
    old_strength, new_strength = old.get("strength") or {}, new.get("strength") or {}
    if set(new_strength.get("drop") or []) - set(old_strength.get("drop") or []):
        found.append(Cut.STRENGTH_EXERCISE_DROPPED)
    if new_strength.get("half_dose") and not old_strength.get("half_dose"):
        found.append(Cut.STRENGTH_HALF_DOSE)
    return found


def _restriction_errors(session_id: str, entry: dict, cuts: list[Cut],
                        evidence: list[str]) -> list[str]:
    restriction = entry.get("restriction")
    if not restriction:
        return [
            f"changes.{session_id}.restriction: restriction ({', '.join(cuts)}) without a "
            "typed premise. Name the rulebook rule that imposes it (`rule`: "
            f"{', '.join(restriction_rules())}) and the fact that triggers it (`fact`: an "
            "exact entry of evidence). Without a premise, the session stays."]
    fact = restriction.get("fact") or ""
    if fact not in evidence:
        return [f"changes.{session_id}.restriction.fact must copy an entry of evidence "
                "exactly."]
    if restriction.get("rule") == REQUEST_RULE:
        if not _REQUEST_TRIGGER.match(fact):
            return [f"changes.{session_id}.restriction: rule=request requires a message from "
                    "the athlete (messenger:, request:, availability:)."]
    elif not _FACT_TRIGGER.match(fact):
        return [f"changes.{session_id}.restriction: rule={restriction.get('rule')} applies to "
                "an observed fact (observation:, strava:, medical:, gate:, exposure:, "
                "incident:, strength:), not to an intent."]
    return []


_AUTHORITATIVE_TRIGGER = re.compile(
    r"^(?:observation|exposure|messenger|medical|availability|gate|request|incident|strength|strava):"
)


def fuelling_errors(revision: dict, where: str = "revision") -> list[str]:
    """Rule f1 on write: a ceiling, and a named mix above the threshold.

    Judged on the new revision only, like the other write-time checks: an older
    revision above today's ceiling stays readable. A threshold the instance rulebook
    does not declare does not apply.
    """
    parameters = rulebook.current().parameters
    cap, mix_above = parameters.carbs_cap_g_h, parameters.carbs_mix_above_g_h
    problems = []
    for session in revision.get("sessions") or []:
        target = session.get("carbs_target_g_h")
        if target is None or session.get("status") == SessionStatus.CANCELLED:
            continue
        label = f"{where}.{session.get('id', '?')}"
        if cap is not None and target > cap:
            problems.append(f"{label}.carbs_target_g_h: {target} g/h is above the ceiling of "
                            f"{cap} g/h (rule f1)")
        if (mix_above is not None and target > mix_above
                and session.get("carbs_mix") != CarbMix.GLUCOSE_FRUCTOSE):
            problems.append(f"{label}.carbs_mix: {target} g/h is above {mix_above} g/h -- "
                            f"name the mix `{CarbMix.GLUCOSE_FRUCTOSE}` (rule f1)")
    return problems


@dataclass(frozen=True)
class QualityHold:
    """A window in which a rulebook rule removes every quality session.

    Computed by the engine from the ledger (`analysis.pain_rules`), never written by the
    model. `fact` is the evidence entry a revision cites to cancel a session under it.
    """

    rule: str
    start: dt.date
    end: dt.date
    fact: str


@dataclass(frozen=True)
class VolumeCeiling:
    """The most a week may target once a rule has cut it."""

    rule: str
    week: str
    ceiling_km: float
    reference_km: float
    fact: str


def is_quality(session: dict) -> bool:
    """Whether a session of a revision is quality: its workout, or the first time it
    carries when the rulebook counts that kind as quality."""
    return (session.get("workout") in session_kinds.QUALITY
            or session.get("transition") in rulebook.current().quality_kinds)


#: What a session may change while the week stays the same load: its day, and the note
#: that tells the athlete about the move.
RESCHEDULE_FIELDS = frozenset({"date", "note"})


def reschedules_only(previous: dict | None, current: dict, *, settled_before: str = "") -> bool:
    """Whether `current` only moves sessions of `previous` to other days.

    The same sessions, each identical outside `RESCHEDULE_FIELDS`, and a volume target
    no higher: the load of the week is unchanged, only its order. A session dated before
    `settled_before` in both revisions may change in any field: it is already behind the
    revision, part of the week's story, and declaring it differently adds no load.
    """
    if previous is None:
        return False
    before, after = previous.get("volume_target_km"), current.get("volume_target_km")
    if before is None or after is None or after > before:
        return False
    old = {session.get("id"): session for session in previous.get("sessions") or []}
    new = current.get("sessions") or []
    if sorted(old, key=str) != sorted((session.get("id") for session in new), key=str):
        return False

    def kept(session: dict) -> dict:
        found = {key: value for key, value in session.items()
                 if key not in RESCHEDULE_FIELDS and value is not None}
        # A loaded plan shows `done` from the session cycle where the revision stores
        # `planned`, which is what the next revision must write.
        if found.get("status") == SessionStatus.DONE:
            found["status"] = SessionStatus.PLANNED
        return found

    def settled(session: dict) -> bool:
        before = old[session.get("id")]
        return (session.get("date", "") < settled_before
                and before.get("date", "") < settled_before)

    return all(settled(session) or kept(session) == kept(old[session.get("id")])
               for session in new)


def pain_rule_errors(revision: dict, holds: list[QualityHold],
                     ceilings: list[VolumeCeiling], where: str = "revision",
                     previous: dict | None = None) -> list[str]:
    """Rules n3 and n4 on write: no quality inside a hold, no volume above a ceiling.

    Judged on the new revision only, from its own date on: a session already behind it
    belongs to the week's story, and an older revision stays readable. A revision that
    only reschedules `previous`, or changes only sessions already behind it
    (`reschedules_only`), adds no load, so the volume ceiling does not bind it; a quality
    session moved into a hold is still refused.
    """
    written_on = str(revision.get("computed_at") or now_stamp())[:10]
    problems = []
    for session in revision.get("sessions") or []:
        if (session.get("status") == SessionStatus.CANCELLED or not is_quality(session)
                or session.get("date", "") < written_on):
            continue
        for hold in holds:
            if hold.start.isoformat() <= session["date"] <= hold.end.isoformat():
                problems.append(
                    f"{where}.{session.get('id', '?')}: quality on {session['date']} inside "
                    f"the hold of rule {hold.rule} ({hold.start} to {hold.end}). Cancel or "
                    f"replace it with restriction rule={hold.rule} and, copied into evidence, "
                    f"fact={hold.fact!r}")
                break
    target = revision.get("volume_target_km")
    unchanged_load = reschedules_only(previous, revision, settled_before=written_on)
    for ceiling in [] if unchanged_load else ceilings:
        if target is not None and target > ceiling.ceiling_km:
            problems.append(
                f"{where}.volume_target_km: {target:g} km is above {ceiling.ceiling_km:g} km, "
                f"the cut of rule {ceiling.rule} on the {ceiling.reference_km:g} km planned "
                f"({ceiling.fact!r}). Only moving sessions (changing nothing but "
                f"{' and '.join(sorted(RESCHEDULE_FIELDS))}, volume target unchanged) "
                f"or changing only sessions already past keeps the volume")
    return problems


def decision_errors(revision: dict, where: str = "revision", *,
                    engine: bool = False) -> list[str]:
    """A new revision says what settled it and, for a judgment, what it set aside.

    Afterwards nobody can rebuild the options that were dropped, so the register is
    written at the moment of deciding or not at all. `engine`: the engine writes the
    week's draft; only it decides `by` engine.
    """
    decision = revision.get("decision")
    if not isinstance(decision, dict):
        return [f"{where}.decision: missing -- `by` (rule, judgment or request), `rule` "
                "when by is rule, and `alternatives`: the options set aside, each with "
                "`option` and `rejected_because`"]
    if (decision.get("by") == Decider.ENGINE) != engine:
        return [f"{where}.decision.by: engine is the engine's own revision, written when a "
                "week starts without one" if not engine else
                f"{where}.decision.by: the engine's revision is decided by engine"]
    rule = decision.get("rule")
    known = [entry for entry in restriction_rules() if entry != REQUEST_RULE]
    if decision.get("by") == Decider.RULE and rule and rule not in known:
        return [f"{where}.decision.rule: {rule!r} unknown (expected: {', '.join(known)})"]
    return []


def change_evidence_errors(previous: dict | None, current: dict) -> list[str]:
    """Each future change names its evidence and the rule that turns it into a decision;
    a restriction adds its typed `restriction`."""
    if previous is None:
        return []
    as_of = str(current.get("computed_at") or now_stamp())[:10]
    expected = changed_session_fields(previous, current, as_of)
    entries = current.get("changes")
    if not expected:
        return ["changes: no future prescription changes; remove these justifications."] \
            if entries else []
    if not isinstance(entries, list) or not entries:
        return [
            "changes required: every modified future session names the fields it touches, "
            "an exact entry of evidence (`trigger`) and the rule applied."]
    problems: list[str] = []
    before, after = _revision_index(previous), _revision_index(current)
    by_session: dict[str, dict] = {}
    for entry in entries:
        session_id = entry.get("session_id") if isinstance(entry, dict) else None
        if not session_id or session_id in by_session:
            problems.append(f"changes: session_id missing or duplicated ({session_id!r}).")
            continue
        by_session[session_id] = entry
    for session_id, fields in expected.items():
        entry = by_session.get(session_id)
        if entry is None:
            problems.append(f"changes: no justification for {session_id}.")
            continue
        declared = set(entry.get("fields") or [])
        if declared != fields:
            problems.append(
                f"changes.{session_id}.fields: expected {sorted(fields)}, got {sorted(declared)}.")
        trigger = entry.get("trigger") or ""
        if trigger not in (current.get("evidence") or []):
            problems.append(
                f"changes.{session_id}.trigger must copy an entry of evidence exactly.")
        elif not _AUTHORITATIVE_TRIGGER.match(trigger):
            problems.append(
                f"changes.{session_id}.trigger is not a typed authoritative piece of evidence.")
        if not str(entry.get("rule") or "").strip():
            problems.append(f"changes.{session_id}.rule is empty.")
        if not str(entry.get("context") or "").strip():
            problems.append(f"changes.{session_id}.context is empty.")
        cuts = restrictions(before[session_id], after.get(session_id)) \
            if session_id in before else []
        if cuts:
            problems += _restriction_errors(session_id, entry, cuts,
                                      current.get("evidence") or [])
    extras = sorted(set(by_session) - set(expected))
    if extras:
        problems.append("changes: no future change for " + ", ".join(extras) + ".")
    return problems


def draft_change_errors(draft: dict, current: dict, floor_km: float | None) -> list[str]:
    """The first revision of a week against the engine's draft: each session that
    differs names its evidence, as a change does; a cut while the week falls under its
    floor, or a key session removed or cancelled, adds its typed restriction."""
    as_of = str(current.get("computed_at") or now_stamp())[:10]
    expected = changed_session_fields(draft, current, as_of)
    entries: dict[str, dict] = {str(entry.get("session_id")): entry
                                for entry in current.get("changes") or []
                                if isinstance(entry, dict)}
    evidence = current.get("evidence") or []
    volume = current.get("volume_target_km")
    under = floor_km is not None and volume is not None and volume < floor_km - 0.05
    before, after = _revision_index(draft), _revision_index(current)
    problems: list[str] = []
    for session_id, fields in sorted(expected.items()):
        entry = entries.get(session_id)
        if entry is None:
            problems.append(f"changes: {session_id} differs from the draft "
                            f"({', '.join(sorted(fields))}); name its evidence, the rule and "
                            "the context (`redline week-plan draft`).")
            continue
        declared = set(entry.get("fields") or [])
        if declared != fields:
            problems.append(f"changes.{session_id}.fields: expected {sorted(fields)}, "
                            f"got {sorted(declared)}.")
        if (entry.get("trigger") or "") not in evidence:
            problems.append(f"changes.{session_id}.trigger must copy an entry of evidence "
                            "exactly.")
        if not str(entry.get("rule") or "").strip() or not str(entry.get("context") or "").strip():
            problems.append(f"changes.{session_id}: its rule and its context are required.")
        old = before.get(session_id)
        cuts = restrictions(old, after.get(session_id)) if old is not None else []
        keyed = (old is not None and old.get("key_position") is not None
                 and bool(set(cuts) & {Cut.REMOVED, Cut.CANCELLED}))
        if cuts and (under or keyed):
            problems += _restriction_errors(session_id, entry, cuts, evidence)
    extras = sorted(set(entries) - set(expected))
    if extras:
        problems.append("changes: no difference from the draft for " + ", ".join(extras) + ".")
    return problems


def revision_diff(previous: dict | None, current: dict) -> list[str]:
    """What moved between two revisions, one line per touched session."""
    before, after = _revision_index(previous), _revision_index(current)
    lines = []
    for session_id, session in after.items():
        old = before.get(session_id)
        values = {"session": session_id, "day": _day_label(session["date"]),
                  "title": session["title"]}
        if old is None:
            lines.append(text.DIFF["added"].format(**values))
        elif old["date"] != session["date"]:
            lines.append(text.DIFF["moved"].format(**values, old_day=_day_label(old["date"])))
        elif session["status"] == SessionStatus.CANCELLED and old["status"] != SessionStatus.CANCELLED:
            lines.append(text.DIFF["cancelled"].format(**values))
        elif _comparable(old) != _comparable(session):
            lines.append(text.DIFF["modified"].format(**values))
    for session_id, session in before.items():
        if session_id not in after:
            lines.append(text.DIFF["removed"].format(session=session_id,
                                                     day=_day_label(session["date"])))
    return lines


def revision_week_lines(week: str, revision: dict) -> list[str]:
    """The resulting week, one day per line, empty and cancelled days included."""
    monday = iso_week.monday(week)
    by_day: dict[str, list[dict]] = {}
    for session in revision.get("sessions", []):
        by_day.setdefault(session["date"], []).append(session)
    lines = []
    for offset in range(7):
        day = monday + dt.timedelta(days=offset)
        same = by_day.get(day.isoformat(), [])
        sessions = " + ".join(
            s["title"] + ("" if s["status"] == SessionStatus.PLANNED
                          else text.SESSION_STATUS.format(status=s["status"]))
            for s in same) or text.NO_SESSION
        lines.append(text.WEEK_DAY.format(day=_day_label(day.isoformat()), sessions=sessions))
    return lines


def revision_readback(week: str, previous: dict | None, current: dict) -> str:
    """What the CLI returns to the coach: the diff, then the week as it is."""
    since = f"r{previous['revision']}" if previous else text.FIRST_REVISION
    diff = revision_diff(previous, current) or [text.NOTHING_CHANGED]
    block = [
        text.READBACK_SAVED.format(week=week, revision=current["revision"]),
        "",
        text.READBACK_CHANGES.format(since=since),
        *(f"- {line}" for line in diff),
        "",
        text.READBACK_WEEK,
        *(f"- {line}" for line in revision_week_lines(week, current)),
    ]
    if current.get("volume_target_km") is not None:
        block.append(text.READBACK_VOLUME.format(km=f"{current['volume_target_km']:g}"))
    orphans = orphan_sessions(previous, current)
    if orphans:
        block += ["", text.READBACK_ATTENTION, *(f"- {line}" for line in orphans)]
    block += ["", text.READBACK_CHECK]
    return "\n".join(block)


def orphan_sessions(previous: dict | None, current: dict) -> list[str]:
    """The days THIS revision leaves with nothing to do.

    Not a fault: giving up a session is an ordinary coaching decision. But it is easy to
    miss in every rendering -- a cancelled session leaves `scheduled()`, hence the text
    message, the card and the hot-cache. The coach therefore receives it named, with the
    accompanying question.
    """
    before = _revision_index(previous)
    by_day: dict[str, list[dict]] = {}
    for session in current.get("sessions", []):
        by_day.setdefault(session["date"], []).append(session)
    orphans = []
    for stamp, same in sorted(by_day.items()):
        if any(s["status"] != SessionStatus.CANCELLED for s in same):
            continue
        fresh = [s for s in same
                  if before.get(s["id"], {}).get("status") != SessionStatus.CANCELLED]
        if fresh:
            orphans.append(text.ORPHAN_DAY.format(
                day=_day_label(stamp), titles=", ".join(s["title"] for s in fresh)))
    return orphans


#: The figures of a session whose rise is new load.
LOAD_FIELDS = ("distance_target_km", "distance_cap_km", "duration_cap_min", "carbs_target_g_h")


def _live(sessions: list[dict]) -> list[dict]:
    return [session for session in sessions
            if session.get("status") != SessionStatus.CANCELLED]


def session_rises(previous: Mapping[str, Mapping], proposed: list[dict]) -> list[str]:
    """What a revision raises against the previous revision of its week, session by
    session: a new demanding session, a session become demanding, a figure that rises. A
    session closed or cancelled is never new load."""
    rises = []
    for session in _live(proposed):
        old = previous.get(session["id"])
        if old is None:
            if session.get("demanding"):
                rises.append(f"{session['id']}: new demanding session")
            continue
        if session.get("demanding") and not old.get("demanding"):
            rises.append(f"{session['id']}: now demanding")
        for name in LOAD_FIELDS:
            new, before = session.get(name), old.get(name)
            if new is not None and (before is None or float(new) > float(before)):
                rises.append(f"{session['id']}.{name}: {before} -> {new}")
    return rises


def _longest_run(sessions: list[dict]) -> float:
    return max((float(session.get("distance_cap_km") or session.get("distance_target_km") or 0)
                for session in sessions if session.get("workout") == session_kinds.LONG),
               default=0.0)


def week_rises(previous_week: dict | None, revision: dict) -> list[str]:
    """What the first revision of a week raises against the last revision of the week
    before: its volume target, its longest run, its count of demanding sessions. The week
    before is read with its race, the load it carried (`expected_km`): its race counts in
    its volume and as its longest run. Without a week before, nothing is compared."""
    if previous_week is None:
        return []
    before, now = _live(previous_week.get("sessions") or []), _live(revision.get("sessions") or [])
    rises = []
    volume, held = revision.get("volume_target_km"), expected_km(previous_week)
    if volume is not None and held is not None and float(volume) > held:
        rises.append(f"volume_target_km: {held:g} -> {volume:g} km")
    raced = max((float(session.get("distance_target_km") or 0) for session in before
                 if session.get("workout") == session_kinds.RACE), default=0.0)
    longest, held_longest = _longest_run(now), max(_longest_run(before), raced)
    if longest > held_longest:
        rises.append(f"long run: {held_longest:g} -> {longest:g} km")
    demanding = sum(1 for session in now if session.get("demanding"))
    held_demanding = sum(1 for session in before if session.get("demanding"))
    if demanding > held_demanding:
        rises.append(f"demanding sessions: {held_demanding} -> {demanding}")
    return rises
