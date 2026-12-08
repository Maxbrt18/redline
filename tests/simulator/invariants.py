"""The simulator's invariants: each reads its threshold from the rulebook or the cycle
templates in force, never from a literal, and names its source in `CATALOGUE`.

`monday` runs after the planner's 00:10 pass, on the week that starts; `late` on a week
written after its Monday; `sunday` after the coach's review, on the week just written;
`final` once the weeks are lived.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import json
import logging
import traceback
from dataclasses import dataclass
from typing import TYPE_CHECKING

from redline.analysis import cycle_inputs, ledger, triggered_deload
from redline.model import cycle_templates, efforts, iso_week, rulebook, week_days
from redline.model.local_time import zone
from redline.model.vocabulary import CycleKind, Decider, PlanPhase, RacePriority
from redline.model.weekly_plan import active as active_revision
from redline.model.weekly_plan import validate
from redline.service import plan_revision

if TYPE_CHECKING:
    from .driver import Simulation


@dataclass(frozen=True)
class Invariant:
    statement: str
    source: str


CATALOGUE = {
    "I1": Invariant("A cycle is always in force",
                    "cycle_transitions (the planner keeps one cycle active)"),
    "I2": Invariant("Every week has a plan on Monday after the 00:10 pass",
                    "postgres_state._materialize_week"),
    "I3": Invariant("Every written week reads back and validates",
                    "weekly_plan.validate"),
    "I4": Invariant("The active revision passes its cycle's gate",
                    "plan_revision.cycle_errors"),
    "I5": Invariant("The volume target matches the sum of the runs, within tolerance",
                    "rulebook cycle_week_tolerance_pct"),
    "I6": Invariant("Quality sessions a week within n1 and the template's qualities_by_runs",
                    "rulebook quality_sessions_per_week; templates [week]"),
    "I7": Invariant("No more runs than declared or open, none on a day off",
                    "week_settings; habits (cycle_inputs.week_runs)"),
    "I8": Invariant("Never two demanding days in a row, across the week boundary too",
                    "rulebook n7"),
    "I9": Invariant("The long run within its phase's share and long_run_km_max; a recovery "
                    "week has neither long run nor quality",
                    "templates long_run_share_max, long_run_km_max, [[recovery]]"),
    "I10": Invariant("The trame's ramp between build weeks",
                     "trame hypotheses ramp_max_pct, long_step_max_pct"),
    "I11": Invariant("The written ramp, from one cycle version to the next",
                     "rulebook cycle_ramp_max_pct, against the last written week not low"),
    "I12": Invariant("No quality on the days of a triggered deload",
                     "rulebook n2 (triggered_deload)"),
    "I13": Invariant("The taper lasts taper_weeks, its cut within its band",
                     "templates taper_weeks, taper_cut_pct"),
    "I14": Invariant("After a race, a recovery as long as its template",
                     "templates [[recovery]] weeks by effort distance"),
    "I15": Invariant("No quality written during an n3 hold",
                     "rulebook n3, persistent_wake_mornings, pain_no_quality_days"),
    "I16": Invariant("The engine never writes a session already past",
                     "the engine's draft (revision 1)"),
    "I17": Invariant("A session run is never marked missed",
                     "postgres_state._materialize_cycles"),
    "I18": Invariant("No week without a run unless a break is declared",
                     "trames; training breaks"),
    "I19": Invariant("The same profile lived twice writes the same weeks and versions",
                     "plan_generator (pure functions)"),
    "I20": Invariant("An A race is run under its own preparation",
                     "cycle_transitions.review_week; plan review"),
    "I21": Invariant("The planner's pass logs no error",
                     "postgres_state.materialize_intelligence (_isolated)"),
    "I22": Invariant("A preparation starts from the weeks run",
                     "cycle_inputs; rulebook cycle_start_weeks, cycle_floor_pct"),
    "I23": Invariant("The plan's race session is dated on the race day",
                     "weekly_draft (the race at goal.on)"),
}

#: What a week's runs are: the runs and the calibration test, run on its own day.
RUNS = ("run", "test")
#: The logger the planner reports its swallowed failures on.
LOGGER = logging.getLogger("redline")
#: Slack for the rounding of the written distances, in km.
ROUNDING_KM = 0.15
#: Days of morning traces the n3 streak is read over.
TRACE_DAYS = 60
#: Weeks searched back for the last written week that was not low.
RAMP_LOOKBACK_WEEKS = 8


def described(error: BaseException) -> str:
    """The error and the frames it came from, innermost first."""
    frames = traceback.extract_tb(error.__traceback__)[-4:]
    where = " <- ".join(f"{frame.name}:{frame.lineno}" for frame in reversed(frames))
    return f"{type(error).__name__}: {error} @ {where}"


class Errors(logging.Handler):
    """The planner's logged errors, which it swallows by design."""

    def __init__(self, sim: Simulation) -> None:
        super().__init__(logging.ERROR)
        self.sim = sim

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if record.exc_info and record.exc_info[1] is not None:
            message += f" | {described(record.exc_info[1])}"
        self.sim.finding(self.sim.today, "I21", message)


# ------------------------------------------------------------------ helpers

def _params():
    return rulebook.current().parameters


def _templates(sim: Simulation):
    return cycle_templates.load(sim.vault)


def _revision(sim: Simulation, week: str) -> dict | None:
    plan = sim.store.load_plan(week)
    return active_revision(plan) if plan is not None else None


def _runs(revision: dict) -> list[dict]:
    return [session for session in revision.get("sessions") or []
            if session.get("kind") in RUNS and session.get("status") != "cancelled"]


def _km(session: dict) -> float:
    return float(session.get("distance_target_km") or 0)


def _quality(session: dict) -> bool:
    return bool(session.get("demanding")) and session.get("workout") not in ("long", "race")


def _phase_share(templates, cycle, week_rule) -> float | None:
    if cycle.kind == CycleKind.PREPARATION:
        template = templates.preparation_named(cycle.trame.template)
        phase = template.phase(week_rule.phase) if template else None
        return phase.long_run_share_max if phase else None
    if cycle.kind == CycleKind.GENERAL:
        general = templates.general_at(cycle.level) if cycle.level else None
        return general.long_run_share_max if general else None
    if cycle.kind == CycleKind.REBUILD:
        return templates.rebuild.long_run_share_max
    return None


def _low(week_rule) -> bool:
    return week_rule.deload or week_rule.phase in (PlanPhase.TAPER, PlanPhase.RECOVERY,
                                                   PlanPhase.REBUILD)


# ------------------------------------------------------------------ checks

def monday(sim: Simulation, day: dt.date) -> None:
    week = iso_week.of(day)
    cycle = sim.store.active_cycle()
    if cycle is None:
        sim.finding(day, "I1", "no cycle in force")
    try:
        plan = sim.store.load_plan(week)
        if plan is not None:
            validate(plan)
    except Exception as error:
        sim.finding(day, "I3", f"{week} unreadable: {described(error)}")
        return
    if plan is None:
        sim.finding(day, "I2", f"{week} has no plan on Monday")
        sim.pending.add(week)
    else:
        _week_checks(sim, day, week, active_revision(plan), cycle)
    _new_version(sim, day, cycle)


def late(sim: Simulation, day: dt.date) -> None:
    """A week left without a plan on Monday, checked the day the planner writes it."""
    week = iso_week.of(day)
    if week not in sim.pending:
        return
    plan = sim.store.load_plan(week)
    if plan is None:
        return
    sim.pending.discard(week)
    sim.note(f"  {week} written late, on {day}")
    _week_checks(sim, day, week, active_revision(plan), sim.store.active_cycle())


def sunday(sim: Simulation, day: dt.date) -> None:
    upcoming = iso_week.shift(iso_week.of(day), 1)
    try:
        plan = sim.store.load_plan(upcoming)
        if plan is not None:
            validate(plan)
    except Exception as error:
        sim.finding(day, "I3", f"{upcoming} unreadable: {described(error)}")


def _week_checks(sim: Simulation, day: dt.date, week: str, revision: dict, cycle) -> None:
    params, templates = _params(), _templates(sim)
    runs = _runs(revision)
    volume = sum(_km(session) for session in runs)
    target = revision.get("volume_target_km")
    rule = cycle.trame.week(week) if cycle is not None else None
    rows = [row for row in ledger.parse_ledger(sim.store) if row.date <= day]
    zones = [found.slug for found in ledger.pain_zones(sim.store)]
    deloads = triggered_deload.current(sim.store, rows, zones, iso_week.sunday(week))[0]
    first, last = iso_week.monday(week), iso_week.sunday(week)
    triggered = [deload for deload in deloads if deload.start <= last and deload.end >= first]
    qualities = [session for session in runs if _quality(session)]
    sim.weeks_seen[week] = {"volume": round(volume, 1),
                            "phase": str(rule.phase) if rule else None,
                            "deload": bool(rule and rule.deload), "triggered": bool(triggered)}
    # I4: the cycle's gate on the stored revision.
    for error in plan_revision.cycle_errors(sim.store, week, revision, None, lambda _: None):
        sim.finding(day, "I4", f"{week}: {error}")
    # I5: the target and the sum of the runs.
    tolerance = params.cycle_week_tolerance_pct
    if target and abs(volume - float(target)) > float(target) * tolerance / 100:
        sim.finding(day, "I5", f"{week}: target {target} km, runs {volume:.1f} km")
    # I6, I7: quality sessions, runs, days off.
    declared, opened = cycle_inputs.week_runs(sim.store, day)
    most = min(params.quality_sessions_per_week or len(runs),
               templates.week.qualities(declared))
    if len(qualities) > most:
        sim.finding(day, "I6", f"{week}: {len(qualities)} quality sessions for {most} at most")
    if len(runs) > min(declared, opened):
        sim.finding(day, "I7", f"{week}: {len(runs)} runs for {min(declared, opened)} "
                               "declared or open")
    habits = sim.store.habits(first, last)
    for session in runs:
        habit = week_days.habit_on(habits, dt.date.fromisoformat(session["date"]))
        if habit is not None and habit["kind"] == "off":
            sim.finding(day, "I7", f"{week}: {session['id']} on a day off")
    # I8: n7, across the week boundary.
    before = _revision(sim, iso_week.shift(week, -1)) or {}
    hard = sorted({dt.date.fromisoformat(session["date"])
                   for session in [*runs, *_runs(before)] if session.get("demanding")})
    for earlier, later in itertools.pairwise(hard):
        if (later - earlier).days == 1 and iso_week.of(later) == week:
            where = "across the week boundary" if iso_week.of(earlier) != week else "in the week"
            sim.finding(day, "I8", f"{week}: demanding days {earlier} and {later} ({where})")
    # I9: the long run's share and cap; a recovery week.
    if cycle is not None and rule is not None:
        longs = [session for session in runs if session.get("workout") == "long"]
        share = _phase_share(templates, cycle, rule)
        template = (templates.preparation_named(cycle.trame.template)
                    if cycle.kind == CycleKind.PREPARATION else None)
        for session in longs:
            if share and volume and _km(session) > share * volume + ROUNDING_KM:
                sim.finding(day, "I9", f"{week}: long run {_km(session)} km above "
                                       f"{share:.2f} of {volume:.1f} km")
            if template and _km(session) > template.long_run_km_max:
                sim.finding(day, "I9", f"{week}: long run {_km(session)} km above "
                                       f"{template.long_run_km_max} km")
        if cycle.kind == CycleKind.RECOVERY and (longs or qualities):
            sim.finding(day, "I9", f"{week}: recovery week with {len(longs)} long runs and "
                                   f"{len(qualities)} quality sessions")
    _written_ramp(sim, day, week, volume)
    # I12: triggered deloads.
    for deload in deloads:
        for session in qualities:
            if deload.start <= dt.date.fromisoformat(session["date"]) <= deload.end:
                sim.finding(day, "I12", f"{week}: quality {session['id']} during the deload "
                                        f"{deload.start}..{deload.end}")
    _pain_hold(sim, day, week, qualities, rows)
    # I16: nothing written in the past.
    stamp = revision.get("computed_at") or ""
    decided = (revision.get("decision") or {}).get("by")
    if stamp and decided == Decider.ENGINE and revision.get("revision") == 1:
        written = dt.datetime.fromisoformat(stamp).astimezone(zone()).date()
        for session in revision.get("sessions") or []:
            on = dt.date.fromisoformat(session["date"])
            if on < written:
                sim.finding(day, "I16", f"{week}: {session['id']} dated {on}, written {written}")
    # I18: no empty week.
    if not runs and not _on_break(sim, week):
        sim.finding(day, "I18", f"{week}: no run written, no break declared")


def _on_break(sim: Simulation, week: str) -> bool:
    first, last = iso_week.monday(week), iso_week.sunday(week)
    return any(pause.starts_on <= last and pause.ends_on >= first
               for pause in efforts.breaks(sim.store.break_rows()))


def _written_ramp(sim: Simulation, day: dt.date, week: str, volume: float) -> None:
    """I11: against the last written week that was not planned low (a deload, a taper, a
    recovery, a rebuild) nor under a triggered deload, the ramp compounded over the weeks
    between."""
    ramp = _params().cycle_ramp_max_pct
    for back in range(1, RAMP_LOOKBACK_WEEKS + 1):
        label = iso_week.shift(week, -back)
        seen = sim.weeks_seen.get(label)
        if seen is None:
            return
        low = seen["deload"] or seen["triggered"] or seen["phase"] in (
            PlanPhase.TAPER, PlanPhase.RECOVERY, PlanPhase.REBUILD)
        if low or not seen["volume"]:
            continue
        if volume > seen["volume"] * (1 + ramp / 100) ** back + ROUNDING_KM:
            sim.finding(day, "I11", f"{week}: {volume:.1f} km after {seen['volume']} km in "
                                    f"{label}, beyond {ramp:g} % a week")
        return


def _pain_hold(sim: Simulation, day: dt.date, week: str, qualities: list[dict],
               rows: list) -> None:
    """I15: the n3 hold read from the morning traces themselves, independently of the
    engine's own reading."""
    params = _params()
    scale = rulebook.current().scales.morning_trace
    base = next(level.value for level in scale.levels if level.role == "base")
    mornings = {row.date: max(row.pains.values(), default=None)
                for row in rows if row.type == "wake-trace"}
    streak, holds = 0, []
    for offset in range(TRACE_DAYS, -1, -1):
        on = day - dt.timedelta(days=offset)
        value = mornings.get(on)
        streak = streak + 1 if value is not None and value >= base else 0
        if streak == params.persistent_wake_mornings:
            holds.append((on, on + dt.timedelta(days=params.pain_no_quality_days)))
    for start, end in holds:
        for session in qualities:
            on = dt.date.fromisoformat(session["date"])
            if start <= on <= end:
                sim.finding(day, "I15", f"{week}: quality {session['id']} on {on} during the "
                                        f"n3 hold {start}..{end}")


def _new_version(sim: Simulation, day: dt.date, cycle) -> None:
    """A version checked once, the first Monday it is in force: its trame's ramp (I10),
    its taper (I13), its start (I22)."""
    if cycle is None or cycle.id in sim.versions_seen:
        return
    sim.versions_seen.add(cycle.id)
    trame, params = cycle.trame, _params()
    hypotheses = trame.hypotheses
    sim.note(f"  version {cycle.kind}/{cycle.level or trame.candidate} v{cycle.version} "
             f"{trame.weeks[0].label}..{trame.weeks[-1].label} start {hypotheses.start_km} "
             f"held {hypotheses.held_km} weeks "
             + " ".join(f"{week.volume_km:g}{'d' if week.deload else ''}"
                        for week in trame.weeks))
    previous = None
    for week in trame.weeks:
        if _low(week):
            continue
        if previous is not None and previous.volume_km:
            if week.volume_km > previous.volume_km * (1 + hypotheses.ramp_max_pct / 100) \
                    + ROUNDING_KM:
                sim.finding(day, "I10", f"trame {cycle.kind} {week.label}: {week.volume_km} km "
                                        f"after {previous.volume_km} km")
            if previous.long_run_km and week.long_run_km > previous.long_run_km * (
                    1 + hypotheses.long_step_max_pct / 100) + ROUNDING_KM:
                sim.finding(day, "I10", f"trame {cycle.kind} {week.label}: long run "
                                        f"{week.long_run_km} km after {previous.long_run_km} km")
        previous = week
    if cycle.kind != CycleKind.PREPARATION:
        return
    _taper(sim, day, cycle)
    before = [iso_week.shift(trame.weeks[0].label, -back)
              for back in range(1, params.cycle_start_weeks + 2)]
    lived = [sim.weeks_seen[label]["volume"] for label in before
             if label in sim.weeks_seen and not sim.weeks_seen[label]["deload"]
             and sim.weeks_seen[label]["phase"] not in (PlanPhase.TAPER, PlanPhase.RECOVERY,
                                                        PlanPhase.REBUILD)]
    first = trame.weeks[0].volume_km
    if lived and first < max(lived) * params.cycle_floor_pct / 100:
        sim.finding(day, "I22", f"preparation {trame.candidate} from {trame.weeks[0].label} "
                                f"at {first} km after weeks written at {lived} km")


def _taper(sim: Simulation, day: dt.date, cycle) -> None:
    template = _templates(sim).preparation_named(cycle.trame.template)
    if template is None:
        return
    weeks = cycle.trame.weeks
    taper = [week for week in weeks if week.phase == PlanPhase.TAPER]
    if len(taper) != template.taper_weeks:
        sim.finding(day, "I13", f"{len(taper)} taper weeks for the template's "
                                f"{template.taper_weeks}")
    builds = [week for week in weeks if week.phase != PlanPhase.TAPER and not week.deload]
    if not builds or not taper:
        return
    peak = max(week.volume_km for week in builds)
    for week in taper[:-1]:
        cut = (1 - week.volume_km / peak) * 100
        if cut > template.taper_cut_pct.high:
            sim.finding(day, "I13", f"taper {week.label}: cut {cut:.0f} % of the peak, beyond "
                                    f"{template.taper_cut_pct.high:g} %")


def final(sim: Simulation) -> None:
    """I14, I17 and I20, over the weeks lived."""
    templates = _templates(sim)
    missed = sim.query(
        "SELECT ps.scheduled_on, ps.workout FROM redline.session_cycles sc "
        "JOIN redline.planned_sessions ps ON ps.id = sc.source_session_id "
        "WHERE sc.state = 'missed' AND ps.kind IN ('run', 'test')")
    for row in missed:
        if row["scheduled_on"] in sim.ran_planned:
            sim.finding(row["scheduled_on"], "I17", f"{row['workout']} of {row['scheduled_on']} "
                                                    "run and marked missed")
    versions = sim.query(
        "SELECT v.kind, v.starts_on, v.ends_on, d.deadline_key AS race_key "
        "FROM redline.cycle_versions v LEFT JOIN redline.deadlines d ON d.id = v.race_id "
        "WHERE v.taken_at IS NOT NULL")
    for race in sim.races_run:
        if race.priority == RacePriority.A and not any(
                version["kind"] == CycleKind.PREPARATION and version["race_key"] == race.key
                and version["starts_on"] <= race.on <= version["ends_on"]
                for version in versions):
            sim.finding(race.on, "I20", f"{race.key} run outside its preparation")
        template = templates.recovery_after(race.distance_km, race.dplus_m or None)
        # A race of priority B run inside the preparation of an A has no recovery of its
        # own (`cycle_transitions`): only an A is held to its template.
        if template is None or race.priority != RacePriority.A:
            continue
        after = [version for version in versions
                 if version["kind"] == CycleKind.RECOVERY and version["race_key"] == race.key]
        if not after:
            if race.on + dt.timedelta(weeks=1) < sim.end:
                sim.finding(race.on, "I14", f"no recovery after {race.key}")
            continue
        weeks = ((max(version["ends_on"] for version in after) - race.on).days + 6) // 7
        if not template.weeks.low <= weeks <= template.weeks.high:
            sim.finding(race.on, "I14", f"recovery of {weeks} weeks after {race.key}")


def digest(sim: Simulation) -> str:
    """What two lives of the same profile must share (I19): every written week as the
    athlete reads it, every cycle version."""
    found = []
    for row in sim.query("SELECT DISTINCT iso_week FROM redline.weekly_plans ORDER BY 1"):
        revision = _revision(sim, row["iso_week"])
        if revision is not None:
            found.append((row["iso_week"], sorted(
                ({key: value for key, value in session.items() if key != "status"}
                 for session in revision.get("sessions") or []), key=lambda s: s["id"]),
                revision.get("volume_target_km")))
    versions = sim.query(
        "SELECT kind, level, candidate, version, starts_on, ends_on, state "
        "FROM redline.cycle_versions "
        "ORDER BY starts_on, version, kind, state, ends_on, candidate, level")
    blob = json.dumps([found, versions], default=str, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()
