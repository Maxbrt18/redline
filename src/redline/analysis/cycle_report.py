"""What the coach reads of the cycles: the candidates the engine generates, the version in
force, and the week of it the Sunday review prepares.

The candidates are generated from the athlete's real state, the store read once
(`redline.analysis.cycle_inputs`): for the active goal, the preparation's candidates;
without one, a block of the general preparation at the default level, or another kind or
level when asked. Each week shows its phase, deload, volume, long run and key sessions,
with today's paces rendered from the calibration in force (`redline.model.pacing`); the
fitness lines follow the header (`redline.analysis.fitness_report`).

The review reads the active version's next week, and is told when the goal's preparation
window is open while another cycle is in force: entering a preparation is the athlete's.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from redline.coach.fr import cycle as text
from redline.coach.fr import fitness as fitness_words
from redline.coach.fr import session_types as type_words
from redline.model import calibration as calibration_model
from redline.model import (
    cycle_templates,
    instance,
    intensity,
    iso_week,
    paths,
    prescription,
    session_types,
    transitions,
)
from redline.model import plan_generator as generator
from redline.model import race as race_model
from redline.model.calibration import Calibration
from redline.model.cycle_templates import CycleTemplates
from redline.model.cycles import CycleVersion
from redline.model.errors import ConfigError, InputError
from redline.model.intensity import Rendered
from redline.model.pacing import Pacing
from redline.model.plan_generator import Key, Trame, Week
from redline.model.progression import Dose
from redline.model.vocabulary import CycleKind, GeneralLevel, KeyRole, PaceDomain, PlanPhase

from . import calibration, critical_speed, cycle_inputs, fitness_report, race_estimate


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}:{rest:02d}"


def _dose(dose: Dose | None) -> str:
    if dose is None:
        return ""
    seconds = dose.get("rep_seconds")
    return text.DOSE.format(reps=f"{dose.get('reps') or 1:g}",
                            duration=_clock(seconds) if seconds else text.NO_DURATION,
                            recovery=_clock(dose.get("recovery_seconds") or 0))


def intensity_words(rendered: Rendered | None) -> str:
    """An intensity in words: its pace and RPE, else its RPE, else its heart rates;
    empty without one."""
    if rendered is None:
        return ""
    rpe = None
    if rendered.rpe is not None:
        low, high = text.number(rendered.rpe.low), text.number(rendered.rpe.high)
        rpe = text.RPE_ONE.format(value=low) if low == high else text.RPE.format(low=low,
                                                                              high=high)
    if rendered.pace_s is not None:
        pace = text.PACE.format(fast=_clock(rendered.pace_s.high),
                                slow=_clock(rendered.pace_s.low))
        return text.PACE_AND_RPE.format(pace=pace, rpe=rpe) if rpe else pace
    if rpe is not None:
        return rpe
    if rendered.hr_bpm is not None:
        return text.HEART_RATE.format(low=f"{rendered.hr_bpm.low:.0f}",
                                      high=f"{rendered.hr_bpm.high:.0f}")
    return text.UNCALIBRATED


def _key(key: Key, trame: Trame, pacing: Pacing) -> str:
    if key.role == KeyRole.TEST:
        return text.TEST.format(protocol=fitness_words.test_protocol())
    if key.role == KeyRole.FIRST:
        return text.FIRST.format(position=key.position,
                                 label=transitions.label(key.transition or ""))
    rendered = pacing.key(key, trame)
    if key.blocks is None:
        dose, intensity = _dose(key.dose), intensity_words(rendered)
    elif rendered is not None and rendered.pace_s is not None:
        # Each block carries its own pace: the session's is not said twice.
        dose, intensity = _blocks(key, trame, pacing), ""
    else:
        dose, intensity = (text.BLOCKS.format(blocks=_blocks(key, trame, pacing)),
                           intensity_words(rendered))
    return text.KEY.format(position=key.position,
                           role=text.FLAGSHIP if key.role == KeyRole.FLAGSHIP else "",
                           workout=key.workout if key.session_type is None else
                           text.TYPED.format(workout=key.workout, type=key.session_type,
                                             level=key.level,
                                             slot=text.SLOT_ROLES.get(str(key.slot_role), "")),
                           dose=dose, intensity=intensity).strip()


def _blocks(key: Key, trame: Trame, pacing: Pacing) -> str:
    """A key session's blocks, each segment at its pace rendered in its week, at its
    effort in words while no calibration renders one."""
    assert key.blocks is not None
    return text.BLOCKS_JOINED.join(prescription.blocks_of(
        {"blocks": session_types.payload(key.blocks)}, effort_of(trame, key.week, pacing)))


def effort_of(trame: Trame, week: str, pacing: Pacing) -> prescription.Effort:
    """What renders a segment of `week` at its pace, None while no calibration renders
    one: the effort is then said in words."""

    def paced(domain: PaceDomain, seconds: int | None) -> str | None:
        rendered = pacing.segment(domain, trame, week, seconds)
        return None if rendered is None or rendered.pace_s is None else intensity_words(rendered)

    return paced


def keys_line(week: str, trame: Trame, pacing: Pacing) -> str:
    """A week's key sessions in words, each dose and block at its pace, as the Plan screen
    renders them."""
    return "; ".join(_key(key, trame, pacing) for key in trame.keys if key.week == week)


def week_line(week: Week, trame: Trame, pacing: Pacing) -> str:
    segment = (text.SEGMENT.format(km=week.segment.km, intensity=intensity_words(
        pacing.render(week.segment.intensity, trame, week.label)))
               if week.segment else "")
    listed = keys_line(week.label, trame, pacing)
    return text.WEEK.format(
        week=week.label, phase=text.PHASES[week.phase], deload=text.DELOAD if week.deload else "",
        volume=week.volume_km,
        runs=text.week_runs(week.long_run_km, week.run_km_max, week.phase == PlanPhase.RECOVERY),
        segment=segment, keys=text.KEYS.format(keys=listed) if listed else "")


def _risks(trame: Trame) -> str:
    if not trame.risks:
        return text.NO_RISK
    return text.RISKS.format(risks="; ".join(
        text.RISK_TEXT[risk.kind].format(value=risk.value, reference=risk.reference,
                                         workout=risk.workout,
                                         phase=text.PHASES.get(risk.phase or "", ""),
                                         intent=type_words.INTENTS.get(risk.intent,
                                                                       risk.intent))
        for risk in trame.risks))


def _weeks(trame: Trame, pacing: Pacing) -> list[str]:
    return [week_line(week, trame, pacing) for week in trame.weeks]


def header(trame: Trame) -> list[str]:
    inputs = trame.hypotheses
    template = text.LEVELS.get(trame.template, trame.template)
    lines = [text.HEADER.format(kind=text.KINDS[trame.kind], template=template,
                                origin=trame.weeks[0].label if trame.weeks else inputs.origin,
                                start=text.number(inputs.start_km),
                                held=text.number(inputs.held_km))]
    if inputs.return_km is not None and trame.kind == CycleKind.PREPARATION:
        lines.append(text.HEADER_RETURN.format(level=text.number(inputs.return_km)))
    if trame.goal is not None:
        lines.append(text.HEADER_GOAL.format(on=trame.goal.on,
                                             distance=text.number(trame.goal.distance_km)))
    lines.append(text.HEADER_CALIBRATION.format(on=inputs.calibration_on)
                 if inputs.calibration_on is not None else text.NO_CALIBRATION)
    if trame.goal is not None and not trame.goal.goal_time_s and inputs.calibration_on:
        lines.append(text.HEADER_GOAL_ESTIMATED.format(
            distance=text.number(trame.goal.distance_km)))
    if inputs.minutes_per_week is not None and inputs.easy_pace_s:
        lines.append(text.HEADER_TIME.format(minutes=inputs.minutes_per_week,
                                             pace=_clock(inputs.easy_pace_s)))
    return lines


def render(trames: list[Trame], pacing: Pacing,
           fitness: list[str] | None = None) -> list[str]:
    """The trames as the coach reads them, candidate by candidate."""
    lines = [*header(trames[0]), *(fitness or [])]
    for trame in trames:
        lines.append("")
        if trame.levers is not None:
            lines.append(text.CANDIDATE.format(candidate=trame.candidate,
                                               specific=trame.levers.specific_weeks,
                                               every=trame.levers.deload_every,
                                               second=text.SECOND[trame.levers.second_quality]))
        lines.append(_risks(trame))
        lines += _weeks(trame, pacing)
    return lines


def goal_speed(goal: race_model.Goal | None, found: Calibration | None) -> float | None:
    """The goal's speed: its declared time, else the time the calibration in force
    estimates over its distance (its VDOT), else None."""
    if goal is None:
        return None
    if goal.goal_time_s:
        return goal.distance_km * 1000 / goal.goal_time_s
    if found is not None and found.vdot is not None:
        return goal.distance_km * 1000 / race_estimate.time_for(found.vdot, goal.distance_km)
    return None


def references(store: Any, goal: race_model.Goal | None) -> intensity.References:
    """What a trame's intensities are rendered against today."""
    athlete = instance.load(paths.vault_root())
    found = calibration_model.in_force(store.calibration_rows())
    return calibration.references(found, critical_speed.settings(), goal_speed(goal, found),
                                  athlete.hr_rest, athlete.hr_max)


def pacing(store: Any, goal: race_model.Goal | None) -> Pacing:
    """What a trame's intensities are rendered through today: the references, the
    instance's templates and catalogue."""
    vault = paths.vault_root()
    return Pacing(references(store, goal), cycle_templates.load(vault),
                  session_types.load(vault))


def _goal_ahead(store: Any, today: dt.date) -> race_model.Race | None:
    goal = race_model.active_goal(store)
    return goal if goal is not None and goal.goal is not None and goal.on >= today else None


def _last_race(store: Any) -> race_model.Race:
    ran = [race for race in race_model.typed(store)
           if race.state in race_model.RECOVERED_FROM and race.distance_km is not None]
    if not ran:
        raise InputError(text.UNKNOWN_DISTANCE)
    return ran[-1]


def candidates(store: Any, today: dt.date, kind: CycleKind | None,
               level: GeneralLevel | None) -> list[str]:
    """The trames asked for, rendered: nothing is written."""
    templates = cycle_templates.load(paths.vault_root())
    inputs = cycle_inputs.inputs(store, templates, today)
    race = _goal_ahead(store, today)
    goal = race.goal if race is not None else None
    kind = kind or (CycleKind.PREPARATION if goal is not None else CycleKind.GENERAL)
    if kind == CycleKind.PREPARATION:
        if race is None or goal is None:
            raise InputError("no active goal ahead: `redline fact-write deadline --kind race "
                             "--priority a`")
        template = templates.preparation_for(goal.distance_km, goal.terrain)
        if template is None:
            raise ConfigError(f"no cycle template serves {goal.distance_km:g} km on "
                              f"{goal.terrain}")
        trames = generator.candidates(template, cycle_inputs.goal(race), inputs,
                                      session_types.load(paths.vault_root()))
    elif kind == CycleKind.GENERAL:
        general = templates.general_at(level or templates.default_level)
        if general is None:
            raise ConfigError(f"no general template at the level {level}")
        trames = [generator.general(general, inputs, session_types.load(paths.vault_root()))]
    elif kind == CycleKind.RECOVERY:
        race = _last_race(store)
        assert race.distance_km is not None
        recovery = templates.recovery_after(race.distance_km, race.climb_m)
        if recovery is None:
            raise ConfigError("no recovery template serves the last race's distance")
        trames = [generator.recovery(recovery, inputs)]
    else:
        trames = [generator.rebuild(templates.rebuild, inputs)]
    return render(trames, pacing(store, goal), fitness_report.lines(store, today, goal))


def version_line(version: CycleVersion) -> str:
    level = text.LEVELS.get(str(version.level or ""), "")
    return text.VERSION.format(kind=text.KINDS[version.kind],
                               level=text.VERSION_LEVEL.format(level=level) if level else "",
                               version=version.version, cause=text.CAUSES[version.cause],
                               start=version.trame.weeks[0].label, end=version.last_week)


def shown(store: Any, version: CycleVersion, today: dt.date) -> list[str]:
    """The version in force, whole, as the coach reads it."""
    race = _goal_ahead(store, today)
    goal = race.goal if race is not None else None
    trame = version.trame
    return [version_line(version), *header(trame), *fitness_report.lines(store, today, goal),
            _risks(trame), *_weeks(trame, pacing(store, goal))]


def window_line(store: Any, templates: CycleTemplates, version: CycleVersion | None,
                today: dt.date) -> str | None:
    """The goal's preparation window, open while another cycle is in force, or the
    proposal that waits for the athlete."""
    proposal = store.open_cycle_proposal(dt.datetime.now(dt.UTC))
    if proposal is not None:
        return text.PROPOSAL_OPEN.format(candidate=proposal.trame.candidate,
                                         until=proposal.expires_on)
    race = _goal_ahead(store, today)
    if race is None or race.goal is None or (
            version is not None and version.kind == CycleKind.PREPARATION):
        return None
    template = templates.preparation_for(race.goal.distance_km, race.goal.terrain)
    if template is None:
        return None
    opens = generator.window_start(template, race.on)
    if iso_week.of(today) < iso_week.shift(opens, -1):
        return None
    when = (text.WINDOW_OPENED if iso_week.of(today) >= opens else text.WINDOW_OPENS)
    return text.WINDOW_OPEN.format(race=race.name or text.UNNAMED_RACE, on=race.on,
                                   opens=when.format(week=opens))


def review_bound(store: Any, week: str) -> tuple[CycleVersion, Week] | None:
    """The version in force and its week after `week`, the one the review of `week`
    prepares; None without a version or that week."""
    version = store.active_cycle()
    upcoming = iso_week.shift(week, 1)
    found = version.week(upcoming) if version is not None else None
    return None if version is None or found is None else (version, found)


def review_lines(store: Any, week: str, today: dt.date) -> list[str]:
    """What the Sunday review of `week` reads of the cycles: the version in force and the
    week it prepares within, or the open window of the goal's preparation."""
    version = store.active_cycle()
    lines = []
    if version is not None:
        lines.append(version_line(version))
        found = review_bound(store, week)
        if found is not None:
            _, bound = found
            race = _goal_ahead(store, today)
            lines.append(week_line(bound, version.trame,
                                   pacing(store, race.goal if race else None)))
        else:
            lines.append(text.NO_WEEK.format(week=iso_week.shift(week, 1)))
    templates = cycle_templates.load(paths.vault_root())
    if version is None:
        lines.append(text.NO_START if cycle_inputs.start_missing(store, templates, today)
                     else text.NO_CYCLE)
    opened = window_line(store, templates, version, today)
    return [*lines, *([opened] if opened else [])]
