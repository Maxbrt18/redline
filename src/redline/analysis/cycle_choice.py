"""The trames the coach writes: a preparation proposed to the athlete, and a new level of
the general preparation; and the trame the planner writes anew for a version older than
the engine holds (`regenerated`, when `stale` says so), or the end of a recovery the
running engine would already have closed (`ended`).

A proposal is a candidate of the active goal's preparation, generated from the real state
(`redline.analysis.cycle_inputs`), and starts the week after today: before its window
opens there is nothing to propose, and the weeks between are the general preparation's. A
lower peak may be chosen, never a higher one. Proposed while the goal's preparation is in
force, it replans it, for the hypotheses that fell (`fallen`). A new level writes the next
weeks of the general preparation in force at that level.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from typing import Any

from redline.model import cycle_templates, cycle_transitions, iso_week, paths, session_types
from redline.model import plan_generator as generator
from redline.model import race as race_model
from redline.model.cycles import CycleVersion
from redline.model.errors import ConfigError, InputError
from redline.model.plan_generator import Trame
from redline.model.vocabulary import CycleCause, CycleKind, GeneralLevel, HypothesisKind

from . import cycle_inputs, cycle_review


def proposal(store: Any, today: dt.date, candidate: str,
             peak_km: float | None = None) -> tuple[Trame, race_model.Race]:
    """The candidate's trame for the active goal, and the goal."""
    race = race_model.active_goal(store)
    if race is None or race.goal is None or race.on < today:
        raise InputError("no active goal ahead with its distance and terrain: "
                         "`redline fact-write deadline --kind race --priority a`")
    templates = cycle_templates.load(paths.vault_root())
    template = templates.preparation_for(race.goal.distance_km, race.goal.terrain)
    if template is None:
        raise ConfigError(f"no cycle template serves {race.goal.distance_km:g} km on "
                          f"{race.goal.terrain}")
    options = generator.candidate_levers(template)
    if candidate not in options:
        raise InputError(f"no candidate {candidate} (candidates: {', '.join(options)})")
    inputs = cycle_inputs.inputs(store, templates, today)
    goal = cycle_inputs.goal(race)
    catalogue = session_types.load(paths.vault_root())
    trame = generator.preparation(template, goal, options[candidate], inputs, catalogue,
                                  candidate=candidate)
    starts = trame.weeks[0].label
    if starts != inputs.origin:
        raise InputError(f"the candidate {candidate} starts in {starts}: propose it then, "
                         f"or a candidate that starts in {inputs.origin}")
    if peak_km is not None:
        proposed = max(week.volume_km for week in trame.weeks)
        if peak_km > proposed:
            raise InputError(f"--peak-km {peak_km:g}: above the {proposed:g} km proposed; a "
                             "lower peak may be chosen, never a higher one")
        trame = generator.preparation(template, goal,
                                      replace(options[candidate], peak_km=peak_km), inputs,
                                      catalogue, candidate=candidate)
    return trame, race


def check_start(store: Any, today: dt.date, km: float, long_km: float) -> None:
    """A start the coach may declare: positive, its longest run within its volume, and only
    for an athlete whose cycle has no volume run to start from."""
    if km <= 0 or long_km <= 0 or long_km > km:
        raise InputError(f"--km {km:g}, --long-km {long_km:g}: both positive, the longest "
                         "run within the weekly volume")
    templates = cycle_templates.load(paths.vault_root())
    if not cycle_inputs.start_missing(store, templates, today):
        raise InputError("the athlete has run a volume a cycle starts from: the engine reads "
                         "it, and a declared start would not be read")


def deferral(store: Any, today: dt.date, candidate: str) -> tuple[str, race_model.Race]:
    """The first week of a goal's candidate the coach waits for, and the goal: a candidate
    that starts after next week, proposed on its week."""
    race = race_model.active_goal(store)
    if race is None or race.goal is None or race.on < today:
        raise InputError("no active goal ahead with its distance and terrain: "
                         "`redline fact-write deadline --kind race --priority a`")
    templates = cycle_templates.load(paths.vault_root())
    template = templates.preparation_for(race.goal.distance_km, race.goal.terrain)
    if template is None:
        raise ConfigError(f"no cycle template serves {race.goal.distance_km:g} km on "
                          f"{race.goal.terrain}")
    starts = generator.candidate_starts(template, race.on)
    if candidate not in starts:
        raise InputError(f"no candidate {candidate} (candidates: {', '.join(starts)})")
    upcoming = iso_week.shift(iso_week.of(today), 1)
    if starts[candidate] <= upcoming:
        raise InputError(f"the candidate {candidate} can start in {upcoming}: "
                         "`redline cycle propose` it now")
    return starts[candidate], race


def fallen(store: Any, today: dt.date, race: race_model.Race) -> tuple[HypothesisKind, ...]:
    """The hypotheses of the race's preparation in force that call for its replanning;
    none without one."""
    active = store.active_cycle()
    if active is None or active.kind != CycleKind.PREPARATION or active.race_key != race.key:
        return ()
    return cycle_review.review(store, active, today, store.planned_low_weeks()).replanning


def level(store: Any, today: dt.date, wanted: GeneralLevel) -> Trame:
    """The general preparation at `wanted`, from the week after today."""
    active = store.active_cycle()
    if active is None or active.kind != CycleKind.GENERAL:
        raise InputError("no general preparation in force: a level is the general "
                         "preparation's")
    if active.level == wanted:
        raise InputError(f"the general preparation is already at {wanted}")
    templates = cycle_templates.load(paths.vault_root())
    general = templates.general_at(wanted)
    if general is None:
        raise ConfigError(f"no general template at the level {wanted}")
    trame = generator.general(general, cycle_inputs.inputs(store, templates, today),
                              session_types.load(paths.vault_root()))
    assert trame.weeks[0].label == iso_week.shift(iso_week.of(today), 1)
    return trame


#: The kinds the transitions write without the athlete's consent, generated from the inputs
#: frozen with them alone: the running engine writes them anew whatever changed.
RESUMED = (CycleKind.RECOVERY, CycleKind.REBUILD)


def stale(active: CycleVersion) -> bool:
    """Whether the planner writes the active version anew at its next pass: older than the
    engine holds, or a recovery or a rebuild an older engine wrote."""
    generation = active.trame.generation
    return (generation < generator.OLDEST_GENERATION
            or (active.kind in RESUMED and generation < generator.PLAN_GENERATION))


def regenerated(store: Any, active: CycleVersion, today: dt.date) -> Trame | None:
    """The active version written anew by the running engine from the week after today,
    with its template, candidate, levers and level: a preparation to its race, from its
    first week if it has not started, a general block at its level; a recovery or a
    rebuild from its own first week and the inputs frozen with it, so that each week keeps
    its place in the cycle, of which the weeks from the week after today, however many.
    None when the trame would leave weeks unheld (the race's week passed, or the race
    moved later), or a recovery or a rebuild would hold no week after today (`ended`)."""
    templates = cycle_templates.load(paths.vault_root())
    catalogue = session_types.load(paths.vault_root())
    inputs = cycle_inputs.inputs(store, templates, today)
    if active.kind in RESUMED:
        return _resumed(_rewritten(store, active, templates), inputs.origin)
    if active.kind == CycleKind.GENERAL:
        general = templates.general_at(active.level or templates.default_level)
        if general is None:
            raise ConfigError(f"no general template at the level {active.level}")
        return generator.general(general, inputs, catalogue)
    if active.kind != CycleKind.PREPARATION or active.trame.levers is None:
        return None
    race = next((race for race in race_model.typed(store) if race.key == active.race_key),
                None)
    if race is None or race.goal is None or iso_week.of(race.on) < inputs.origin:
        return None
    template = next((found for found in templates.preparation
                     if found.slug == active.trame.template),
                    templates.preparation_for(race.goal.distance_km, race.goal.terrain))
    if template is None:
        raise ConfigError(f"no cycle template serves {race.goal.distance_km:g} km on "
                          f"{race.goal.terrain}")
    trame = generator.preparation(template, cycle_inputs.goal(race), active.trame.levers,
                                  inputs, catalogue, candidate=active.trame.candidate)
    starts = max(inputs.origin, active.trame.weeks[0].label)
    return trame if trame.weeks[0].label == starts else None


def _rewritten(store: Any, active: CycleVersion, templates: cycle_templates.CycleTemplates
               ) -> Trame | None:
    """A recovery or a rebuild generated again from its first week, with its inputs; a
    recovery from the race it follows."""
    frozen = active.trame.hypotheses
    if active.kind == CycleKind.REBUILD:
        return generator.rebuild(templates.rebuild, frozen, cycle_transitions.rebuild_until(
            race_model.typed(store), templates, iso_week.monday(frozen.origin)))
    race = next((race for race in race_model.typed(store) if race.key == active.race_key),
                None)
    recovery = (templates.recovery_after(race.distance_km, race.climb_m)
                if race is not None and race.distance_km is not None else None)
    if recovery is None:
        return None
    if _extension(active, recovery):
        return generator.recovery_extension(recovery, frozen)
    return generator.recovery(recovery, frozen)


def _extension(active: CycleVersion, recovery: cycle_templates.Recovery) -> bool:
    """A recovery lengthened by one week: its cause says so, or, once written anew, its one
    week at its own origin where the template writes more."""
    weeks = active.trame.weeks
    return active.cause == CycleCause.EXTENSION or (
        len(weeks) == 1 and weeks[0].label == active.trame.hypotheses.origin
        and int(recovery.weeks.low) > 1)


def _resumed(trame: Trame | None, origin: str) -> Trame | None:
    """The weeks of `trame` from `origin` on, however many: the weeks before stay with the
    version they were run in. None when none is left."""
    if trame is None:
        return None
    weeks = tuple(week for week in trame.weeks if week.label >= origin)
    return replace(trame, weeks=weeks) if weeks else None


def ended(store: Any, active: CycleVersion, today: dt.date) -> bool:
    """Whether a recovery an older engine wrote is over as the running engine writes it:
    generated again from its own first week, it holds no week after today. The general
    preparation then follows it, as on its last day."""
    if active.kind != CycleKind.RECOVERY or not stale(active):
        return False
    trame = _rewritten(store, active, cycle_templates.load(paths.vault_root()))
    following = iso_week.shift(iso_week.of(today), 1)
    return trame is not None and all(week.label < following for week in trame.weeks)
