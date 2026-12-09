"""The cycle that follows the active one: always one in force, never a preparation entered
without the athlete."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from conftest import CATALOGUE

from redline.model import cycle_templates, cycle_transitions, iso_week
from redline.model import plan_generator as generator
from redline.model import race as race_model
from redline.model.cycle_transitions import Standing, Transition
from redline.model.cycles import CycleVersion
from redline.model.efforts import Break
from redline.model.errors import ConfigError
from redline.model.vocabulary import (
    CycleCause,
    CycleKind,
    CycleVersionState,
    GeneralLevel,
    RaceTerrain,
)

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
#: A Wednesday.
TODAY = dt.date(2030, 11, 27)
NEXT = iso_week.shift(iso_week.of(TODAY), 1)
STANDING = Standing(run_km=40, start_km=40, floor_km=25)
INPUTS = generator.Inputs(NEXT, 40, 14, 50, 10, 10)


def race(key: str, on: dt.date, state: str, distance_km: float | None = 10,
         priority: str = "a") -> race_model.Race:
    context = {} if distance_km is None else {"distance_km": distance_km}
    return race_model.from_row({"deadline_key": key, "kind": "race", "priority": priority,
                                "race_state": state, "status": "scheduled", "due_on": on,
                                "context": context})


def version(kind: CycleKind, *, origin: str = NEXT, race_key: str | None = None,
            level: GeneralLevel | None = None, created_on: dt.date = TODAY) -> CycleVersion:
    inputs = generator.Inputs(origin, 40, 14, 50, 10, 10)
    if kind == CycleKind.GENERAL:
        trame = generator.general(TEMPLATES.general_at(level or GeneralLevel.MAINTAIN), inputs,
                                  CATALOGUE)
    elif kind == CycleKind.RECOVERY:
        trame = generator.recovery(TEMPLATES.recovery_after(10), inputs)
    elif kind == CycleKind.REBUILD:
        trame = generator.rebuild(TEMPLATES.rebuild, inputs)
    else:
        template = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
        trame = generator.candidates(template, generator.Goal(TODAY + dt.timedelta(weeks=12),
                                                              21.1), inputs, CATALOGUE)[0]
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, trame,
                        CycleCause.TRANSITION, race_key, level, created_on)


def following(active, races=(), breaks=(), standing=STANDING, today=TODAY, first=False):
    return cycle_transitions.next_cycle(active, races, breaks, standing, today, TEMPLATES,
                                        first=first)


def _last_day_of(found: CycleVersion) -> dt.date:
    """The Sunday of its last week, when its review is written."""
    return iso_week.monday(found.last_week) + dt.timedelta(days=6)


def test_without_a_cycle_the_general_preparation_starts_and_the_first_is_the_takeover():
    assert following(None, first=True) == Transition(CycleKind.GENERAL, CycleCause.MIGRATION,
                                                     level=GeneralLevel.MAINTAIN)
    assert following(None).cause == CycleCause.TRANSITION


def test_without_a_cycle_a_race_run_within_its_recovery_starts_one():
    ran = race("ten", TODAY - dt.timedelta(days=3), "run")
    assert following(None, [ran]) == Transition(CycleKind.RECOVERY, CycleCause.TRANSITION,
                                                race=ran)
    long_ago = race("ten", TODAY - dt.timedelta(weeks=3), "run")
    assert following(None, [long_ago]).kind == CycleKind.GENERAL, "its recovery is over"
    unknown = race("ten", TODAY - dt.timedelta(days=3), "run", distance_km=None)
    assert following(None, [unknown]).kind == CycleKind.GENERAL, \
        "a race without its distance has no recovery template"


def test_a_preparation_gives_way_to_a_recovery_once_its_race_is_run():
    preparation = version(CycleKind.PREPARATION, race_key="half")
    ahead = race("half", TODAY + dt.timedelta(weeks=12), "active", 21.1)
    assert following(preparation, [ahead]) is None
    ran = race("half", TODAY - dt.timedelta(days=1), "abandoned", 21.1)
    assert following(preparation, [ran]) == Transition(CycleKind.RECOVERY,
                                                       CycleCause.TRANSITION, race=ran)
    cancelled = race("half", TODAY + dt.timedelta(weeks=12), "cancelled", 21.1)
    assert following(preparation, [cancelled]).kind == CycleKind.GENERAL
    postponed = race("half", TODAY + dt.timedelta(weeks=12), "postponed", 21.1)
    assert following(preparation, [postponed]) is None, "a postponed race is replanned"
    demoted = race("half", TODAY + dt.timedelta(weeks=12), "active", 21.1, priority="b")
    assert following(preparation, [demoted]).kind == CycleKind.GENERAL, \
        "a race no longer of priority A leaves no goal to prepare"


def test_the_general_preparation_starts_its_next_block_in_its_last_week():
    general = version(CycleKind.GENERAL, origin=iso_week.of(TODAY), level=GeneralLevel.LIGHT)
    assert following(general) is None
    last = _last_day_of(general)
    assert following(general, today=last - dt.timedelta(days=1)) is None, \
        "the last week is lived within its block"
    assert following(general, today=last) == Transition(
        CycleKind.GENERAL, CycleCause.BLOCK_END, level=GeneralLevel.LIGHT)


def test_a_race_run_during_the_general_preparation_opens_a_recovery():
    general = version(CycleKind.GENERAL, created_on=TODAY - dt.timedelta(days=10))
    ran = race("trail", TODAY - dt.timedelta(days=2), "run", 30, priority="b")
    assert following(general, [ran]).kind == CycleKind.RECOVERY
    before = race("trail", TODAY - dt.timedelta(days=12), "run", 30, priority="b")
    assert following(general, [before]) is None, "a race run before the block was written"


def test_a_recovery_and_a_rebuild_give_way_to_the_general_preparation():
    recovery = version(CycleKind.RECOVERY, origin=iso_week.of(TODAY))
    assert following(recovery, today=_last_day_of(recovery)).kind == CycleKind.GENERAL
    assert following(recovery, standing=Standing(15, 15, 25)) is None, \
        "the weeks around a race are low by design"
    rebuild = version(CycleKind.REBUILD, origin=iso_week.of(TODAY))
    assert following(rebuild, standing=Standing(30, None, 25)) is None
    assert following(rebuild, standing=Standing(50, None, 25)).kind == CycleKind.GENERAL, \
        "the volume held is run again"


def test_a_break_or_a_start_under_the_floor_calls_for_a_rebuild():
    general = version(CycleKind.GENERAL)
    pause = Break("calf", TODAY - dt.timedelta(days=2), TODAY + dt.timedelta(days=5))
    assert following(general, breaks=[pause]) == Transition(CycleKind.REBUILD,
                                                            CycleCause.TRANSITION)
    assert following(general, standing=Standing(20, 20, 25)).kind == CycleKind.REBUILD
    assert following(general, standing=Standing(20, None, 25)) is None, \
        "weeks a cycle planned low are not a drop"
    rebuild = version(CycleKind.REBUILD, origin=iso_week.of(TODAY))
    assert following(rebuild, breaks=[pause], standing=Standing(50, None, 25)) is None, \
        "a rebuild is not started again, nor left during the break"


def _goal(on: dt.date) -> race_model.Race:
    return race_model.from_row({"deadline_key": "half", "kind": "race", "priority": "a",
                                "race_state": "active", "status": "scheduled", "due_on": on,
                                "context": {"distance_km": 21.1, "terrain": "road"}})


def test_a_rebuild_ahead_of_a_goal_ends_the_week_before_its_taper():
    taper_weeks = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD).taper_weeks
    goal = _goal(TODAY + dt.timedelta(weeks=6))
    before_taper = iso_week.shift(iso_week.of(goal.on), -taper_weeks)
    preparation = version(CycleKind.PREPARATION, race_key="half")
    found = following(preparation, [goal], standing=Standing(20, 20, 25))
    assert found == Transition(CycleKind.REBUILD, CycleCause.TRANSITION, until=before_taper)
    far = generator.Inputs(NEXT, 20, 8, 70, 10, 10)
    trame = cycle_transitions.trame(found, TEMPLATES, far, CATALOGUE)
    assert generator.rebuild(TEMPLATES.rebuild, far).weeks[-1].label > before_taper, (
        "uncut, the way back from 35 to 70 km runs into the taper")
    assert trame.weeks[-1].label == before_taper, "cut, the preparation keeps a whole taper"
    assert following(version(CycleKind.GENERAL), standing=Standing(20, 20, 25)).until is None, (
        "without a goal, a rebuild runs its course")


def test_no_rebuild_starts_once_the_goal_s_taper_has_begun():
    goal = _goal(TODAY + dt.timedelta(days=4))
    preparation = version(CycleKind.PREPARATION, race_key="half")
    assert following(preparation, [goal], standing=Standing(20, 20, 25)) is None


def test_each_transition_has_its_trame_and_a_preparation_is_never_entered_by_one():
    assert cycle_transitions.trame(Transition(CycleKind.GENERAL, CycleCause.TRANSITION),
                                   TEMPLATES, INPUTS, CATALOGUE).template == GeneralLevel.MAINTAIN
    ran = race("ten", TODAY, "run")
    recovery = cycle_transitions.trame(Transition(CycleKind.RECOVERY, CycleCause.TRANSITION,
                                                  race=ran), TEMPLATES, INPUTS, CATALOGUE)
    assert recovery.kind == CycleKind.RECOVERY and recovery.weeks[0].label == NEXT
    assert cycle_transitions.trame(Transition(CycleKind.REBUILD, CycleCause.TRANSITION),
                                   TEMPLATES, INPUTS, CATALOGUE).kind == CycleKind.REBUILD
    with pytest.raises(ConfigError, match="recovery template"):
        cycle_transitions.trame(Transition(CycleKind.RECOVERY, CycleCause.TRANSITION),
                                TEMPLATES, INPUTS, CATALOGUE)
    with pytest.raises(ValueError, match="never entered by a transition"):
        cycle_transitions.trame(Transition(CycleKind.PREPARATION, CycleCause.CREATE),
                                TEMPLATES, INPUTS, CATALOGUE)


def _half_recovery(origin: str) -> CycleVersion:
    inputs = generator.Inputs(origin, 40, 14, 50, 10, 10)
    trame = generator.recovery(TEMPLATES.recovery_after(21.1), inputs)
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, trame,
                        CycleCause.TRANSITION, "half", None, TODAY)


def test_a_recovery_whose_morning_stays_above_its_base_is_lengthened_up_to_its_longest():
    ran = race("half", iso_week.monday(NEXT) - dt.timedelta(days=1), "run", distance_km=21.1)
    active = _half_recovery(NEXT)
    last = _last_day_of(active)
    sore = cycle_transitions.next_cycle(active, [ran], (), STANDING, last, TEMPLATES, sore=True)
    assert sore == Transition(CycleKind.RECOVERY, CycleCause.EXTENSION, race=ran)
    assert cycle_transitions.next_cycle(active, [ran], (), STANDING, last, TEMPLATES).kind == \
        CycleKind.GENERAL, "a morning at its base ends the recovery on its last day"
    assert cycle_transitions.next_cycle(active, [ran], (), STANDING, last - dt.timedelta(days=1),
                                        TEMPLATES, sore=True) is None, "only on its last day"
    extended = cycle_transitions.trame(sore, TEMPLATES, generator.Inputs(
        iso_week.shift(NEXT, 1), 20, 8, 50, 10, 10), CATALOGUE)
    template = TEMPLATES.recovery_after(21.1)
    assert [(week.volume_km, week.qualities) for week in extended.weeks] == [
        (round(50 * template.volume_pct.high / 100, 1), 0)], "one week, its band's top"
    second = CycleVersion(uuid.uuid4(), uuid.uuid4(), 2, CycleVersionState.ACTIVE, extended,
                          CycleCause.EXTENSION, "half", None, TODAY)
    assert cycle_transitions.next_cycle(second, [ran], (), STANDING, _last_day_of(second),
                                        TEMPLATES, sore=True).kind == CycleKind.GENERAL, \
        "two weeks after a half, the longest its template gives"


def _recovery_after(key: str, distance_km: float, origin: str) -> CycleVersion:
    trame = generator.recovery(TEMPLATES.recovery_after(distance_km),
                               generator.Inputs(origin, 40, 14, 50, 10, 10))
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, trame,
                        CycleCause.TRANSITION, key, None, TODAY)


def test_a_recovery_whose_signals_are_clean_ends_with_the_week_its_early_weeks_reach():
    ran = race("ultra", iso_week.monday(NEXT) - dt.timedelta(days=1), "run", distance_km=100)
    active = _recovery_after("ultra", 100, NEXT)
    assert len(active.trame.weeks) == 3, "three weeks planned after 100 km, two at least"
    second_sunday = iso_week.sunday(iso_week.shift(NEXT, 1))
    early = cycle_transitions.next_cycle(active, [ran], (), STANDING, second_sunday, TEMPLATES,
                                         clean=True)
    assert early == Transition(CycleKind.GENERAL, CycleCause.RECOVERED,
                               level=TEMPLATES.default_level, resumes=True)
    assert cycle_transitions.next_cycle(active, [ran], (), STANDING, second_sunday,
                                        TEMPLATES) is None, "a signal stands out: it goes on"
    assert cycle_transitions.next_cycle(
        active, [ran], (), STANDING, second_sunday - dt.timedelta(days=1), TEMPLATES,
        clean=True) is None, "only on the last day of a week"


def test_no_recovery_ends_early_within_two_weeks_of_a_marathon_or_longer():
    for distance in (42.2, 46.3, 60, 100):
        assert TEMPLATES.recovery_after(distance).early_weeks == 2, distance
    ran = race("marathon", iso_week.monday(NEXT) - dt.timedelta(days=1), "run", distance_km=42.2)
    active = _recovery_after("marathon", 42.2, NEXT)
    assert cycle_transitions.next_cycle(active, [ran], (), STANDING, iso_week.sunday(NEXT),
                                        TEMPLATES, clean=True) is None, "eight days after"


def test_a_recovery_never_ends_before_its_early_weeks():
    ran = race("ultra", iso_week.monday(NEXT) - dt.timedelta(days=1), "run", distance_km=100)
    active = _recovery_after("ultra", 100, NEXT)
    first, second = iso_week.sunday(NEXT), iso_week.sunday(iso_week.shift(NEXT, 1))
    assert cycle_transitions.next_cycle(active, [ran], (), STANDING, first, TEMPLATES,
                                        clean=True) is None, "two weeks at least after 100 km"
    assert cycle_transitions.next_cycle(active, [ran], (), STANDING, second, TEMPLATES,
                                        clean=True).cause == CycleCause.RECOVERED
