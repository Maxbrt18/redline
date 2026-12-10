"""What the Plan screen says of a week against its trame."""

from __future__ import annotations

import datetime as dt

import pytest
from conftest import CATALOGUE, TEST_VAULT

from redline.model import cycle_templates
from redline.model import plan_generator as generator
from redline.model.intensity import References
from redline.model.pacing import Pacing
from redline.model.vocabulary import PlanPhase
from redline.service import plan_view


@pytest.fixture(scope="module")
def half():
    """A half on the road prepared from W42: a test, then the specific block's hard slot,
    four race-pace sessions in blocks, and the taper's race pace, each week with its
    reminder."""
    templates = cycle_templates.load(TEST_VAULT)
    return generator.candidates(templates.preparation_for(21.1, "road"),
                                generator.Goal(dt.date(2026, 11, 26), 21.1),
                                generator.Inputs("2026-W42", 30, 12, 40, 10, 10),
                                CATALOGUE)[0]


@pytest.mark.parametrize(("week", "phase", "workout", "rank", "count"), [
    ("2026-W43", PlanPhase.SPECIFIC, "race-pace", 1, 4),
    ("2026-W46", PlanPhase.SPECIFIC, "race-pace", 4, 4),
    ("2026-W48", PlanPhase.TAPER, "race-pace", 2, 2),
])
def test_a_key_session_is_ranked_among_its_workout_in_its_phase(half, week, phase, workout,
                                                               rank, count):
    key, found, place, total = plan_view.key_place(half, week, 1)
    assert (key.workout, found, place, total) == (workout, phase, rank, count)


def test_a_session_whose_key_the_trame_lacks_has_no_place(half):
    assert plan_view.key_place(half, "2026-W43", 3) is None
    assert plan_view.key_place(half, "2027-W01", 1) is None


def test_a_key_session_shows_its_pace_with_the_effort_its_type_aims_at(half):
    pacing = Pacing(References(critical_speed_mps=4.0, goal_speed_mps=3.9),
                    cycle_templates.load(TEST_VAULT), CATALOGUE)
    key, *_ = plan_view.key_place(half, "2026-W43", 1)
    shown = plan_view._key(key, half, pacing)
    rendered = pacing.key(key, half)
    assert shown["pace_s"] == [round(rendered.pace_s.low, 1), round(rendered.pace_s.high, 1)]
    kind = CATALOGUE.named(key.session_type)
    assert shown["rpe"] == [kind.rpe.low, kind.rpe.high]
    reminder, *_ = plan_view.key_place(half, "2026-W43", 2)
    assert (plan_view._key(reminder, half, pacing)["pace_s"],
            plan_view._key(reminder, half, pacing)["rpe"]) == (None, None)


@pytest.mark.parametrize(("planned", "done", "tolerance", "held"), [
    (30.0, 29.4, 10, True),
    (31.5, 27.6, 10, False),
    (33.0, 36.3, 10, True),
    (33.0, 36.4, 10, False),
    (0.0, 5.0, 10, None),
])
def test_a_closed_week_is_on_its_trame_within_the_tolerance_either_way(planned, done,
                                                                       tolerance, held):
    assert plan_view._on_trame(planned, done, tolerance) is held


def test_a_key_session_served_in_blocks_shows_each_segment_at_its_pace(half):
    templates = cycle_templates.load(TEST_VAULT)
    pacing = Pacing(References(critical_speed_mps=4.0, first_threshold_mps=3.3,
                               goal_speed_mps=3.9), templates, CATALOGUE)
    key = next(key for key in half.keys if key.session_type == "fartlek-1-1")
    shown = plan_view._key(key, half, pacing)
    assert (shown["reps"], shown["rep_seconds"]) == (None, None)
    [block] = shown["blocks"]
    [segment] = block["segments"]
    assert block["repeat"] == key.size and segment["domain"] == "goal_pace"
    assert segment["seconds"] == 60 and segment["pace_s"] is not None
    assert segment["recovery"]["kind"] == "float" and segment["recovery"]["pace_s"] == [
        round(1000 / (3.3 * 0.95), 1), round(1000 / 3.3, 1)], "floated at the first threshold"
    dosed = next(key for key in half.keys if key.dose is not None and key.session_type)
    assert plan_view._key(dosed, half, pacing)["blocks"] is None


def test_a_week_shows_the_portion_its_long_run_ends_on(half):
    pacing = Pacing(References(critical_speed_mps=4.0, first_threshold_mps=3.3,
                               goal_speed_mps=3.9), cycle_templates.load(TEST_VAULT), CATALOGUE)
    shown = [plan_view._week(week, half, pacing, "2026-W42", {}, [], "draft") for week in half.weeks]
    worked = [week for week in shown if week["segment_km"] is not None]
    assert worked and all(week["segment_domain"] in ("goal_pace", "first_threshold")
                          for week in worked)
    assert all(week["segment_pace_s"] is not None for week in worked)
    assert all((week["segment_domain"], week["segment_rising"], week["segment_pace_s"]) ==
               (None, False, None) for week in shown if week["segment_km"] is None)


def test_the_race_week_expects_its_trame_volume_and_the_race(half):
    pacing = Pacing(References(critical_speed_mps=4.0), cycle_templates.load(TEST_VAULT),
                    CATALOGUE)
    race_week = half.weeks[-1]
    shown = plan_view._week(race_week, half, pacing, "2026-W42", {}, [], "draft", 21.1)
    assert shown["volume_km"] == round(race_week.volume_km + 21.1, 1)


def test_a_planned_session_in_blocks_reads_each_segment_at_the_pace_of_its_week(half):
    import types
    import uuid

    from redline.model import iso_week, session_types
    from redline.model.cycles import CycleVersion
    from redline.model.vocabulary import CycleCause, CycleVersionState
    from redline.service import notebook_board
    key = next(key for key in half.keys if key.blocks is not None)
    version = CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, half,
                           CycleCause.CREATE, None, None, None)
    keys = plan_view.SessionKeys(types.SimpleNamespace(cycle_for_week=lambda week: version))
    keys._pacing = Pacing(References(critical_speed_mps=4.0, goal_speed_mps=4.2),
                          cycle_templates.load(TEST_VAULT), CATALOGUE)
    session = {"date": iso_week.monday(key.week).isoformat(),
               "blocks": session_types.payload(key.blocks)}
    paced = " ".join(notebook_board._planned(session, keys.effort(session)))
    words = " ".join(notebook_board._planned(session))
    assert "/km" in paced and "/km" not in words, "the Plan screen's paces, not efforts"
    assert keys.effort({"date": session["date"]}) is None, "no blocks, nothing to pace"


def test_a_written_week_shows_its_key_sessions_as_the_program_runs_them(half):
    import dataclasses

    from redline.model import session_types
    key = next(key for key in half.keys if key.blocks is not None)
    week = half.week(key.week)
    pacing = Pacing(References(critical_speed_mps=4.0), cycle_templates.load(TEST_VAULT),
                    CATALOGUE)
    first = key.blocks[0]
    kept = session_types.payload((dataclasses.replace(first, repeat=first.repeat + 1),))
    revision = {"volume_target_km": 20.0, "sessions": [
        {"key_position": key.position, "status": "planned", "blocks": kept}]}
    shown = plan_view._week(week, half, pacing, "2026-W42", {key.week: revision}, [], "draft")
    [written] = [item for item in shown["keys"] if item["position"] == key.position]
    assert written["blocks"][0]["repeat"] == first.repeat + 1 and shown["volume_km"] == 20.0
    cancelled = {"sessions": [{**revision["sessions"][0], "status": "cancelled"}]}
    trame = plan_view._week(week, half, pacing, "2026-W42", {key.week: cancelled}, [], "draft")
    [held] = [item for item in trame["keys"] if item["position"] == key.position]
    assert held["blocks"][0]["repeat"] == first.repeat, "a cancelled session leaves the trame's"
