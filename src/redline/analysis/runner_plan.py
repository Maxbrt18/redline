"""A plan written for a runner the instance does not follow: the coach's method, their
numbers.

Everything the instance reads from its ledger is declared once, in a TOML file
(`Runner`): the race, the volume run lately, the longest run, the easy pace, the days
open, and optionally the all-out efforts the critical speed is fitted on
(`critical_speed.fit`). From the week after `today` to the race: blocks of the general
preparation at the templates' default level until the preparation opens, then the
preparation, the engine's candidate `CANDIDATE` as the plan horizon holds it
(`plan_horizon`). Each week is drafted day by day by `weekly_draft.draft`, with the
instance's rulebook, templates and catalogue, as if the weeks before were run as written.

Without efforts the preparation opens on the calibration test, and every pace waits for
it: the plan is written again once its two times are declared. Nothing adapts the plan
afterwards; it is written again from new numbers. No strength session is written: the
strength program belongs to the instance.
"""

from __future__ import annotations

import datetime as dt
import secrets
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from redline.coach.fr import session_labels
from redline.model import (
    cycle_templates,
    cycles,
    iso_week,
    paths,
    rulebook,
    session_kinds,
    session_types,
)
from redline.model import plan_generator as generator
from redline.model.efforts import Effort
from redline.model.errors import ConfigError, InputError
from redline.model.intensity import References
from redline.model.pacing import Pacing
from redline.model.plan_generator import Trame, Week
from redline.model.schema import Schema, field
from redline.model.vocabulary import DayKind, EffortKind, EffortTerrain, RaceTerrain
from redline.model.week_days import Day, Request

from . import critical_speed, plan_horizon, reorganize, weekly_draft

#: The candidate of the race's preparation the plan holds, as the forecast does.
CANDIDATE = plan_horizon.CANDIDATE
#: The characters of a page's link: lowercase letters and digits, long enough that it
#: cannot be guessed.
LINK_PATTERN = r"[a-z0-9]{16,64}"
#: The ISO weekdays, Monday 1 to Sunday 7, as the rulebook writes them.
WEEKDAY = field("day", int, minimum=1, maximum=7)

RACE = Schema("race", [
    field("date", dt.date),
    field("distance_km", float, minimum=1, maximum=400),
    field("terrain", str, choices=tuple(RaceTerrain)),
    field("goal_time", str, required=False, pattern=r"\d{1,2}:\d{2}(:\d{2})?",
          note="H:MM:SS or MM:SS"),
    field("name", str, required=False, maximum=80),
])
RUNNING = Schema("running", [
    field("weekly_km", float, minimum=0, maximum=300,
          note="the mean weekly volume of the last four weeks"),
    field("longest_km", float, minimum=0, maximum=100,
          note="the longest run of the last four weeks"),
    field("held_km", float, required=False, minimum=0, maximum=300,
          note="the highest weekly volume held over a month; default: weekly_km"),
    field("easy_pace", str, pattern=r"\d{1,2}:\d{2}", note="M:SS per km"),
    field("runs_per_week", int, minimum=1, maximum=14),
    field("days", list, item=WEEKDAY, minimum=1, note="the ISO weekdays open to a run"),
    field("long_run_days", list, required=False, item=WEEKDAY, minimum=1,
          note="the ISO weekdays a long run may go; default: the rulebook's"),
])
EFFORT = Schema("effort", [
    field("date", dt.date),
    field("distance_m", int, minimum=100, maximum=50000),
    field("time", str, pattern=r"\d{1,2}:\d{2}(:\d{2})?", note="H:MM:SS or MM:SS"),
])
RUNNER = Schema("runner", [
    field("name", str, required=False, maximum=40, note="the first name the page greets"),
    field("link", str, required=False, pattern=LINK_PATTERN,
          note="the page's address under the plans directory"),
    field("race", dict, schema=RACE),
    field("running", dict, schema=RUNNING),
    field("efforts", list, required=False, item=field("effort", dict, schema=EFFORT),
          note="flat all-out efforts of 2 to 20 minutes, two at least"),
])


def _clock(text: str) -> float:
    """`H:MM:SS` or `M:SS`, already matched by its schema, in seconds."""
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


@dataclass(frozen=True)
class Runner:
    """What the plan is written from, as declared."""

    race_on: dt.date
    distance_km: float
    terrain: RaceTerrain
    weekly_km: float
    longest_km: float
    held_km: float
    easy_pace_s: float
    runs_per_week: int
    #: The ISO weekdays open to a run, sorted.
    days: tuple[int, ...]
    name: str | None = None
    link: str | None = None
    race_name: str | None = None
    goal_time_s: int | None = None
    #: None: the rulebook's.
    long_run_days: tuple[int, ...] | None = None
    efforts: tuple[Effort, ...] = ()


def parse(text: str, source: Path) -> Runner:
    """The runner a TOML file declares, or InputError naming every problem."""
    try:
        payload = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"{source}: {exc}") from None
    payload = RUNNER.validate(payload, str(source))
    race, running = payload["race"], payload["running"]
    days = tuple(sorted(set(running["days"])))
    efforts = tuple(
        Effort(f"effort-{index}", effort["date"], effort["distance_m"] / 1000,
               _clock(effort["time"]), EffortTerrain.FLAT, EffortKind.TEST)
        for index, effort in enumerate(payload.get("efforts") or [], start=1))
    long_days = running.get("long_run_days")
    return Runner(
        race["date"], race["distance_km"], RaceTerrain(race["terrain"]), running["weekly_km"],
        running["longest_km"], max(running.get("held_km") or 0.0, running["weekly_km"]),
        _clock(running["easy_pace"]), running["runs_per_week"], days,
        payload.get("name"), payload.get("link"), race.get("name"),
        round(_clock(race["goal_time"])) if race.get("goal_time") else None,
        tuple(sorted(set(long_days))) if long_days else None, efforts)


def read(path: Path) -> Runner:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError(f"{path}: {exc.strerror}") from None
    return parse(text, path)


def new_link() -> str:
    """A link nobody can guess."""
    return secrets.token_hex(12)


@dataclass(frozen=True)
class PlanWeek:
    """A week of the plan: its bound in the trame that holds it, and its sessions drafted."""

    week: Week
    trame: Trame
    sessions: tuple[dict, ...]


@dataclass(frozen=True)
class Plan:
    runner: Runner
    written_on: dt.date
    weeks: tuple[PlanWeek, ...]
    pacing: Pacing
    #: The critical speed fitted on the efforts, in m/s; None without them.
    critical_speed_mps: float | None


def _references(runner: Runner, today: dt.date) -> References:
    """The paces the efforts render: the critical speed and the first threshold at the
    rulebook's share of it, the goal's speed from its time."""
    goal = (runner.distance_km * 1000 / runner.goal_time_s
            if runner.goal_time_s else None)
    if not runner.efforts:
        return References(goal_speed_mps=goal)
    settings = critical_speed.settings()
    if settings is None:
        raise ConfigError("the rulebook declares no critical speed: the efforts render "
                          "no pace")
    found = critical_speed.fit(runner.efforts, today, settings)
    if found is None:
        raise InputError(
            f"the efforts fit no critical speed: two flat all-out efforts of "
            f"{critical_speed.FIT_MIN_MINUTES:g} to {critical_speed.FIT_MAX_MINUTES:g} "
            f"minutes, {critical_speed.FIT_MIN_SPREAD_MINUTES:g} minutes apart at least, "
            f"run in the last {settings.weeks} weeks")
    return References(found.speed_mps, found.speed_mps * settings.first_threshold_pct / 100,
                      goal)


def _inputs(runner: Runner, origin: str, start_km: float, longest_km: float, held_km: float,
            calibrated: bool, today: dt.date) -> generator.Inputs:
    parameters = rulebook.current().parameters
    return generator.Inputs(
        origin, round(start_km, 1), round(longest_km, 1), round(held_km, 1),
        parameters.cycle_ramp_max_pct, parameters.cycle_long_step_max_pct,
        easy_pace_s=runner.easy_pace_s, calibrated=calibrated,
        calibration_on=today if calibrated else None,
        qualities_max=parameters.quality_sessions_per_week,
        transitions_max=parameters.transitions_per_week,
        runs_per_week=runner.runs_per_week, days_open=len(runner.days))


def _until(trame: Trame, last: str) -> Trame:
    return replace(trame, weeks=tuple(week for week in trame.weeks if week.label <= last),
                   keys=tuple(key for key in trame.keys if key.week <= last))


def trames(runner: Runner, today: dt.date, templates: cycle_templates.CycleTemplates,
           catalogue: session_types.SessionTypes, calibrated: bool) -> list[Trame]:
    """The cycles from the week after `today` to the race, in their order: general blocks
    at the default level until the preparation opens, then the preparation. Each opens
    from the weeks before it as written: the volume of the last week that was not a
    deload, its long run, the highest volume held so far."""
    template = templates.preparation_for(runner.distance_km, runner.terrain)
    if template is None:
        raise ConfigError(f"no preparation template for {runner.distance_km:g} km "
                          f"({runner.terrain})")
    origin = iso_week.shift(iso_week.of(today), 1)
    race_week = iso_week.of(runner.race_on)
    if race_week < origin:
        raise InputError(f"the race of {runner.race_on} falls before the plan's first week, "
                         f"{origin}")
    starts = generator.candidate_starts(template, runner.race_on)
    opens = max(starts.get(CANDIDATE, min(starts.values())), origin)
    general = templates.general_at(templates.default_level)
    if general is None:
        raise ConfigError(f"no general template at the level {templates.default_level}")
    start, longest, held = runner.weekly_km, runner.longest_km, runner.held_km
    found: list[Trame] = []
    while True:
        inputs = _inputs(runner, origin, start, longest, held, calibrated, today)
        if origin >= opens:
            levers = generator.candidate_levers(template)
            slug = CANDIDATE if CANDIDATE in levers else next(iter(levers))
            goal = generator.Goal(runner.race_on, runner.distance_km, runner.terrain,
                                  runner.goal_time_s)
            found.append(generator.preparation(template, goal, levers[slug], inputs,
                                               catalogue, candidate=slug))
            return found
        trame = _until(generator.general(general, inputs, catalogue),
                       iso_week.shift(opens, -1))
        found.append(trame)
        built = [week for week in trame.weeks if not week.deload] or list(trame.weeks)
        start, longest = built[-1].volume_km, built[-1].long_run_km
        held = max(held, *(week.volume_km for week in trame.weeks))
        origin = iso_week.shift(trame.weeks[-1].label, 1)


def _request(runner: Runner, week: str) -> Request:
    return Request({date: Day(date, DayKind.OFF) for date in iso_week.dates(week)
                    if date.isoweekday() not in runner.days}, {})


def _frame(runner: Runner, trame: Trame, week: Week, pacing: Pacing, before: list[dict],
           templates: cycle_templates.CycleTemplates) -> weekly_draft.Frame:
    """The frame of `week`'s draft, every value the instance reads from its ledger taken
    from the runner's declaration or the week before as drafted."""
    parameters = rulebook.current().parameters
    rule = templates.week
    runs = trame.hypotheses.runs()
    keys = tuple(key for key in trame.keys if key.week == week.label)
    race = None
    if iso_week.of(runner.race_on) == week.label:
        race = (runner.race_on, runner.distance_km,
                runner.race_name or session_labels.name(session_kinds.RACE))
    return weekly_draft.Frame(
        week.label, week, keys, {}, pacing.catalogue, runner.easy_pace_s,
        weekly_draft.EASY_RUNS, (), _request(runner, week.label),
        reorganize.Rules(runs_per_day=parameters.runs_per_day,
                         sessions_per_day=parameters.sessions_per_day,
                         load_margin_pct=parameters.reorganize_load_margin_pct,
                         long_run_weekdays=runner.long_run_days or parameters.long_run_weekdays,
                         rest_before_long=runs is not None and rule.qualities(runs) <= 1,
                         hard_before_long=runs is None or runs >= rule.hard_apart_from_runs),
        None, race, cycles.firsts_due(trame, week.label, frozenset()), runs,
        rule.short_jog_km(runs, runner.easy_pace_s),
        weekly_draft.work_paces(list(keys), trame, pacing),
        weekly_draft.segment_pace(pacing, trame, week.label),
        easy_min_km=parameters.easy_min_minutes * 60 / runner.easy_pace_s,
        beside=reorganize.neighbours(week.label, before, []), rule=rule,
        race_on=runner.race_on if trame.goal is not None else None)


def plan(runner: Runner, today: dt.date) -> Plan:
    """The runner's plan, written `today`."""
    vault = paths.vault_root()
    templates = cycle_templates.load(vault)
    catalogue = session_types.load(vault)
    references = _references(runner, today)
    pacing = Pacing(references, templates, catalogue)
    stamp = dt.datetime.combine(today, dt.time()).astimezone().isoformat(timespec="seconds")
    weeks: list[PlanWeek] = []
    before: list[dict] = []
    for trame in trames(runner, today, templates, catalogue,
                        references.critical_speed_mps is not None):
        for week in trame.weeks:
            drafted = weekly_draft.draft(_frame(runner, trame, week, pacing, before,
                                                templates), stamp)
            before = drafted["sessions"]
            weeks.append(PlanWeek(week, trame, tuple(drafted["sessions"])))
    return Plan(runner, today, tuple(weeks), pacing, references.critical_speed_mps)
