"""The plan over a whole preparation: what an athlete who takes a candidate and follows the
review week by week is shown, and what the gate lets them run (`trajectory.py`).

The trame is generated once, when the candidate is taken, and read by every review after
it: what the recomputed skeleton lost week after week (its deloads, its ramp, its phases)
holds, and the gate holds each week to it: a taper week to the week before the taper, its
cut to the taper band.
"""

from __future__ import annotations

import itertools

import pytest
import trajectory
from trajectory import Lived

from redline.analysis import cycle_inputs
from redline.model import iso_week
from redline.model.plan_generator import BUILD_PHASES
from redline.model.vocabulary import (
    DeadlineKind,
    DeadlineStatus,
    Decider,
    HypothesisKind,
    HypothesisOutcome,
    PlanPhase,
    RacePriority,
    RaceState,
)
from redline.service import plan_revision

#: The order a preparation's phases come in.
ORDER = (PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC, PlanPhase.TAPER)
#: A progressive taper's first week: well inside the band, which bounds the mean drop.
FIRST_TAPER_CUT = 0.2
#: A trame's figures are rounded to 0.1 km.
ROUNDING_KM = 0.1


@pytest.fixture(scope="module")
def followed() -> tuple[Lived, ...]:
    """Every week of the half followed from 30 km a week, nothing missed."""
    return trajectory.simulate().weeks


def _builds(lived: tuple[Lived, ...]) -> list[Lived]:
    return [week for week in lived if week.shown and week.shown.phase in BUILD_PHASES]


def test_the_review_shows_a_bound_for_every_week_to_the_race(followed):
    assert [lived.week for lived in followed][-1] == iso_week.of(trajectory.RACE_ON)
    assert all(lived.shown is not None for lived in followed)
    ranks = [ORDER.index(lived.shown.phase) for lived in followed if lived.shown]
    assert ranks == sorted(ranks)


def test_the_gate_accepts_what_the_review_shows_an_athlete_who_follows(followed):
    refused = [(lived.week, lived.shown.volume_km, lived.ceiling_km) for lived in followed
               if lived.shown and lived.shown.volume_km > lived.ceiling_km + ROUNDING_KM]
    assert refused == []


def test_the_review_shows_every_deload_the_trame_placed_and_the_athlete_runs_it(followed):
    store = trajectory.simulate().store
    assert store.cycle is not None
    placed = [week.label for week in store.cycle.trame.weeks if week.deload]
    assert placed, "a preparation of this length has a deload"
    for before, week in itertools.pairwise(followed):
        if week.week in placed:
            assert week.shown and before.shown and week.shown.volume_km < before.shown.volume_km
            assert week.run_km < before.run_km, week.week


def test_an_athlete_who_follows_reaches_the_trame_s_peak_before_the_taper(followed):
    peak = max(lived.shown.volume_km for lived in _builds(followed) if lived.shown)
    assert max(lived.run_km for lived in followed) >= peak - ROUNDING_KM


def test_an_athlete_who_follows_lives_every_phase_of_the_template(followed):
    lived = {week.shown.phase for week in followed if week.shown}
    assert lived >= {PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC, PlanPhase.TAPER}, lived


def test_after_missed_weeks_the_review_still_gives_a_volume_to_run():
    lived = trajectory.simulate(missed={3, 4, 5}).weeks
    after = lived[6:]
    assert all(week.shown and week.shown.volume_km > 0 for week in after)


def test_after_a_missed_week_the_athlete_climbs_back_to_what_they_held():
    lived = trajectory.simulate(missed={3}).weeks
    before = lived[2].run_km
    builds = _builds(lived[4:])
    assert max(week.run_km for week in builds) >= before, [week.run_km for week in builds]


def _first_taper_week_cut_by_a_fifth(followed):
    """The store as lived up to the first taper week, and a revision of that week
    running a fifth less than the week before it, decided by judgment."""
    taper = next(index for index, lived in enumerate(followed)
                 if lived.shown and lived.shown.phase == PlanPhase.TAPER)
    week, before = followed[taper].week, followed[taper - 1]
    store = trajectory.simulate(through=before.week).store
    volume = round(before.run_km * (1 - FIRST_TAPER_CUT), 1)
    long_run = round(volume / 3, 1)
    return store, week, trajectory.revision(week, volume, long_run,
                                            trajectory.review_day(week),
                                            decided=Decider.JUDGMENT)


def test_the_taper_band_accepts_a_first_taper_week_cut_by_a_fifth(followed):
    store, week, cut = _first_taper_week_cut_by_a_fifth(followed)
    unread: list[str] = []
    assert plan_revision.taper_errors(store, week, cut, unread.append) == []
    assert not unread
    assert trajectory.CyclePlanner().refusals(store, week, cut) == []



def test_the_review_shows_the_bound_the_gate_applies_before_the_taper(followed):
    apart = [(lived.week, lived.shown.volume_km, lived.ceiling_km) for lived in followed
             if lived.shown and lived.shown.phase != PlanPhase.TAPER
             and abs(lived.shown.volume_km - lived.ceiling_km) > ROUNDING_KM]
    assert apart == []


def test_an_athlete_without_history_starts_from_the_start_the_coach_declares():
    with pytest.raises(cycle_inputs.NoStart, match="redline cycle start"):
        trajectory.simulate(start_km=0, start_long_km=0)
    result = trajectory.simulate(start_km=0, start_long_km=0, declared=(12.0, 5.0))
    assert all(week.shown and week.shown.volume_km > 0 for week in result.weeks), \
        [week.shown for week in result.weeks]
    first = result.store.cycle.trame.weeks[0]
    assert first.volume_km <= 12.0 * 1.1 and first.long_run_km <= 5.0 * 1.1, \
        "the trame grows from the declared start, not from an invented one"


def _replanned(lived: tuple[Lived, ...]) -> list[str]:
    return [week.week for week in lived if week.review.outcome == HypothesisOutcome.REPLAN]


def test_an_athlete_who_follows_never_drops_a_hypothesis(followed):
    assert [week.review.fallen for week in followed if week.review.fallen] == []


def test_one_missed_week_never_replans_the_preparation():
    for missed in range(3, 6):
        assert _replanned(trajectory.simulate(missed={missed}).weeks) == [], missed


def test_two_weeks_run_far_under_the_trame_replan_it_on_the_second_sunday():
    lived = trajectory.simulate(short={2: 0.6, 3: 0.6}).weeks
    replanned = _replanned(lived)
    assert replanned == [lived[5].week], "once, at the first review after the second short week closed"
    found = lived[5].review.fallen
    assert [item.kind for item in found] == [HypothesisKind.VOLUME_HELD]


def test_two_weeks_run_a_little_under_the_trame_hold_it():
    assert _replanned(trajectory.simulate(short={2: 0.85, 3: 0.85}).weeks) == []


def test_a_first_time_not_run_slides_and_replans_only_once_no_week_can_hold_it():
    lived = trajectory.simulate(skip_firsts=True).weeks
    replanned = _replanned(lived)
    assert len(replanned) == 1, "the review asks once, when the last build week is gone"
    [week] = [item for item in lived if item.week == replanned[0]]
    assert [found.kind for found in week.review.fallen] == [HypothesisKind.FIRSTS]
    builds = [item.week for item in lived if item.shown and item.shown.phase in BUILD_PHASES]
    assert replanned[0] > builds[-1], "while a build week is left, the first slides"


def test_an_athlete_who_runs_the_first_time_never_drops_it(followed):
    assert not [item for item in followed
                if HypothesisKind.FIRSTS in {found.kind for found in item.review.fallen}]


def test_a_preparation_after_a_race_climbs_back_and_the_gate_accepts_every_week():
    start = trajectory.window_start()
    raced = iso_week.shift(start, -4)
    race = {"deadline_key": "tune-up", "kind": DeadlineKind.RACE,
            "status": DeadlineStatus.DONE, "priority": RacePriority.B,
            "race_state": RaceState.RUN, "due_on": iso_week.sunday(raced), "item": "10 km",
            "context": {"distance_km": 10.0, "terrain": "road"}, "fact_owner": "test",
            "blocks": None, "completed_on": None, "starts_on": None, "ends_on": None,
            "athlete_label": "10 km"}
    # Training, a taper week, the race week, then three weeks of return.
    lived = trajectory.simulate(history=(55, 56, 58, 30, 50, 30, 38, 40), others=(race,))
    assert lived.store.cycle is not None
    inputs = lived.store.cycle.trame.hypotheses
    assert inputs.return_km == pytest.approx((30 + 58 + 56) / 3, abs=0.1)
    assert inputs.start_km < inputs.return_km
    shown = [week for week in lived.weeks if week.shown]
    assert [(week.week, week.shown.volume_km, week.ceiling_km) for week in shown
            if week.shown.volume_km > week.ceiling_km + ROUNDING_KM] == [], (
        "the gate lets the athlete run every week of the climb back")
    builds = [week for week in lived.store.cycle.trame.weeks
              if week.phase in BUILD_PHASES and not week.deload]
    assert all(after.volume_km <= before.volume_km * 1.1 + ROUNDING_KM
               for before, after in itertools.pairwise(builds))
    assert max(week.volume_km for week in builds) >= inputs.return_km
