"""The notebook contract, from the service's side.

`redline.model.notebook_views` declares what crosses between Python and the iOS app. The real
routes answer with those shapes, and the payloads `tests/ios_contract.py` exports as the app's
fixtures are those shapes; `tests/test_ios_contract.py` holds the app's Swift models to the
same declarations.
"""

from __future__ import annotations

import datetime as dt
import os
from unittest.mock import MagicMock

import contract
import pytest
from conftest import CATALOGUE, TEST_VAULT, connect_device, reset_database
from notebook_payloads import SCREENS
from test_notebook_board import PARIS, Repo, ef, seed_week
from test_notebook_board import WEEK as SEEDED_WEEK
from test_session_detail import observation_of, seed_threshold, stream
from test_weekly_plan import revision
from writes import write

from redline.model import commands, instance, iso_week, ledger
from redline.model import notebook_views as views
from redline.model.activity import Activity
from redline.service import clock, notebook_web, race_plan, session_detail
from redline.service.notebook import NotebookService
from redline.service.web import create_app
from redline.storage import Database, OperationalStore
from redline.storage.notebook import NotebookStore

URL = os.environ.get("TEST_DATABASE_URL", "")
needs_database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")
SAM = instance.load(TEST_VAULT)
RACE_DAY = {"name": "TargetRace", "date": "2026-11-26", "days": 50}

UUID_SAMPLE = "0b5a1c2e-3d4f-4a6b-8c9d-0e1f2a3b4c5d"


# ------------------------------------------------------------ the checker
@pytest.mark.parametrize("field", ["pain:knee", *ledger.FEELINGS, *ledger.FUELLING_METRICS])
def test_the_answer_route_accepts_every_field_a_cell_ask_carries(field):
    assert notebook_web.ASK.fullmatch(f"cell:{UUID_SAMPLE}:{field}")


def test_a_declared_object_may_leave_its_optional_keys_out():
    assert contract.problems(views.Race, RACE_DAY) == []


@pytest.mark.parametrize(("change", "problem"), [
    ({"days": None}, "$.days: expected int, got None"),
    ({"days": True}, "$.days: expected int, got True"),
    ({"distance_km": "42"}, "$.distance_km: expected float, got '42'"),
    ({"rank": 3}, "$.rank: not in Race"),
])
def test_a_wrong_or_undeclared_value_is_named_by_its_path(change, problem):
    assert contract.problems(views.Race, RACE_DAY | change) == [problem]


def test_a_missing_key_is_named_by_its_path():
    assert contract.problems(views.Race, {"name": "x", "date": "2026-11-26"}) == ["$.days: missing"]


def test_a_tagged_union_reports_its_closest_shape():
    ask = {"id": "daily:2026-10-07", "type": "daily", "date": "2026-10-07"}
    assert contract.problems(views.Ask, ask) == ["$.fields: missing"]


# ------------------------------------------------------------ the app's fixtures
@pytest.mark.parametrize(("shape", "payload"), SCREENS.values(), ids=SCREENS.keys())
def test_an_app_fixture_is_what_the_service_serves(shape, payload):
    assert contract.problems(shape, payload) == []


# ------------------------------------------------------------ the routes
@pytest.fixture
def store():
    reset_database()
    database = Database(URL, application_name="pytest")
    yield OperationalStore(database)
    database.dispose()


@pytest.fixture
def connect(store, make_config, monkeypatch):
    """A connected client of the real routes, at a given moment of the seeded weeks."""
    def at(moment: dt.datetime):
        monkeypatch.setattr(clock, "now", lambda: moment)
        monkeypatch.setattr(clock, "today", lambda: moment.date())
        config = make_config()
        archive = NotebookStore(store.database)
        service = NotebookService(archive, Repo(store), MagicMock(), TEST_VAULT,
                                  "https://coach.test", operational=store, instance=SAM)
        client = create_app(config, MagicMock(), MagicMock(), notebook=service).test_client()
        connect_device(client, archive.issue(config.allowed_psid))
        return client, archive, config.allowed_psid
    return at


def served(client, path: str):
    response = client.get("/notebook-api/" + path)
    assert response.status_code == 200, response.text
    return response.json


def seed_race_tab(store):
    write(store, commands.DEADLINE_UPSERT, {
        "deadline_key": "race-targetrace-2026", "due_on": dt.date(2026, 11, 26),
        "item": "TargetRace 45 km", "fact_owner": "coaching/race.md", "status": "scheduled",
        "kind": "race", "priority": "a", "race_state": "active", "athlete_label": "TargetRace",
        "context": {"start_time": "09:00", "distance_km": 42.2, "elevation_gain_m": 900,
                    "elevation_loss_m": 900, "elevation_approximate": True, "target": "<4 h 30"}})
    write(store, commands.DEADLINE_UPSERT, {
        "deadline_key": "frontale", "due_on": dt.date(2026, 10, 14), "item": "Frontale",
        "fact_owner": "coaching/race.md", "status": "todo", "athlete_label": "Frontale"})
    write(store, commands.CAPABILITY_EVALUATE, {
        "capability_number": 5, "slug": "cap5-knee", "need": "Genou intact", "score": 3,
        "scale": 5, "status": "amber", "evaluated_on": dt.date(2026, 10, 4)})


def seed_neighbour_weeks(store):
    store.append_plan_revision("2026-W40", revision(
        sessions=[ef("w40-mar-ef", "2026-09-29")], computed_at="2026-09-27T20:00:00+02:00",
        volume_target_km=40.0))
    store.add_observation({
        "occurred_on": dt.date(2026, 9, 29), "kind": "easy", "idempotency_key": "manual:w40",
        "measurements": {"distance_km": {"state": "known", "value": 9.5}}})
    # The week after rises above the current one: a load increase, so it uses a challenged
    # increase prediction, as the coach's would.
    write(store, commands.PREDICTION_UPSERT, {
        "prediction_key": "w42-hausse", "domain": "charge", "direction": "increase",
        "statement": "44 km restent assimilables", "probability": .7,
        "due_on": dt.date(2026, 10, 18)})
    write(store, commands.PREDICTION_UPSERT, {"prediction_key": "w42-hausse",
                                              "operation": "challenge",
                                              "challenge": "La semaine en cours est incomplète."})
    store.append_plan_revision("2026-W42", revision(
        sessions=[ef("w42-mar-ef", "2026-10-13")], computed_at="2026-10-11T20:00:00+02:00",
        volume_target_km=44.0))


def seed_strength_report(store):
    assert store.accept_strength_report({
        "session_key": "w41-renfo", "performed_on": dt.date(2026, 10, 6), "workout": "a",
        "duration_minutes": 30, "note": "", "exercises": [],
        "pains": {"knee": {"before": 1, "after": 0.5}},
        "message_id": "strength:w41-renfo", "psid": "4242", "message": "x"},
        max_per_day=8) == "accepted"


def seed_walk(store):
    store.add_observation({
        "occurred_on": dt.date(2026, 10, 7), "kind": "hike", "idempotency_key": "manual:walk",
        "measurements": {"distance_km": {"state": "known", "value": 3.1}}})


def seed_archives(archive, psid):
    def entry(slot, kind, period, day):
        return {"slot": slot, "kind": kind, "title": slot, "period": period, "origin": "recovered",
                "occurred_on": day, "body": ""}
    archive.save_many(psid, "contract:archives", [
        entry("review", "weekly", SEEDED_WEEK, dt.date(2026, 10, 11)),
        entry("august", "monthly", "2026-09", dt.date(2026, 10, 1)),
        entry("strength", "strength", "2026-10-06", dt.date(2026, 10, 6))])


@needs_database
def test_the_screens_serve_their_declared_shapes(store, connect):
    seed_week(store)
    seed_race_tab(store)
    seed_neighbour_weeks(store)
    seed_strength_report(store)
    seed_walk(store)
    client, archive, psid = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    seed_archives(archive, psid)
    assert contract.problems(views.TodayView, served(client, "today")) == []
    assert contract.problems(views.WeekView, served(client, f"week/{SEEDED_WEEK}")) == []
    assert contract.problems(views.WeeksView, served(client, "weeks")) == []
    assert contract.problems(views.InjuryView, served(client, "injury")) == []
    assert contract.problems(views.RaceView, served(client, "race")) == []
    entries = served(client, "entries")
    assert contract.problems(views.EntriesView, entries) == []
    for entry in entries["entries"]:
        assert contract.problems(views.EntryView, served(client, f"entries/{entry['id']}")) == []


@needs_database
def test_a_race_without_a_route_has_no_plan_and_a_route_being_measured_says_so(
        store, connect, monkeypatch):
    seed_week(store)
    seed_race_tab(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    assert served(client, "race")["plan"] is None
    response = client.get("/notebook-api/race-plan")
    assert response.status_code == 404 and "parcours" in response.json["error"]

    def measuring(self):
        raise race_plan.Pending
    monkeypatch.setattr(NotebookService, "race_plan", measuring)
    response = client.get("/notebook-api/race-plan")
    assert response.status_code == 503 and "réessaie" in response.json["error"]


@needs_database
def test_today_serves_a_ready_strength_session_as_declared(store, connect):
    seed_week(store)
    client, _, _ = connect(dt.datetime(2026, 10, 6, 8, 0, tzinfo=PARIS))
    today = served(client, "today")
    assert today["strength"]["status"] == "ready"
    assert contract.problems(views.TodayView, today) == []


def seed_easy_run(store, activity_id, session_id, day):
    store.ingest_strava_activity(Activity(
        id=activity_id, sport="Run", name="EF", start_local=f"{day}T10:00:00", distance_m=9000.0,
        moving_s=3000, elevation_gain_m=120.0, hr_avg_bpm=150.0, hr_max_bpm=165.0,
        cadence_spm=82.0, gear_id="g-shoe"))
    if observation_of(store, activity_id) is None:
        write(store, commands.SESSION_MATCH, {"session_key": f"2026-W43:{session_id}", "strava_activity_id": activity_id})
    observation_id = observation_of(store, activity_id)
    store.store_strava_detail(activity_id, weather={
        "temp": 18.0, "feels_like": 17.0, "humidity": 60, "wind": 9.0, "wbgt": 15.0,
        "weather_code": 2}, streams=stream(seconds=2400, stop_at=600, stop_s=90, climb=0.05))
    return observation_id


@needs_database
def test_a_quality_session_detail_serves_its_declared_shape(store, connect):
    observation_id = seed_threshold(store)
    store.store_strava_detail(store.strava_detail(observation_id)["activity_id"],
                              streams=stream(seconds=900, hr=170), weather={"temp": 18.0})
    client, _, _ = connect(dt.datetime(2026, 10, 26, 20, 0, tzinfo=PARIS))
    view = served(client, f"session/{observation_id}")
    assert view["reps"] and view["phases"] and view["ask"]
    assert contract.problems(views.SessionView, view) == []


@needs_database
def test_an_easy_session_detail_serves_its_declared_shape(store, connect, monkeypatch):
    write(store, commands.GEAR_UPSERT, {"gear_id": "g-shoe", "name": "Trail Shoe 3", "role": "trail",
                       "retire_at_km": 650, "status": "active"})
    store.append_plan_revision("2026-W43", revision(
        sessions=[ef("w43-lun-ef", "2026-10-19"), ef("w43-mar-ef", "2026-10-20")],
        computed_at="2026-10-18T20:00:00+02:00", volume_target_km=30.0))
    seed_easy_run(store, 90000000031, "w43-lun-ef", "2026-10-19")
    observation_id = seed_easy_run(store, 90000000032, "w43-mar-ef", "2026-10-20")
    monkeypatch.setattr(session_detail, "fetch_streams", lambda _: pytest.fail("fetched"))
    client, _, _ = connect(dt.datetime(2026, 10, 21, 20, 0, tzinfo=PARIS))
    view = served(client, f"session/{observation_id}")
    assert view["km"] and view["drift"] and view["stops"] and view["series"]
    assert view["previous"] and view["gear"] and view["weather"]
    assert contract.problems(views.SessionView, view) == []


@needs_database
def test_the_reorganise_routes_compute_then_write_the_next_revision(outside_the_cycle,
                                                                    store, connect):
    seed_week(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    days = [{"date": "2026-10-09", "kind": "off"}]
    shown = client.post("/notebook-api/reorganize", json={"week": SEEDED_WEEK, "days": days})
    assert shown.status_code == 200, shown.text
    assert contract.problems(views.ReorganizeView, shown.json) == []
    assert shown.json["variants"] and shown.json["blocked"] is None
    stale = client.post("/notebook-api/reorganize/take", json={
        "week": SEEDED_WEEK, "days": days, "revision": 9, "choice": 0})
    assert stale.status_code == 409
    taken = client.post("/notebook-api/reorganize/take", json={
        "week": SEEDED_WEEK, "days": days, "revision": shown.json["revision"], "choice": 0})
    assert taken.status_code == 200, taken.text
    assert taken.json == {"status": "ok", "revision": shown.json["revision"] + 1}
    latest = store.load_plan(SEEDED_WEEK)["revisions"][-1]
    assert all(session["date"] != "2026-10-09" for session in latest["sessions"]
               if session["status"] != "cancelled" and session["workout"] != "rest")


@needs_database
@pytest.mark.parametrize("body", [
    {"week": "2026-W41"}, {"week": "nope", "days": []},
    {"week": "2026-W41", "days": [{"date": "2026-10-09", "kind": "never"}]},
])
def test_the_reorganise_route_refuses_what_it_cannot_read(store, connect, body):
    seed_week(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    assert client.post("/notebook-api/reorganize", json=body).status_code == 400


@needs_database
def test_the_habit_and_day_routes_keep_what_the_athlete_states(store, connect):
    seed_week(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    habit = {"weekday": 6, "kind": "with_others", "minutes": 60, "pace": "easy",
             "required": False}
    assert client.post("/notebook-api/habits", json=habit).status_code == 200
    assert client.post("/notebook-api/habits", json={"weekday": 6, "kind": "as_planned"}).status_code == 400
    habits = served(client, "habits")
    assert contract.problems(views.HabitsView, habits) == []
    assert [item["kind"] for item in habits["habits"]] == ["with_others"]
    days = client.post("/notebook-api/days", json={
        "week": "2026-W42", "days": [{"date": "2026-10-14", "kind": "off"}]})
    assert days.status_code == 200, days.text
    over = client.post("/notebook-api/days", json={"week": "2026-W40", "days": []})
    assert over.status_code == 409
    ended = client.post("/notebook-api/habits/end", json={"id": habits["habits"][0]["id"]})
    assert ended.status_code == 200
    assert served(client, "habits")["habits"] == []
    unknown = client.post("/notebook-api/habits/end",
                          json={"id": "00000000-0000-4000-8000-000000000000"})
    assert unknown.status_code == 404


@needs_database
def test_the_week_settings_route_keeps_the_declared_week(store, connect):
    seed_week(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    assert client.post("/notebook-api/habits", json={"weekday": 1, "kind": "off"}
                       ).status_code == 200
    deduced = served(client, "week-settings")
    assert contract.problems(views.WeekSettingsView, deduced) == []
    assert (deduced["runs_per_week"], deduced["runs_declared"], deduced["days_open"]) == (
        6, None, 6), "without a declaration, the days the habits leave open"
    declared = {"runs_per_week": 4, "long_run_weekdays": [6]}
    assert client.post("/notebook-api/week-settings", json=declared).status_code == 200
    found = served(client, "week-settings")
    assert (found["runs_per_week"], found["runs_declared"], found["long_run_weekdays"],
            found["long_run_declared"]) == (4, 4, [6], [6])
    assert client.post("/notebook-api/week-settings", json={"runs_per_week": 9}
                       ).status_code == 400
    above = client.post("/notebook-api/week-settings", json={"runs_per_week": 7})
    assert above.status_code == 200
    assert served(client, "week-settings")["runs_per_week"] == 6, "never above the days open"


@needs_database
def test_the_request_to_the_coach_goes_out_and_a_bad_one_does_not(store, connect):
    seed_week(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    asked = client.post("/notebook-api/reorganize/ask", json={
        "week": SEEDED_WEEK, "days": [{"date": "2026-10-10", "kind": "more"}],
        "wish": "intensity", "context": "vacances"})
    assert asked.status_code == 200, asked.text
    assert client.post("/notebook-api/reorganize/ask", json={
        "week": SEEDED_WEEK, "days": [], "wish": "nap", "context": ""}).status_code == 400
    shown = client.post("/notebook-api/reorganize", json={"week": SEEDED_WEEK, "days": []})
    assert shown.json["proposals"] == []
    gone = client.post("/notebook-api/proposals/take",
                       json={"id": "00000000-0000-4000-8000-000000000000"})
    assert gone.status_code == 409
    assert client.post("/notebook-api/proposals/dismiss",
                       json={"week": SEEDED_WEEK}).status_code == 200


@needs_database
def test_the_plan_shows_the_cycle_in_force_and_the_athlete_takes_the_proposal(store, connect):
    from redline.model import cycle_templates
    from redline.model import plan_generator as generator
    from redline.model.vocabulary import CycleCause, GeneralLevel
    templates = cycle_templates.load(TEST_VAULT)
    inputs = generator.Inputs("2026-W41", 30, 12, 40, 10, 10)
    general = generator.general(templates.general_at(GeneralLevel.MAINTAIN), inputs, CATALOGUE)
    seed_race_tab(store)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    with store.database.transaction() as connection:
        store.apply_transition_in(connection, general, CycleCause.MIGRATION,
                                  level=GeneralLevel.MAINTAIN)
    store.add_observation({
        "occurred_on": dt.date(2026, 10, 6), "kind": "easy", "idempotency_key": "manual:w41",
        "measurements": {"distance_km": {"state": "known", "value": 8.37}}})
    plan = served(client, "plan")
    assert contract.problems(views.PlanView, plan) == []
    assert plan["cycle"]["kind"] == "general" and plan["proposal"] is None
    weeks = plan["cycle"]["weeks"]
    assert [week["state"] for week in weeks][:2] == ["current", "upcoming"]
    assert [week["done_km"] for week in weeks][:2] == [8.4, None]
    assert client.get("/notebook-api/plan/proposal").status_code == 404
    template = templates.preparation_for(21.1, "road")
    trame = generator.candidates(template, generator.Goal(dt.date(2026, 11, 26), 21.1),
                                 generator.Inputs("2026-W42", 30, 12, 40, 10, 10),
                                 CATALOGUE)[0]
    with store.database.transaction() as connection:
        proposal = store.propose_cycle_in(
            connection, trame, {"by": "judgment", "alternatives": [
                {"option": "specific", "rejected_because": "trop tôt"}]},
            "race-targetrace-2026", dt.datetime(2026, 10, 14, 21, tzinfo=dt.UTC))
    plan = served(client, "plan")
    assert plan["proposal"]["id"] == str(proposal.id)
    shown = served(client, "plan/proposal")
    assert contract.problems(views.CycleProposalView, shown) == []
    assert shown["current"]["kind"] == "general"
    assert shown["alternatives"] == [{"option": "specific", "rejected_because": "trop tôt"}]
    taken = client.post("/notebook-api/plan/proposal/take", json={"id": str(proposal.id)})
    assert taken.status_code == 200, taken.text
    again = client.post("/notebook-api/plan/proposal/take", json={"id": str(proposal.id)})
    assert again.status_code == 409
    # The preparation taken starts the week after: the general block still holds this one.
    after = served(client, "plan")
    assert after["cycle"]["kind"] == "general"
    assert [week["week"] for week in after["cycle"]["weeks"]] == ["2026-W41"]
    assert [cycle["kind"] for cycle in after["horizon"]] == ["preparation"]
    assert client.post("/notebook-api/plan/proposal/take", json={"id": "x"}).status_code == 400


@needs_database
def test_the_plan_and_a_week_to_come_show_the_forecast_after_the_cycle_in_force(store, connect):
    from redline.model import cycle_templates
    from redline.model import plan_generator as generator
    from redline.model.cycles import Forecast
    from redline.model.vocabulary import CycleCause, GeneralLevel
    templates = cycle_templates.load(TEST_VAULT)
    maintain = templates.general_at(GeneralLevel.MAINTAIN)

    def block(origin):
        return generator.general(maintain, generator.Inputs(origin, 30, 12, 40, 10, 10),
                                 CATALOGUE)
    client, _, _ = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    with store.database.transaction() as connection:
        active = store.apply_transition_in(connection, block("2026-W41"),
                                           CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
        later = iso_week.shift(active.last_week, 1)
        store.forecast_cycles_in(connection, [Forecast(block(later), CycleCause.BLOCK_END,
                                                       GeneralLevel.MAINTAIN)], "a")
    plan = served(client, "plan")
    assert contract.problems(views.PlanView, plan) == []
    assert [cycle["weeks"][0]["week"] for cycle in plan["horizon"]] == [later]
    week = served(client, f"week/{later}")
    assert contract.problems(views.WeekView, week) == []
    assert week["outlook"]["certainty"] == "forecast" and week["sessions"]
    assert week["plan"]["message"] == "" and week["plan"]["revision"] is None


@needs_database
def test_today_names_the_week_to_prepare_until_it_is_written_and_the_latest_review(store, connect):
    seed_week(store)
    client, archive, psid = connect(dt.datetime(2026, 10, 7, 8, 0, tzinfo=PARIS))
    seed_archives(archive, psid)
    todo = served(client, "today")["todo"]
    assert todo["next_week"] == iso_week.shift(SEEDED_WEEK, 1)
    assert todo["review"]["period"] == SEEDED_WEEK
    assert todo["proposal"] is None
    seed_neighbour_weeks(store)
    assert served(client, "today")["todo"]["next_week"] is None
