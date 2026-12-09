"""A preparation holds while the rest of its trame is reachable by the engine's rules."""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from conftest import CATALOGUE

from redline.model import cycle_templates, hypotheses, iso_week, session_types
from redline.model import plan_generator as generator
from redline.model.hypotheses import ClosedWeek, Fallen, Observed
from redline.model.session_types import SessionTypes
from redline.model.vocabulary import (
    GeneralLevel,
    HypothesisKind,
    HypothesisOutcome,
    PlanPhase,
    RaceTerrain,
    SessionIntent,
)

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
HALF = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
CALIBRATED_ON = dt.date(2030, 12, 1)
GOAL = generator.Goal(dt.date(2031, 4, 6), 21.1, RaceTerrain.ROAD, 5400)
INPUTS = generator.Inputs("2031-W02", 40, 14, 50, 10, 10, minutes_per_week=360,
                          easy_pace_s=330, calibrated=True, calibration_on=CALIBRATED_ON,
                          lineages=(("threshold", 1),), types_run=("threshold-3min",))
#: A Wednesday of the specific block, two build weeks before the peak (2031-W12).
SPECIFIC_DAY = dt.date(2031, 3, 5)
#: The threshold's last level before the taper, in 2031-W12.
PLANNED_THRESHOLD = 3


#: The catalogue whose race pace is its repetitions alone: the specific block's hard slot
#: then falls back on the threshold in the weeks they do not serve, beside the threshold
#: of the moderate slot.
REPETITIONS = dataclasses.replace(CATALOGUE, types=tuple(
    kind for kind in CATALOGUE.types
    if kind.intent != SessionIntent.RACE_PACE or session_types.repeated(kind)))


def _trame(inputs: generator.Inputs = INPUTS, goal: generator.Goal = GOAL,
           catalogue: SessionTypes = CATALOGUE) -> generator.Trame:
    assert HALF is not None
    return generator.preparation(HALF, goal, generator.candidate_levers(HALF)["balanced"],
                                 inputs, catalogue, candidate="balanced")


def _ran(trame: generator.Trame, today: dt.date) -> tuple[ClosedWeek, ...]:
    """Every closed week of the trame run as planned, deloads and taper left out, newest
    first."""
    current = iso_week.of(today)
    return tuple(ClosedWeek(week.label, week.volume_km, week.long_run_km)
                 for week in reversed(trame.weeks)
                 if week.label < current and not week.deload and week.phase != PlanPhase.TAPER)


def _weeks(*ran: tuple[str, float, float]) -> tuple[ClosedWeek, ...]:
    return tuple(ClosedWeek(*week) for week in ran)


def _observed(trame: generator.Trame, today: dt.date = SPECIFIC_DAY, **changes) -> Observed:
    base = Observed(today, _ran(trame, today), (("threshold", PLANNED_THRESHOLD),), 360,
                    CALIBRATED_ON, GOAL)
    return dataclasses.replace(base, **changes)


def _kinds(review: hypotheses.Review) -> set[HypothesisKind]:
    return {found.kind for found in review.fallen}


def test_a_preparation_run_as_planned_holds():
    trame = _trame()
    review = hypotheses.check(trame, _observed(trame))
    assert review == hypotheses.HOLDS


def test_only_a_preparation_is_checked():
    general = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN), INPUTS, CATALOGUE)
    assert hypotheses.check(general, _observed(_trame(), weeks=())) \
        == hypotheses.HOLDS


def test_one_short_week_never_drops_the_volume():
    trame = _trame()
    weeks = _weeks(("2031-W09", 40.0, 16.0), ("2031-W08", 48.4, 14.5))
    review = hypotheses.check(trame, _observed(trame, weeks=weeks))
    assert HypothesisKind.VOLUME_HELD not in _kinds(review)


def test_two_short_weeks_from_which_the_ramp_misses_the_peak_drop_the_volume():
    trame = _trame()
    weeks = _weeks(("2031-W09", 38.0, 16.0), ("2031-W08", 36.0, 14.5))
    review = hypotheses.check(trame, _observed(trame, weeks=weeks))
    assert review.outcome == HypothesisOutcome.REPLAN
    # From 2031-W09, two build weeks climb to the last week of the plateau, 2031-W12, the
    # deload aside.
    assert review.fallen == (Fallen(HypothesisKind.VOLUME_HELD, round(38 * 1.1 ** 2, 1),
                                    48.4),)


def test_two_short_weeks_the_ramp_still_lifts_to_the_peak_hold():
    trame = _trame()
    weeks = _weeks(("2031-W09", 50.0, 16.0), ("2031-W08", 45.0, 14.5))
    review = hypotheses.check(trame, _observed(trame, weeks=weeks))
    assert review == hypotheses.HOLDS


def test_the_volume_is_not_read_before_two_weeks_of_the_version_have_closed():
    trame = _trame()
    review = hypotheses.check(trame, _observed(trame, dt.date(2031, 1, 15),
                                               weeks=_weeks(("2031-W02", 10.0, 5.0),
                                                            ("2031-W01", 10.0, 5.0))))
    assert review == hypotheses.HOLDS


def test_once_the_peak_has_passed_the_volume_is_not_checked():
    trame = _trame()
    day = dt.date(2031, 3, 26)
    weeks = _weeks(("2031-W12", 20.0, 8.0), ("2031-W10", 20.0, 8.0))
    review = hypotheses.check(trame, _observed(trame, day, weeks=weeks))
    assert not _kinds(review) & {HypothesisKind.VOLUME_HELD, HypothesisKind.LONG_RUN_HELD}


def test_two_weeks_whose_long_runs_the_step_cannot_lift_drop_the_long_run():
    trame = _trame()
    short = _weeks(("2031-W09", 48.4, 11.0), ("2031-W08", 48.4, 10.0))
    review = hypotheses.check(trame, _observed(trame, weeks=short))
    # From 2031-W09, two build weeks lift the long run to the 15.5 km of 2031-W12, the
    # specific block's long run climbing towards its share.
    assert review.fallen == (Fallen(HypothesisKind.LONG_RUN_HELD, round(11 * 1.1 ** 2, 1),
                                    15.5),)
    one = _weeks(("2031-W09", 48.4, 12.0), ("2031-W08", 48.4, 14.5))
    assert hypotheses.check(trame, _observed(trame, weeks=one)) == hypotheses.HOLDS


def test_a_lineage_too_many_levels_behind_its_last_planned_one_drops_its_position():
    trame = _trame(catalogue=REPETITIONS)
    review = hypotheses.check(trame, _observed(trame, lineages=(("threshold", 1),)))
    assert review.outcome == HypothesisOutcome.REPLAN
    # The threshold's last key session before the taper is 2031-W12, at level 4, its type
    # run once already in the deload before it: from 2031-W10, one exposure outside the
    # deloads is left to climb three levels from 1.
    assert review.fallen == (Fallen(HypothesisKind.LINEAGE_POSITION, 3.0, 1.0, "threshold"),)


def test_a_lineage_one_level_behind_with_one_exposure_to_climb_holds():
    trame = _trame(catalogue=REPETITIONS)
    day = dt.date(2031, 2, 5)
    review = hypotheses.check(trame, _observed(trame, day, lineages=(("threshold", 2),)))
    assert HypothesisKind.LINEAGE_POSITION not in _kinds(review), \
        "the specific block's exposures are all left: one climb from 2 reaches the 3 planned"


def test_a_lineage_ahead_of_its_trame_holds():
    trame = _trame()
    review = hypotheses.check(trame, _observed(trame, lineages=(("threshold", 6),)))
    assert review == hypotheses.HOLDS


def test_a_version_generated_from_doses_has_no_level_to_read():
    trame = _trame()
    legacy = dataclasses.replace(trame, keys=tuple(
        dataclasses.replace(key, intent=None, session_type=None, level=None, size=None)
        for key in trame.keys))
    assert hypotheses.check(legacy, _observed(legacy, lineages=(("threshold", 0),))) \
        == hypotheses.HOLDS


def test_fewer_minutes_a_week_ahead_no_longer_fits_drop_the_availability():
    trame = _trame()
    review = hypotheses.check(trame, _observed(trame, minutes_per_week=250))
    assert review.outcome == HypothesisOutcome.REPLAN
    assert review.fallen == (Fallen(HypothesisKind.AVAILABILITY, 250.0, 360.0),)


def test_other_minutes_every_week_ahead_still_fits_hold():
    trame = _trame()
    review = hypotheses.check(trame, _observed(trame, minutes_per_week=340))
    assert review == hypotheses.HOLDS


def test_more_time_lifts_a_peak_the_time_capped():
    capped = _trame(dataclasses.replace(INPUTS, minutes_per_week=250))
    assert any(risk.kind == generator.TrameRisk.TIME_BOUND for risk in capped.risks)
    held = hypotheses.check(capped, _observed(capped, minutes_per_week=250))
    lifted = hypotheses.check(capped, _observed(capped, minutes_per_week=None))
    assert held == hypotheses.HOLDS
    assert _kinds(lifted) == {HypothesisKind.AVAILABILITY}


def test_a_race_moved_drops_the_goal():
    trame = _trame()
    moved = dataclasses.replace(GOAL, on=dt.date(2031, 4, 13))
    review = hypotheses.check(trame, _observed(trame, goal=moved))
    assert review.outcome == HypothesisOutcome.REPLAN
    assert review.fallen == (Fallen(HypothesisKind.GOAL, field="on"),)


def test_a_new_goal_time_or_calibration_only_renders_the_paces_again():
    trame = _trame()
    review = hypotheses.check(trame, _observed(
        trame, goal=dataclasses.replace(GOAL, goal_time_s=5300),
        calibration_on=dt.date(2031, 3, 1)))
    assert review.outcome == HypothesisOutcome.RECALIBRATE
    assert _kinds(review) == {HypothesisKind.GOAL_TIME, HypothesisKind.CALIBRATION}
    assert review.replanning == ()


def test_a_version_that_froze_no_terrain_compares_neither_terrain_nor_goal_time():
    trame = _trame(goal=generator.Goal(GOAL.on, GOAL.distance_km))
    review = hypotheses.check(trame, _observed(trame))
    assert review == hypotheses.HOLDS


def test_two_causes_found_the_same_day_ask_for_one_review():
    trame = _trame()
    version = uuid.uuid4()
    review = hypotheses.check(trame, _observed(
        trame, minutes_per_week=250, goal=dataclasses.replace(GOAL, on=dt.date(2031, 4, 13)),
        calibration_on=dt.date(2031, 3, 1)))
    assert review.replanning == (HypothesisKind.AVAILABILITY, HypothesisKind.GOAL)
    assert hypotheses.review_key(version, review) == f"plan-review:{version}:availability+goal"


def test_nothing_that_calls_for_a_new_version_asks_for_no_review():
    assert hypotheses.review_key(uuid.uuid4(), hypotheses.HOLDS) is None


def test_first_times_left_with_no_room_on_the_build_weeks_left_replan():
    goal = dataclasses.replace(GOAL, firsts=("night",))
    trame = _trame(goal=goal)
    assert any(key.role == "first" for key in trame.keys)
    taper_day = dt.date(2031, 3, 26)
    pending = hypotheses.check(trame, _observed(trame, taper_day, goal=goal))
    assert pending.fallen == (Fallen(HypothesisKind.FIRSTS, 1.0, 0.0),)
    done = hypotheses.check(trame, _observed(trame, taper_day, goal=goal,
                                             firsts_done=frozenset({"night"})))
    assert done == hypotheses.HOLDS
    assert hypotheses.check(trame, _observed(trame, goal=goal)) \
        == hypotheses.HOLDS, "build weeks are left: the first slides"
    changed = hypotheses.check(trame, _observed(trame, goal=GOAL))
    assert changed.fallen == (Fallen(HypothesisKind.GOAL, field="firsts"),)


def test_other_days_a_week_to_run_drop_the_runs_a_week():
    trame = _trame(dataclasses.replace(INPUTS, runs_per_week=5))
    assert hypotheses.check(trame, _observed(trame, runs_per_week=5)) == hypotheses.HOLDS
    review = hypotheses.check(trame, _observed(trame, runs_per_week=4))
    assert review.outcome == HypothesisOutcome.REPLAN
    assert review.fallen == (Fallen(HypothesisKind.RUNS_PER_WEEK, 4.0, 5.0),)
    assert hypotheses.check(_trame(), _observed(_trame(), runs_per_week=4)) == \
        hypotheses.HOLDS, "a version that froze no runs a week compares none"


def _older(trame: generator.Trame) -> generator.Trame:
    return dataclasses.replace(trame, generation=generator.PLAN_GENERATION - 1)


def test_a_version_written_by_an_older_engine_asks_for_a_replan():
    trame = _older(_trame())
    review = hypotheses.check(trame, _observed(trame, generation=generator.PLAN_GENERATION))
    assert review.fallen == (Fallen(HypothesisKind.PLAN_GENERATION,
                                    float(generator.PLAN_GENERATION),
                                    float(generator.PLAN_GENERATION - 1)),)
    assert review.outcome == HypothesisOutcome.REPLAN


def test_a_version_written_by_the_running_engine_or_an_engine_not_read_holds():
    trame = _trame()
    assert hypotheses.check(trame, _observed(trame, generation=generator.PLAN_GENERATION)) \
        == hypotheses.HOLDS
    assert hypotheses.check(_older(trame), _observed(trame)) == hypotheses.HOLDS


def test_an_older_engine_asks_nothing_once_no_build_week_follows_the_current_one():
    trame = _older(_trame())
    last = [week.label for week in trame.weeks
            if week.phase in generator.BUILD_PHASES and not week.deload][-1]
    for day in (iso_week.monday(last), iso_week.monday(trame.weeks[-1].label)):
        review = hypotheses.check(trame, _observed(trame, day, weeks=(),
                                                   generation=generator.PLAN_GENERATION))
        assert HypothesisKind.PLAN_GENERATION not in _kinds(review), day


def test_a_general_preparation_written_by_an_older_engine_waits_for_its_next_block():
    general = _older(generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN), INPUTS,
                                       CATALOGUE))
    assert hypotheses.check(general, _observed(general, weeks=(),
                                               generation=generator.PLAN_GENERATION)) \
        == hypotheses.HOLDS


def test_a_replan_left_untaken_for_one_generation_is_asked_again_for_the_next():
    trame = dataclasses.replace(_trame(), generation=0)
    version = uuid.uuid4()
    keys = [hypotheses.review_key(version, hypotheses.check(
        trame, _observed(trame, generation=engine))) for engine in (1, 2)]
    assert keys == [f"plan-review:{version}:plan_generation@1",
                    f"plan-review:{version}:plan_generation@2"]
