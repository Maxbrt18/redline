"""The cycles to come, as the engine writes them ahead: the transitions of a cycle's last day
to the horizon, the goal's preparation at its fixed candidate, each cycle generated from
the inputs it would read when it opens."""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

import pytest
from conftest import VAULT_ROOT

from redline.analysis import cycle_inputs, ledger, plan_horizon
from redline.model import cycle_templates, iso_week, session_types
from redline.model import plan_generator as generator
from redline.model import race as race_model
from redline.model.cycles import CycleVersion
from redline.model.vocabulary import CycleCause, CycleKind, CycleVersionState, GeneralLevel

TEMPLATES = cycle_templates.load(VAULT_ROOT)
CATALOGUE = session_types.load(VAULT_ROOT)
#: A Wednesday of 2030-W12.
TODAY = dt.date(2030, 3, 20)
HALF = TEMPLATES.preparation_for(21.1, "road")
#: The projection itself: the chain's tests replace it.
PROJECTED = cycle_inputs.projected


def _inputs(origin: str) -> generator.Inputs:
    return generator.Inputs(origin, 40, 14, 50, 10, 10)


def _version(trame: generator.Trame, level: GeneralLevel | None = None) -> CycleVersion:
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, trame,
                        CycleCause.TRANSITION, level=level)


def _recovery(origin: str = "2030-W12") -> CycleVersion:
    return _version(generator.recovery(TEMPLATES.recovery_after(21.1), _inputs(origin)))


def _general(origin: str) -> CycleVersion:
    return _version(generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN),
                                      _inputs(origin), CATALOGUE), GeneralLevel.MAINTAIN)


class _Races:
    def __init__(self, on: dt.date | None) -> None:
        self.on = on

    def deadline_rows(self) -> list[dict]:
        if self.on is None:
            return []
        return [{"deadline_key": "half", "kind": "race", "priority": "a",
                 "race_state": "active", "status": "open", "due_on": self.on,
                 "item": "Semi", "context": {"distance_km": 21.1, "terrain": "road"}}]


def _goal(on: dt.date | None) -> race_model.Race | None:
    return race_model.active_goal(_Races(on))


def _race_for(start: str) -> dt.date:
    """The race day, a Sunday, whose balanced candidate opens its window in `start`."""
    sample = dt.date(2031, 6, 1)
    opens = generator.candidate_starts(HALF, sample)[plan_horizon.CANDIDATE]
    span = (iso_week.monday(iso_week.of(sample)) - iso_week.monday(opens)).days // 7
    return iso_week.monday(iso_week.shift(start, span)) + dt.timedelta(days=6)


@pytest.fixture(autouse=True)
def opening(monkeypatch):
    """Each cycle opens on the same inputs, at its own origin: the chain alone is read."""
    monkeypatch.setattr(plan_horizon.cycle_inputs, "projected",
                        lambda _store, _templates, _today, _planned, origin: _inputs(origin))


def _labels(found) -> list[tuple[str, str, str]]:
    return [(str(item.trame.kind), item.trame.weeks[0].label, item.trame.weeks[-1].label)
            for item in found]


def _chain(active, goal=None):
    return plan_horizon.chain(None, TEMPLATES, CATALOGUE, TODAY, active, goal)


def test_without_a_goal_the_general_blocks_follow_a_recovery_to_the_horizon():
    active = _recovery()
    found = _chain(active)
    after = iso_week.shift(active.last_week, 1)
    assert _labels(found)[0][:2] == ("general", after)
    assert iso_week.shift(found[-1].trame.weeks[0].label, -1) <= iso_week.shift(
        "2030-W12", plan_horizon.HORIZON_WEEKS)
    assert found[-1].trame.weeks[-1].label >= iso_week.shift("2030-W12",
                                                             plan_horizon.HORIZON_WEEKS)
    assert [item.cause for item in found] == [CycleCause.TRANSITION] + [
        CycleCause.BLOCK_END] * (len(found) - 1)
    assert {item.level for item in found} == {TEMPLATES.default_level}


def test_the_goal_s_preparation_opens_at_its_window_and_the_general_block_ends_before():
    active = _recovery()
    start = iso_week.shift(active.last_week, 3)
    race = _race_for(start)
    found = _chain(active, _goal(race))
    *general, preparation = found
    assert [item.trame.kind for item in general] == [CycleKind.GENERAL]
    assert general[0].trame.weeks[-1].label == iso_week.shift(start, -1)
    assert all(key.week < start for key in general[0].trame.keys)
    assert preparation.trame.kind == CycleKind.PREPARATION
    assert preparation.trame.candidate == plan_horizon.CANDIDATE
    assert (preparation.trame.weeks[0].label, preparation.trame.weeks[-1].label) == (
        start, iso_week.of(race))
    assert (preparation.cause, preparation.race_key) == (CycleCause.CREATE, "half")


def test_a_window_open_before_a_recovery_ends_waits_for_it():
    active = _recovery()
    found = _chain(active, _goal(_race_for("2030-W10")))
    assert _labels(found) == [("preparation", iso_week.shift(active.last_week, 1),
                               iso_week.of(_race_for("2030-W10")))]


def test_a_general_block_gives_way_to_the_preparation_from_the_week_after_today():
    found = _chain(_general("2030-W11"), _goal(_race_for("2030-W10")))
    assert _labels(found)[0][:2] == ("preparation", "2030-W13")


def test_nothing_is_forecast_after_a_preparation_nor_without_a_cycle():
    trame = generator.candidates(HALF, generator.Goal(_race_for("2030-W12"), 21.1, "road"),
                                 _inputs("2030-W12"), CATALOGUE)[0]
    assert _chain(_version(trame)) == []
    assert _chain(None) == []


def test_no_preparation_is_forecast_without_a_week_before_its_race():
    active = _recovery()
    race = iso_week.monday(active.last_week) + dt.timedelta(days=6)
    assert _chain(active, _goal(race)) == [], "the race is run in the recovery's last week"


def test_the_forecast_is_written_anew_when_what_it_follows_moves():
    active, other = _recovery(), _recovery()
    goal = _goal(dt.date(2030, 9, 1))
    first = plan_horizon.anchor(active, None, goal)
    assert first == plan_horizon.anchor(active, None, _goal(dt.date(2030, 9, 1)))
    assert first != plan_horizon.anchor(other, None, goal)
    assert first != plan_horizon.anchor(active, other, goal)
    assert first != plan_horizon.anchor(active, None, _goal(dt.date(2030, 9, 8)))
    assert first != plan_horizon.anchor(active, None, None)


class _Ledger:
    """What the projected inputs read besides the ledger: no week planned low before, no
    race, no habit, no declared week."""

    def planned_low_weeks(self) -> set[str]:
        return set()

    def deadline_rows(self) -> list[dict]:
        return []

    def habits(self, _first, _last) -> list:
        return []

    def week_settings(self) -> list:
        return []


def test_a_cycle_opening_later_reads_the_weeks_between_at_their_planned_volume(monkeypatch):
    rows = [ledger.Row(iso_week.monday(iso_week.shift("2030-W12", -offset)), "easy", km=40.0)
            for offset in range(1, 12)]
    monkeypatch.setattr(cycle_inputs.ledger, "parse_ledger", lambda _store: rows)
    monkeypatch.setattr(cycle_inputs, "inputs",
                        lambda _store, _templates, _today: _inputs("2030-W13"))
    planned = [dataclasses.replace(week, volume_km=60.0, long_run_km=20.0)
               for week in _general("2030-W12").trame.weeks]
    origin = iso_week.shift(planned[-1].label, 1)
    found = PROJECTED(_Ledger(), TEMPLATES, TODAY, planned, origin)
    assert found.origin == origin
    assert found.start_km == 60.0 and found.held_km == 60.0, "the weeks ahead as planned"
    assert found.start_long_km == 20.0
    low = [dataclasses.replace(week, deload=True) for week in planned]
    floor = 60.0 * TEMPLATES.rebuild.floor_pct / 100
    shown = PROJECTED(_Ledger(), TEMPLATES, TODAY, low, origin)
    assert floor < 40.0 and shown.start_km == 40.0, (
        "the weeks planned low are left out of the start, never averaged: the last week "
        "before them as run")


class _Raced(_Ledger):
    """A B race run in 2030-W10."""

    def deadline_rows(self) -> list[dict]:
        return [{"deadline_key": "tune-up", "kind": "race", "priority": "b",
                 "race_state": "run", "status": "done", "due_on": iso_week.monday("2030-W10"),
                 "item": "10 km", "context": {"distance_km": 10.0, "terrain": "road"}}]


def test_a_cycle_opening_after_a_recent_race_reads_the_level_to_climb_back_to(monkeypatch):
    rows = [ledger.Row(iso_week.monday(iso_week.shift("2030-W10", -offset)), "easy", km=50.0)
            for offset in range(1, 8)]
    rows += [ledger.Row(iso_week.monday("2030-W10"), "easy", km=30.0),
             ledger.Row(iso_week.monday("2030-W11"), "easy", km=10.0)]
    monkeypatch.setattr(cycle_inputs.ledger, "parse_ledger", lambda _store: rows)
    monkeypatch.setattr(cycle_inputs, "inputs",
                        lambda _store, _templates, _today: _inputs("2030-W13"))
    planned = [dataclasses.replace(week, volume_km=25.0)
               for week in _general("2030-W12").trame.weeks]
    origin = iso_week.shift(planned[-1].label, 1)
    found = PROJECTED(_Raced(), TEMPLATES, TODAY, planned, origin)
    assert found.start_km == 25.0, "the weeks between at their planned volume"
    assert found.return_km == 50.0, "the training weeks before the race, as run"
    assert PROJECTED(_Ledger(), TEMPLATES, TODAY, planned, origin).return_km is None


def test_a_cycle_opening_next_week_reads_what_the_planner_reads_on_this_week_s_last_day(
        monkeypatch):
    rows = [ledger.Row(iso_week.monday(iso_week.shift("2030-W12", -offset)), "easy",
                       km=20.0 + 5 * offset) for offset in range(1, 30)]
    monkeypatch.setattr(cycle_inputs.ledger, "parse_ledger", lambda _store: rows)
    monkeypatch.setattr(cycle_inputs, "inputs",
                        lambda _store, _templates, _today: _inputs("2030-W13"))
    planned = [dataclasses.replace(week, volume_km=10.0)
               for week in _recovery("2030-W12").trame.weeks[:1]]
    sunday = iso_week.monday("2030-W12") + dt.timedelta(days=6)
    found = PROJECTED(_Ledger(), TEMPLATES, TODAY, planned, "2030-W13")
    read = cycle_inputs.standing(_Ledger(), TEMPLATES, sunday, set())
    assert read.start_km is not None
    assert found.start_km == round(max(read.start_km, read.floor_km), 1), (
        "the week in progress is not closed yet")
