"""The horizon the app shows: the cycle in force, the cycles the planner forecasts after it,
each week as sure as it is, a week to come opened on the engine's draft, and what a cycle
opened in place of its forecast changes against it."""

from __future__ import annotations

import datetime as dt
import os

import pytest
from conftest import CATALOGUE, reset_database

from redline.model import cycle_templates
from redline.model import plan_generator as generator
from redline.model.cycles import Forecast
from redline.model.vocabulary import CycleCause, GeneralLevel
from redline.service import plan_view
from redline.storage import Database, OperationalStore

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")
TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
#: A Wednesday of 2030-W12.
TODAY = dt.date(2030, 3, 20)
NOW = dt.datetime(2030, 3, 20, 12, tzinfo=dt.UTC)


@pytest.fixture
def store():
    reset_database()
    database = Database(URL, application_name="pytest")
    yield OperationalStore(database)
    database.dispose()


def _general(origin: str, start: float = 40) -> generator.Trame:
    return generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN),
                             generator.Inputs(origin, start, 14, 50, 10, 10), CATALOGUE)


def _apply(store, trame, cause):
    with store.database.transaction() as connection:
        return store.apply_transition_in(connection, trame, cause,
                                         level=GeneralLevel.MAINTAIN, actor="test")


def _forecast(store, *trames):
    with store.database.transaction() as connection:
        return store.forecast_cycles_in(
            connection, [Forecast(trame, CycleCause.BLOCK_END, GeneralLevel.MAINTAIN)
                         for trame in trames], "a", actor="test")


def test_the_horizon_follows_the_cycle_in_force_each_week_as_sure_as_it_is(store):
    _apply(store, _general("2030-W12"), CycleCause.MIGRATION)
    _forecast(store, _general("2030-W16"), _general("2030-W20"))
    shown = plan_view.view(store, TODAY, NOW)
    assert {week["certainty"] for week in shown["cycle"]["weeks"]} == {"draft"}
    assert [cycle["weeks"][0]["week"] for cycle in shown["horizon"]] == [
        "2030-W16", "2030-W20"]
    assert {week["certainty"] for cycle in shown["horizon"] for week in cycle["weeks"]} == {
        "forecast"}
    assert not any(week["written"] for cycle in shown["horizon"] for week in cycle["weeks"])
    assert shown["changes"] == [] and shown["goal"] is None


def test_a_week_to_come_opens_on_the_draft_of_the_version_that_holds_it(store):
    _apply(store, _general("2030-W12"), CycleCause.MIGRATION)
    _forecast(store, _general("2030-W16"))
    found = plan_view.outlook(store, "2030-W17", TODAY, NOW)
    assert found is not None
    outlook, drafted = found
    assert outlook == {"certainty": "forecast", "kind": "general", "level": "maintain",
                       "phase": "general", "deload": False, "opens_on": "2030-04-15"}
    assert drafted["sessions"] and {session["date"][:7] for session in drafted["sessions"]} == {
        "2030-04"}
    draft, _ = plan_view.outlook(store, "2030-W13", TODAY, NOW)
    assert (draft["certainty"], draft["opens_on"]) == ("draft", None)
    assert plan_view.outlook(store, "2030-W30", TODAY, NOW) is None, "held by no version"


def test_a_cycle_opened_in_place_of_its_forecast_shows_what_changed_in_its_first_week(store):
    _apply(store, _general("2030-W12"), CycleCause.MIGRATION)
    _forecast(store, _general("2030-W16"))
    _apply(store, _general("2030-W16", start=30), CycleCause.BLOCK_END)
    first = dt.date(2030, 4, 16)
    changed = plan_view.view(store, first, NOW)["changes"]
    forecast = {week.label: week.volume_km for week in _general("2030-W16").weeks}
    assert changed and changed[0]["week"] == "2030-W16"
    assert changed[0]["volume_km_before"] == forecast["2030-W16"]
    assert changed[0]["volume_km"] < changed[0]["volume_km_before"]
    assert plan_view.view(store, first + dt.timedelta(days=7), NOW)["changes"] == []


def test_a_version_taken_to_start_later_opens_the_horizon_the_cycle_in_force_stops_on_it(store):
    _apply(store, _general("2030-W12"), CycleCause.MIGRATION)
    _forecast(store, _general("2030-W16"))
    _apply(store, _general("2030-W14", start=30), CycleCause.LEVEL_CHANGE)
    shown = plan_view.view(store, TODAY, NOW)
    assert [week["week"] for week in shown["cycle"]["weeks"]] == ["2030-W12", "2030-W13"]
    assert [cycle["weeks"][0]["week"] for cycle in shown["horizon"]] == ["2030-W14"]
    assert {week["certainty"] for week in shown["horizon"][0]["weeks"]} == {"draft"}
    later = plan_view.view(store, dt.date(2030, 4, 2), NOW)
    assert later["cycle"]["weeks"][0]["week"] == "2030-W14"


def test_a_written_week_shows_the_volume_its_program_targets(store):
    from test_weekly_plan import revision, session
    _apply(store, _general("2030-W12"), CycleCause.MIGRATION)
    store.append_plan_revision("2030-W13", revision(
        computed_at="2030-03-17T19:10:00+01:00", volume_target_km=21.5,
        sessions=[session("w13-mar-ef", date="2030-03-26")]))
    weeks = {week["week"]: week for week in plan_view.view(store, TODAY, NOW)["cycle"]["weeks"]}
    assert (weeks["2030-W13"]["volume_km"], weeks["2030-W13"]["written"]) == (21.5, True)
    trame = {week.label: week.volume_km for week in _general("2030-W12").weeks}
    assert weeks["2030-W14"]["volume_km"] == trame["2030-W14"], "unwritten: the trame's line"
