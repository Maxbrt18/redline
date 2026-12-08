"""`redline cycle candidates`: the trames generated from the athlete's real state."""

from __future__ import annotations

import dataclasses
import datetime as dt
from types import SimpleNamespace

import pytest
import trajectory
from conftest import AGENT_CLI_DIR

from redline import cli
from redline.analysis import cycle_inputs, cycle_report, progression_runs
from redline.model import cycle_templates, iso_week
from redline.model.errors import InputError
from redline.model.progression import Dose
from redline.model.vocabulary import (
    CycleKind,
    DeadlineKind,
    DeadlineStatus,
    GeneralLevel,
    RacePriority,
    RaceState,
)

TODAY = iso_week.monday(trajectory.FIRST_WEEK) - dt.timedelta(days=1)
TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)


class Store(trajectory.Store):
    def __init__(self, *others, habits=(), calibrations=()):
        super().__init__(trajectory.HALF, trajectory.RACE_ON, others)
        self.habit_rows, self.calibrations = list(habits), list(calibrations)
        self.settings: list[dict] = []

    def habits(self, on=None, until=None):
        return self.habit_rows

    def week_settings(self):
        return self.settings

    def calibration_rows(self):
        return self.calibrations


def store(*others, weeks=((30, 14), (34, 15), (28, 12), (32, 14)), **kwargs):
    found = Store(*others, **kwargs)
    for back, (km, long_km) in enumerate(reversed(weeks), start=1):
        trajectory.run_week(found, iso_week.shift(trajectory.FIRST_WEEK, -back), km, long_km)
    return found


@pytest.fixture(autouse=True)
def no_lineages(monkeypatch):
    monkeypatch.setattr(progression_runs, "proposals", lambda store, book, today: [])


def _habit(weekday, kind="as_planned", minutes=None, run_too=None):
    return {"id": f"h{weekday}", "weekday": weekday, "starts_on": dt.date(2030, 1, 1),
            "ends_on": None, "kind": kind, "minutes": minutes, "run_too": run_too}


def test_the_inputs_read_the_closed_weeks_and_the_volume_held():
    found = cycle_inputs.inputs(store(), TEMPLATES, TODAY)
    assert found.origin == trajectory.FIRST_WEEK, "a cycle starts the week after today"
    assert found.start_km == pytest.approx((30 + 34 + 28) / 3, abs=0.1), \
        "today's week is not closed yet"
    assert found.held_km == 34 and found.start_long_km == 15
    assert found.easy_pace_s == trajectory.PACE_S
    assert found.calibrated is False and found.minutes_per_week is None


def test_a_start_under_the_floor_is_raised_to_it():
    found = cycle_inputs.inputs(store(weeks=((60, 20), (10, 5), (10, 5), (10, 5))), TEMPLATES,
                                TODAY)
    assert found.start_km == 30, "half of the 60 km held"


def test_the_start_reads_as_many_closed_weeks_as_the_rulebook_declares(monkeypatch):
    real = cycle_inputs.rulebook.current()
    book = dataclasses.replace(real, parameters=dataclasses.replace(real.parameters,
                                                                    cycle_start_weeks=2))
    monkeypatch.setattr(cycle_inputs.rulebook, "current", lambda: book)
    found = cycle_inputs.inputs(store(), TEMPLATES, TODAY)
    assert found.start_km == pytest.approx((34 + 28) / 2, abs=0.1), "the two weeks before"


#: The week of the race run before today: the middle one of the closed weeks the start reads.
RACED = iso_week.shift(trajectory.FIRST_WEEK, -3)


def _race(priority=RacePriority.B):
    """A race run in `RACED`."""
    return {"deadline_key": "tune-up", "kind": DeadlineKind.RACE,
            "status": DeadlineStatus.DONE, "priority": priority,
            "race_state": RaceState.RUN, "due_on": iso_week.monday(RACED),
            "item": "10 km", "context": {"distance_km": 10.0, "terrain": "road"},
            "fact_owner": "athlete/goals.md", "blocks": None, "completed_on": None,
            "starts_on": None, "ends_on": None, "athlete_label": "10 km"}


def _race_week_store(planned_low=frozenset(), planned_km=None):
    """The closed weeks of `store()`, a B race run in the middle one, the weeks `planned_low`
    a cycle planned low, today's week planned at `planned_km` by the cycle holding it."""
    current = iso_week.of(TODAY)
    found = store(_race())
    week = SimpleNamespace(volume_km=planned_km)
    holding = SimpleNamespace(week=lambda label: week if label == current else None)
    found.planned_low_weeks = lambda: set(planned_low)
    found.cycle_for_week = lambda label: holding if planned_km is not None else None
    return found


def test_the_week_of_a_b_race_is_left_out_of_the_start():
    found = cycle_inputs.inputs(_race_week_store(), TEMPLATES, TODAY)
    assert found.start_km == pytest.approx((30 + 28) / 2, abs=0.1), "the race distorts its week"


def test_a_start_whose_closed_weeks_are_all_low_reads_the_last_week_that_is_not():
    low = {iso_week.shift(trajectory.FIRST_WEEK, -back) for back in (2, 4)}
    found = cycle_inputs.inputs(_race_week_store(low, planned_km=43.5), TEMPLATES, TODAY)
    assert found.start_km == 43.5, "today's week as its cycle plans it, never a mean of lows"
    found = cycle_inputs.inputs(_race_week_store(low), TEMPLATES, TODAY)
    assert found.start_km == 17, "no week before them run: the floor, half of the 34 km held"


#: Four training weeks, the race week, a week of rest, today's week.
RETURNING = ((48, 15), (50, 15), (52, 16), (54, 16), (40, 20), (10, 5), (20, 8))


def test_a_cycle_after_a_recent_race_climbs_back_to_the_training_weeks_before_it():
    found = cycle_inputs.inputs(store(_race(), weeks=RETURNING), TEMPLATES, TODAY)
    assert found.start_km == pytest.approx((10 + 54) / 2, abs=0.1), "where the athlete stands"
    assert found.return_km == 52, "the three training weeks before the race"
    lowered = store(_race(), weeks=RETURNING)
    lowered.planned_low_weeks = lambda: {iso_week.shift(RACED, -2)}
    assert cycle_inputs.inputs(lowered, TEMPLATES, TODAY).return_km == \
        pytest.approx((54 + 50 + 48) / 3, abs=0.1), "a week a cycle planned low is left out"


def test_no_level_to_climb_back_to_after_a_c_race_an_old_race_or_a_lower_one(monkeypatch):
    def back(found):
        return cycle_inputs.inputs(found, TEMPLATES, TODAY).return_km

    assert back(store(weeks=RETURNING)) is None, "no race"
    assert back(store(_race(RacePriority.C), weeks=RETURNING)) is None, "a race run for itself"
    lower = ((20, 8), (22, 8), (24, 8), (24, 8), (40, 20), (30, 10), (20, 8))
    assert back(store(_race(), weeks=lower)) is None, "the weeks before it under the start"
    real = cycle_inputs.rulebook.current()
    for weeks in (2, None):
        book = dataclasses.replace(real, parameters=dataclasses.replace(
            real.parameters, cycle_return_weeks=weeks))
        monkeypatch.setattr(cycle_inputs.rulebook, "current", lambda book=book: book)
        assert back(store(_race(), weeks=RETURNING)) is None, f"window of {weeks} weeks"


def test_the_habits_give_the_days_a_week_left_open_to_a_run():
    assert cycle_inputs.inputs(store(), TEMPLATES, TODAY).runs_per_week == 7
    week = [_habit(1, "off"), _habit(3, "other_sport"), _habit(5, "other_sport", run_too=True),
            _habit(6, "easy", minutes=50)]
    assert cycle_inputs.inputs(store(habits=week), TEMPLATES, TODAY).runs_per_week == 5



def test_the_runs_a_week_declared_shape_the_trame_never_above_the_days_open():
    week = [_habit(1, "off"), _habit(3, "off")]
    declared = store(habits=week)
    declared.settings = [{"starts_on": TODAY, "runs_per_week": 4, "long_run_weekdays": None}]
    found = cycle_inputs.inputs(declared, TEMPLATES, TODAY)
    assert (found.runs_per_week, found.days_open, found.runs()) == (4, 5, 4)
    declared.settings = [{"starts_on": TODAY, "runs_per_week": 7, "long_run_weekdays": None}]
    above = cycle_inputs.inputs(declared, TEMPLATES, TODAY)
    assert (above.runs_per_week, above.days_open, above.runs()) == (7, 5, 5)


def test_the_habits_give_the_minutes_left_for_running_when_every_day_states_them():
    week = [_habit(1, "off"), _habit(2, minutes=45), _habit(3, "other_sport"),
            _habit(4, minutes=60), _habit(5, "off"), _habit(6, "easy", minutes=50),
            _habit(7, minutes=90)]
    assert cycle_inputs.inputs(store(habits=week), TEMPLATES, TODAY).minutes_per_week == 245
    open_day = [*week[:6], _habit(7)]
    assert cycle_inputs.inputs(store(habits=open_day), TEMPLATES, TODAY).minutes_per_week is None


def test_a_lineage_gives_its_level_to_the_intent_it_follows(monkeypatch):
    class Proposal:
        lineage, ceiling, dose = "threshold-level", Dose.of(level=4), None

    class Lineage:
        intent = "threshold"

    class Progression:
        def of(self, slug):
            return Lineage() if slug == "threshold-level" else None

    book = dataclasses.replace(cycle_inputs.rulebook.current(), progression=Progression())
    monkeypatch.setattr(cycle_inputs.rulebook, "current", lambda: book)
    monkeypatch.setattr(progression_runs, "proposals", lambda store, book, today: [Proposal()])
    found = cycle_inputs.inputs(store(), TEMPLATES, TODAY)
    assert found.lineage("threshold") == 4


def test_the_goal_s_candidates_come_by_default_with_their_risks_and_weeks():
    lines = cycle_report.candidates(store(), TODAY, None, None)
    assert lines[0].startswith("Préparation « half-road » à partir de la semaine")
    assert "  Aucune calibration : les allures attendent un test." in lines
    assert [line.split("»")[0] for line in lines if line.startswith("Candidat")] == [
        "Candidat « cautious ", "Candidat « balanced ", "Candidat « specific "]
    assert any("test 1 200 m puis 3 600 m à fond" in line for line in lines)
    assert any("(allure à calibrer)" in line for line in lines)


def test_without_an_active_goal_the_general_preparation_comes_at_the_default_level():
    lines = cycle_report.candidates(store(), trajectory.RACE_ON + dt.timedelta(days=1), None,
                                    None)
    assert lines[0].startswith("Préparation générale « maintenir »")
    lines = cycle_report.candidates(store(), TODAY, CycleKind.GENERAL, GeneralLevel.PROGRESS)
    assert lines[0].startswith("Préparation générale « progresser »")


def test_a_recovery_follows_the_last_race_run_and_a_rebuild_needs_none():
    with pytest.raises(InputError, match="la récupération suit une course"):
        cycle_report.candidates(store(), TODAY, CycleKind.RECOVERY, None)
    ran = {"deadline_key": "ten", "kind": "race", "priority": "b",
           "race_state": RaceState.RUN, "status": "done", "due_on": dt.date(2030, 11, 10),
           "item": "Ten", "context": {"distance_km": 10},
           "fact_owner": "athlete/goals.md", "athlete_label": "Ten"}
    lines = cycle_report.candidates(store(ran), TODAY, CycleKind.RECOVERY, None)
    assert lines[0].startswith("Récupération « recovery-10 »"), \
        "the race's effort distance, read from a distance said without its terrain"
    weeks = [line for line in lines if line.startswith("  2030-W")]
    assert weeks and all(", footings " in line and "SL" not in line for line in weeks), \
        "a recovery week has easy runs, no long run"
    lines = cycle_report.candidates(store(), TODAY, CycleKind.REBUILD, None)
    assert lines[0].startswith("Reprise « rebuild »")


def test_the_command_is_listed_for_the_coach():
    assert "cycle" in cli.COMMANDS
    assert "cycle" in (AGENT_CLI_DIR / "agent-cli-tools.txt").read_text().splitlines()
