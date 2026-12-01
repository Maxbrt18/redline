"""A key session's intensity rendered through one path: its band moved by the length of
its repetitions and by its week's distance to the race, the effort its type aims at next
to its pace."""

from __future__ import annotations

import datetime as dt

import pytest
from conftest import CATALOGUE

from redline.model import cycle_templates, iso_week
from redline.model import plan_generator as generator
from redline.model.cycle_templates import Intensity, Range
from redline.model.intensity import References
from redline.model.pacing import Pacing
from redline.model.progression import Dose
from redline.model.vocabulary import (
    CycleKind,
    IntensityRef,
    KeyRole,
    PaceDomain,
    RaceTerrain,
    SessionIntent,
)

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
#: CS of 4 m/s (4:10/km), the first threshold at 82 % of it, a goal at 3.9 m/s.
REFS = References(critical_speed_mps=4.0, first_threshold_mps=3.28, goal_speed_mps=3.9)
PACING = Pacing(REFS, TEMPLATES, CATALOGUE)
#: A Monday, so a week is a whole number of weeks from it.
RACE = dt.date(2031, 4, 7)
WEEK = iso_week.of(RACE - dt.timedelta(weeks=4))
INPUTS = generator.Inputs("2031-W01", start_km=50, start_long_km=16, held_km=55,
                          ramp_max_pct=10, long_step_max_pct=10)


def _trame(template: str = "half-road", kind: CycleKind = CycleKind.PREPARATION
           ) -> generator.Trame:
    goal = generator.Goal(RACE, 21.1, RaceTerrain.ROAD) if kind == CycleKind.PREPARATION \
        else None
    return generator.Trame(kind, template, "", (), (), (), INPUTS, goal=goal)


def _key(ref: IntensityRef, band: tuple[float, float], *, rep_seconds: float | None = 300,
         weeks_to_race: int = 4, session_type: str | None = None) -> generator.Key:
    week = iso_week.of(RACE - dt.timedelta(weeks=weeks_to_race))
    dose = None if rep_seconds is None else Dose((("reps", 3.0), ("rep_seconds", rep_seconds)))
    return generator.Key(week, 1, "threshold", KeyRole.KEY, dose,
                         Intensity(ref, Range(*band)), intent=SessionIntent.THRESHOLD,
                         session_type=session_type)


def _speeds(key: generator.Key, trame: generator.Trame | None = None) -> Range:
    assert key.intensity is not None
    seconds = key.dose.get("rep_seconds") if key.dose is not None else None
    return PACING.moved(key.intensity, trame or _trame(), key.week, seconds).band


def test_a_threshold_band_holds_for_four_to_five_minutes_and_slows_as_the_rep_lengthens():
    band = (90, 95)
    assert _speeds(_key(IntensityRef.CRITICAL_SPEED, band, rep_seconds=270)) == Range(90, 95)
    one, three, eight, fifteen = (_speeds(_key(IntensityRef.CRITICAL_SPEED, band,
                                               rep_seconds=seconds))
                                  for seconds in (60, 180, 480, 900))
    assert one.low > three.low > eight.low > fifteen.low
    assert one == pytest.approx(Range(94.05, 99.275))
    assert fifteen == pytest.approx(Range(85.5, 90.25))
    assert eight != fifteen, "3 x 8 min and 3 x 15 min no longer share one band"


def test_a_key_session_renders_at_its_dose_or_at_the_repetitions_a_session_runs():
    short = _key(IntensityRef.CRITICAL_SPEED, (90, 95), rep_seconds=300)
    long = _key(IntensityRef.CRITICAL_SPEED, (90, 95), rep_seconds=900)
    assert PACING.key(short, _trame()) != PACING.key(long, _trame())
    assert PACING.key(short, _trame(), seconds=900) == PACING.key(long, _trame())


def test_a_band_without_a_repetition_length_is_rendered_as_declared():
    assert _speeds(_key(IntensityRef.CRITICAL_SPEED, (90, 95), rep_seconds=None)) == \
        Range(90, 95)


@pytest.mark.parametrize("ref", [IntensityRef.FIRST_THRESHOLD, IntensityRef.RPE,
                                 IntensityRef.HR_ZONE])
def test_no_other_band_moves_with_the_length(ref):
    band = (2, 3) if ref == IntensityRef.HR_ZONE else (7, 8) if ref == IntensityRef.RPE \
        else (95, 100)
    assert _speeds(_key(ref, band, rep_seconds=1800)) == Range(*band)


@pytest.mark.parametrize(("template", "weeks", "pct"), [
    ("half-road", 9, 95), ("half-road", 7, 95), ("half-road", 5, 97.5), ("half-road", 3, 100),
    ("half-road", 1, 100), ("marathon-road", 12, 95), ("marathon-road", 8, 97.5),
    ("marathon-road", 6, 100), ("short-road", 6, 96), ("trail", 9, 100),
])
def test_the_goal_pace_rises_from_effort_to_the_goal_as_the_race_comes(template, weeks, pct):
    key = _key(IntensityRef.GOAL_PACE, (99, 101), rep_seconds=600, weeks_to_race=weeks)
    assert _speeds(key, _trame(template)) == pytest.approx(Range(99 * pct / 100,
                                                                 101 * pct / 100))


def test_a_goal_pace_outside_a_preparation_is_rendered_as_declared():
    key = _key(IntensityRef.GOAL_PACE, (99, 101), weeks_to_race=9)
    assert _speeds(key, _trame("maintain", CycleKind.GENERAL)) == Range(99, 101)


def test_the_effort_the_type_aims_at_is_rendered_next_to_its_pace():
    rendered = PACING.key(_key(IntensityRef.CRITICAL_SPEED, (90, 95), rep_seconds=300,
                               session_type="threshold-5min"), _trame())
    assert rendered is not None and rendered.pace_s is not None
    assert rendered.rpe == CATALOGUE.named("threshold-5min").rpe
    effort = PACING.key(_key(IntensityRef.RPE, (7, 8), session_type="threshold-5min"),
                        _trame())
    assert effort is not None and (effort.pace_s, effort.rpe) == (None, Range(7, 8))
    uncalibrated = Pacing(References(), TEMPLATES, CATALOGUE).key(
        _key(IntensityRef.CRITICAL_SPEED, (90, 95), session_type="threshold-5min"), _trame())
    assert uncalibrated is not None and (uncalibrated.pace_s, uncalibrated.rpe) == (None, None)


@pytest.mark.parametrize("slug", ["goal-pace-3min", "goal-pace-10min", "goal-pace-15min"])
def test_race_pace_repetitions_show_their_effort_next_to_the_goal_pace(slug):
    key = _key(IntensityRef.GOAL_PACE, (99, 101), rep_seconds=600, session_type=slug)
    rendered = PACING.key(key, _trame())
    assert rendered is not None and rendered.pace_s is not None
    assert rendered.rpe == Range(7, 7.5)


def test_a_key_session_without_an_intensity_renders_nothing():
    key = generator.Key("2031-W10", 1, "test", KeyRole.TEST)
    assert PACING.key(key, _trame()) is None


@pytest.mark.parametrize(("seconds", "pct"), [(30, (104, 108)), (60, (100, 104)),
                                              (180, (93, 97)), (600, (85, 90)),
                                              (1200, (85, 90))])
def test_a_segment_run_by_its_duration_takes_the_band_its_duration_calls_for(seconds, pct):
    rendered = PACING.segment(PaceDomain.BY_DURATION, _trame(), WEEK, seconds)
    assert rendered is not None and rendered.pace_s == pytest.approx(Range(1000 / (4.0 * pct[0] / 100),
                                                  1000 / (4.0 * pct[1] / 100)))


def test_the_longer_a_by_duration_segment_the_slower():
    rendered = [PACING.segment(PaceDomain.BY_DURATION, _trame(), WEEK, seconds)
                for seconds in (30, 60, 120, 180, 300, 480, 600)]
    paces = [found.pace_s for found in rendered if found is not None]
    assert len(paces) == len(rendered) and all(pace is not None for pace in paces)
    lows = [pace.low for pace in paces if pace is not None]
    assert lows == sorted(lows)


@pytest.mark.parametrize(("domain", "pct"), [
    (PaceDomain.STEADY, (78, 82)), (PaceDomain.EFFORT_MARATHON, (82, 86)),
    (PaceDomain.EFFORT_HALF, (90, 93)), (PaceDomain.EFFORT_10K, (96, 99)),
    (PaceDomain.EFFORT_5K, (101, 104)), (PaceDomain.EFFORT_3K, (105, 108)),
])
def test_an_effort_segment_takes_its_band_of_critical_speed_whatever_its_length(domain, pct):
    short, long = (PACING.segment(domain, _trame(), WEEK, seconds) for seconds in (60, 900))
    assert short == long
    assert short is not None and short.pace_s == pytest.approx(
        Range(1000 / (4.0 * pct[0] / 100), 1000 / (4.0 * pct[1] / 100)))


def test_a_goal_pace_segment_rises_with_the_weeks_to_the_race_like_a_key_session():
    early, late = (PACING.segment(PaceDomain.GOAL_PACE, _trame(), iso_week.of(
        RACE - dt.timedelta(weeks=weeks))) for weeks in (7, 2))
    assert early is not None and early.pace_s is not None
    assert late is not None and late.pace_s is not None
    assert (early.pace_s.low, early.pace_s.high) == pytest.approx(
        (1000 / (3.9 * 0.99 * 0.95), 1000 / (3.9 * 1.01 * 0.95)))
    assert (late.pace_s.low, late.pace_s.high) == pytest.approx(
        (1000 / (3.9 * 0.99), 1000 / (3.9 * 1.01)))


def test_a_sprint_and_a_by_duration_segment_in_metres_render_no_pace():
    assert PACING.segment(PaceDomain.SPRINT, _trame(), WEEK, 15) is None
    assert PACING.segment(PaceDomain.BY_DURATION, _trame(), WEEK) is None
