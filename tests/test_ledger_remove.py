"""Removing an observation that should not exist, against a real PostgreSQL."""

from __future__ import annotations

import datetime as dt
import os
import subprocess

import pytest
import sqlalchemy as sa
from conftest import ENGINE_ROOT, cli_command, reset_database
from writes import write

from redline.model import commands
from redline.model.activity import Activity
from redline.storage import Database, OperationalStore, StorageError
from redline.storage.schema import (
    audit_events,
    observation_metrics,
    observations,
    pain_readings,
    session_cycles,
    strava_activity_intakes,
)

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")

PARTIAL, WHOLE = 90000000101, 90000000102


@pytest.fixture
def store():
    reset_database()
    database = Database(URL, application_name="pytest")
    yield OperationalStore(database)
    database.dispose()


def _race_day(store) -> None:
    """A planned race, then the watch uploading the same start twice: a partial track
    first, which takes the race, then the whole one, which lands as an unplanned run."""
    from test_weekly_plan import revision as build_revision
    from test_weekly_plan import session

    store.append_plan_revision("2026-W33", build_revision(
        1, sessions=[session("w33-sam-course", date="2026-08-15", workout="race")],
        computed_at="2026-08-09T19:10:00+02:00"))
    for activity_id, km in ((PARTIAL, 14.5), (WHOLE, 45.3)):
        store.ingest_strava_activity(Activity(
            id=activity_id, sport="Run", name="Night Run", start_local="2026-08-15T23:01:51",
            distance_m=km * 1000, moving_s=int(km * 380)))


def _rows(store, table, *where):
    with store.database.engine.connect() as connection:
        return [dict(row) for row in connection.execute(
            sa.select(table).where(*where)).mappings()]


def _remove(store, key, reason="activité supprimée sur Strava"):
    return write(store, commands.OBSERVATION_REMOVE,
                 {"idempotency_key": key, "reason": reason})


def test_the_duplicate_of_a_race_day_is_removed_and_the_race_waits_again(store):
    _race_day(store)
    kinds = {row["strava_activity_id"]: row["kind"] for row in _rows(store, observations)}
    assert kinds == {PARTIAL: "race", WHOLE: "easy"}
    partial_id = store.observation_id(f"strava:{PARTIAL}")
    store.complete_measurement(partial_id, "rpe", 10.0)

    assert _remove(store, f"strava:{PARTIAL}") == partial_id

    assert [row["strava_activity_id"] for row in _rows(store, observations)] == [WHOLE]
    assert not _rows(store, observation_metrics,
                     observation_metrics.c.observation_id == partial_id)
    assert not _rows(store, pain_readings, pain_readings.c.observation_id == partial_id)
    assert [row["activity_id"] for row in _rows(store, strava_activity_intakes)] == [WHOLE]
    (cycle,) = _rows(store, session_cycles)
    assert (cycle["state"], cycle["observation_id"], cycle["completed_at"]) == (
        "planned", None, None)
    (audit,) = _rows(store, audit_events, audit_events.c.action == "observation.removed")
    assert audit["aggregate_id"] == partial_id
    assert audit["payload"]["reason"] == "activité supprimée sur Strava"
    assert audit["payload"]["measurements"]["rpe"] == 10.0
    assert audit["payload"]["strava_intakes"] == [PARTIAL]


def test_the_whole_activity_takes_the_race_once_captured_again(store):
    _race_day(store)
    _remove(store, f"strava:{PARTIAL}")
    _remove(store, f"strava:{WHOLE}", reason="classée en EF au lieu de la course")

    result = store.ingest_strava_activity(Activity(
        id=WHOLE, sport="Run", name="Night Run", start_local="2026-08-15T23:01:51",
        distance_m=45300.0, moving_s=17130))

    assert result["candidate_session_keys"] == ["2026-W33:w33-sam-course"]
    (row,) = _rows(store, observations)
    (cycle,) = _rows(store, session_cycles)
    assert (row["strava_activity_id"], row["kind"]) == (WHOLE, "race")
    assert (cycle["state"], cycle["observation_id"]) == ("completed", row["id"])


def test_a_removal_staged_by_the_coach_waits_for_its_turn(store):
    _race_day(store)
    turn_id = "3f0e6c55-8a1d-4f0b-9d55-2f7c2b0a6e11"
    store.stage_command(turn_id, f"observation-remove:strava:{PARTIAL}",
                        commands.OBSERVATION_REMOVE,
                        {"idempotency_key": f"strava:{PARTIAL}", "reason": "doublon"})

    assert store.observation_id(f"strava:{PARTIAL}") is not None
    assert store.apply_turn_with_receipts(turn_id)[0] == 1
    assert store.observation_id(f"strava:{PARTIAL}") is None


@pytest.mark.parametrize(("key", "reason", "refusal"), [
    ("strava:1", "doublon", "unknown observation"),
    (f"strava:{PARTIAL}", "  ", "with a reason"),
])
def test_a_removal_names_an_existing_row_and_says_why(store, key, reason, refusal):
    _race_day(store)
    with pytest.raises(StorageError, match=refusal):
        _remove(store, key, reason)
    assert len(_rows(store, observations)) == 2


def test_an_observation_that_settled_a_prediction_stays(store):
    write(store, commands.PREDICTION_UPSERT, {
        "prediction_key": "w33-dim", "domain": "corps", "statement": "trace légère",
        "probability": .7, "due_on": dt.date(2026, 8, 16),
        "resolves_on": {"kind": "wake-trace", "date": "2026-08-16", "success_if": "<=1",
                        "zone": "knee"}})
    store.add_observation({
        "occurred_on": dt.date(2026, 8, 16), "kind": "wake-trace",
        "idempotency_key": "notebook:wake-trace:2026-08-16", "measurements": {},
        "pains": {"knee": {"state": "known", "value": 0.0}}})

    with pytest.raises(StorageError, match="settled the prediction w33-dim"):
        _remove(store, "notebook:wake-trace:2026-08-16", "doublon")


def test_the_cli_refuses_an_unknown_key_before_staging_anything(store):
    done = subprocess.run(
        [*cli_command("ledger-remove"), "--key", "strava:1", "--reason", "doublon"],
        cwd=ENGINE_ROOT, capture_output=True, text=True, check=False,
        env={**os.environ, "DATABASE_URL": URL})
    assert done.returncode != 0
    assert "unknown observation: strava:1" in done.stderr


def test_the_database_accepts_every_command_a_turn_may_stage(store):
    """The kinds are a CHECK constraint, which `alembic check` does not compare: a command
    added to `commands.ACTIVE` without its migration fails only once staged."""
    with store.database.engine.connect() as connection:
        definition = connection.execute(sa.text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'ck_turn_commands_kind'")).scalar_one()
    missing = [kind for kind in commands.ACTIVE if f"'{kind}'" not in definition]
    assert not missing, f"turn command kinds refused by the database: {missing}"


def test_a_deletion_on_strava_cleans_the_race_day_on_its_own(store, make_config):
    """The webhook end to end: the partial track deleted on Strava leaves the ledger
    through the same removal as the coach's, its debrief leaves the queue, and the coach
    is told of the answers it carried."""
    from conftest import RecordingBot

    from redline.coach.fr import ledger as ledger_text
    from redline.service.postgres_state import PostgresStateStore
    from redline.service.web import STRAVA_DELETION_ACTOR, create_app

    secret = "s" * 43
    state = PostgresStateStore(store.database)
    bot = RecordingBot()
    api = create_app(make_config(strava_owner_id="777", strava_webhook_secret=secret,
                                 allowed_psid="4242"),
                     bot, state, operational_store=store).test_client()
    _race_day(store)
    store.complete_measurement(store.observation_id(f"strava:{PARTIAL}"), "rpe", 10.0)
    event = {"object_type": "activity", "owner_id": 777, "object_id": PARTIAL}
    api.post(f"/strava-webhook/{secret}", json=dict(event, aspect_type="create"))
    assert store.strava_observation(PARTIAL)["answers"] == ["rpe"]

    assert api.post(f"/strava-webhook/{secret}",
                    json=dict(event, aspect_type="delete")).status_code == 200

    assert store.strava_observation(PARTIAL) is None
    assert [row["strava_activity_id"] for row in _rows(store, observations)] == [WHOLE]
    (cycle,) = _rows(store, session_cycles)
    assert (cycle["state"], cycle["observation_id"]) == ("planned", None)
    (audit,) = _rows(store, audit_events, audit_events.c.action == "observation.removed")
    assert (audit["actor"], audit["payload"]["reason"]) == (
        STRAVA_DELETION_ACTOR, ledger_text.REMOVED_ON_STRAVA)
    (job,) = state.proactive.jobs()
    assert (job["id"], job["status"]) == (f"strava:{PARTIAL}", "failed")
    ((psid, text),) = bot.inbound
    assert psid == "4242" and "rpe" in text

    api.post(f"/strava-webhook/{secret}", json=dict(event, aspect_type="delete"))
    assert len(bot.inbound) == 1
