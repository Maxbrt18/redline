"""What the Plan screen says of a week against its trame."""

from __future__ import annotations

import datetime as dt

import pytest
from conftest import CATALOGUE, TEST_VAULT

from redline.model import cycle_templates
from redline.model import plan_generator as generator
from redline.model.vocabulary import PlanPhase
from redline.service import plan_view


@pytest.fixture(scope="module")
def half():
    """A half on the road prepared from W42: a test, then the specific block's hard slot,
    threshold then its heavy race-pace sessions, and the taper's race pace, each week with
    its reminder."""
    templates = cycle_templates.load(TEST_VAULT)
    return generator.candidates(templates.preparation_for(21.1, "road"),
                                generator.Goal(dt.date(2026, 11, 26), 21.1),
                                generator.Inputs("2026-W42", 30, 12, 40, 10, 10),
                                CATALOGUE)[0]


@pytest.mark.parametrize(("week", "phase", "workout", "rank", "count"), [
    ("2026-W43", PlanPhase.SPECIFIC, "threshold", 1, 2),
    ("2026-W46", PlanPhase.SPECIFIC, "race-pace", 2, 2),
    ("2026-W48", PlanPhase.TAPER, "race-pace", 2, 2),
])
def test_a_key_session_is_ranked_among_its_workout_in_its_phase(half, week, phase, workout,
                                                               rank, count):
    key, found, place, total = plan_view.key_place(half, week, 1)
    assert (key.workout, found, place, total) == (workout, phase, rank, count)


def test_a_session_whose_key_the_trame_lacks_has_no_place(half):
    assert plan_view.key_place(half, "2026-W43", 3) is None
    assert plan_view.key_place(half, "2027-W01", 1) is None


@pytest.mark.parametrize(("planned", "done", "tolerance", "held"), [
    (30.0, 29.4, 10, True),
    (31.5, 27.6, 10, False),
    (33.0, 36.3, 10, True),
    (33.0, 36.4, 10, False),
    (31.5, 27.6, None, None),
    (0.0, 5.0, 10, None),
])
def test_a_closed_week_is_on_its_trame_within_the_tolerance_either_way(planned, done,
                                                                       tolerance, held):
    assert plan_view._on_trame(planned, done, tolerance) is held
