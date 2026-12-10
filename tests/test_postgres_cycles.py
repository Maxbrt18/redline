"""The cycle versions in PostgreSQL: one in force, written whole, changed only by its state;
the planner's pass keeps one in force and announces each transition but the takeover."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import os
import uuid

import pytest
import sqlalchemy as sa
from conftest import CATALOGUE, reset_database
from writes import write

from redline.model import commands, cycle_templates, paths, session_types
from redline.model import plan_generator as generator
from redline.model.cycles import Forecast
from redline.model.vocabulary import CycleCause, CycleKind, GeneralLevel
from redline.service.postgres_state import PostgresStateStore
from redline.service.proactive_messages import compose_closed_proactive
from redline.storage import Database, OperationalStore, StorageError
from redline.storage.schema import cycle_versions, plan_revisions

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")
TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
#: A Wednesday.
NOW = dt.datetime(2030, 3, 13, 12, tzinfo=dt.UTC)


@pytest.fixture(autouse=True)
def clean_database():
    reset_database()


#: The start the fictional athlete's coach declared: these lives begin with no run in the
#: ledger, and a cycle grows from a start (`redline.model.declared_start`).
DECLARED = {"declared_on": "2020-01-06", "km": 40.0, "long_km": 14.0,
            "decision": {"by": "judgment", "alternatives": []}}


@pytest.fixture
def bare_store():
    return OperationalStore(Database(URL, application_name="pytest"))


@pytest.fixture
def store(bare_store):
    with bare_store.database.transaction() as connection:
        bare_store.declare_start_in(connection, dict(DECLARED), actor="pytest")
    return bare_store


def _inputs(origin: str) -> generator.Inputs:
    return generator.Inputs(origin, 40, 14, 50, 10, 10)


def _general(origin: str = "2030-W12") -> generator.Trame:
    return generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN), _inputs(origin),
                             CATALOGUE)


def _apply(store, trame, cause, **kwargs):
    with store.database.transaction() as connection:
        return store.apply_transition_in(connection, trame, cause, actor="test", **kwargs)


def _states(store) -> list[tuple[int, str]]:
    with store.database.engine.connect() as connection:
        return [(row.version, row.state) for row in connection.execute(sa.select(
            cycle_versions.c.version, cycle_versions.c.state).order_by(
            cycle_versions.c.created_at))]


def _taken_states(store) -> list[tuple[int, str]]:
    """The versions in force or once in force, without the forecasts."""
    with store.database.engine.connect() as connection:
        return [(row.version, row.state) for row in connection.execute(sa.select(
            cycle_versions.c.version, cycle_versions.c.state).where(
            cycle_versions.c.taken_at.is_not(None)).order_by(cycle_versions.c.created_at))]


def test_a_transition_puts_its_version_in_force_and_settles_the_one_before(store):
    first = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    assert store.active_cycle() == first and first.trame == _general()
    block = _apply(store, _general("2030-W16"), CycleCause.BLOCK_END,
                   level=GeneralLevel.MAINTAIN)
    assert (block.cycle_key, block.version) == (first.cycle_key, 2), "the same cycle"
    recovery = generator.recovery(TEMPLATES.recovery_after(10), _inputs("2030-W20"))
    after = _apply(store, recovery, CycleCause.TRANSITION)
    assert after.cycle_key != first.cycle_key and after.version == 1
    assert _states(store) == [(1, "superseded"), (2, "closed"), (1, "active")]
    assert store.active_cycle() == after and store.cycle_version(first.id).trame == _general()


def test_a_version_changes_only_by_its_state_along_its_moves(store):
    found = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    refusals = {
        "UPDATE redline.cycle_versions SET template = 'progress'": "changes only by its state",
        "DELETE FROM redline.cycle_versions": "never deleted",
        "UPDATE redline.cycle_weeks SET volume_km = 99": "written once",
        "DELETE FROM redline.cycle_key_sessions": "written once",
    }
    for statement, message in refusals.items():
        with store.database.engine.begin() as connection, pytest.raises(
                sa.exc.DBAPIError, match=message):
            connection.execute(sa.text(statement))
    with store.database.engine.begin() as connection:
        connection.execute(sa.text("UPDATE redline.cycle_versions SET state = 'closed'"))
    with store.database.engine.begin() as connection, pytest.raises(
            sa.exc.DBAPIError, match="does not move from closed to active"):
        connection.execute(sa.text("UPDATE redline.cycle_versions SET state = 'active'"))
    with store.database.engine.begin() as connection, pytest.raises(
            sa.exc.DBAPIError, match="the next one is 2"):
        connection.execute(sa.text(
            "INSERT INTO redline.cycle_versions (id, athlete_id, cycle_key, version, kind, "
            "level, state, starts_on, ends_on, template, hypotheses, cause) SELECT "
            "gen_random_uuid(), athlete_id, cycle_key, 3, kind, level, 'closed', starts_on, "
            "ends_on, template, hypotheses, cause FROM redline.cycle_versions"))
    assert store.active_cycle() is None and store.cycle_version(found.id) is not None


def test_two_cycles_are_never_in_force_together(store):
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    with store.database.engine.begin() as connection, pytest.raises(
            sa.exc.IntegrityError, match="ix_cycle_versions_active"):
        connection.execute(sa.text(
            "INSERT INTO redline.cycle_versions (id, athlete_id, cycle_key, version, kind, "
            "level, state, starts_on, ends_on, template, hypotheses, cause) SELECT "
            "gen_random_uuid(), athlete_id, gen_random_uuid(), 1, kind, level, 'active', "
            "starts_on, ends_on, template, hypotheses, cause FROM redline.cycle_versions"))


def test_a_revision_records_the_version_in_force(store):
    from test_weekly_plan import revision
    store.append_plan_revision("2030-W10", revision(computed_at="2030-03-02T19:10:00+01:00"))
    found = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    store.append_plan_revision("2030-W11", revision(computed_at="2030-03-09T19:10:00+01:00"))
    with store.database.engine.connect() as connection:
        linked = connection.execute(sa.select(plan_revisions.c.cycle_version_id).order_by(
            plan_revisions.c.computed_at)).scalars().all()
    assert linked == [None, found.id]


def test_the_planner_takes_over_silently_then_announces_each_transition(store):
    state = PostgresStateStore(store.database)
    state.materialize_intelligence(NOW)
    state.materialize_intelligence(NOW)
    found = store.active_cycle()
    assert found is not None and found.kind == CycleKind.GENERAL
    assert (found.cause, found.level) == (CycleCause.MIGRATION, GeneralLevel.MAINTAIN)
    assert len(_taken_states(store)) == 1
    assert not [job for job in state.proactive.jobs(active_only=True)
                if job["kind"] == "cycle_transition"]
    race = {"deadline_key": "ten", "due_on": NOW.date(), "item": "Dix", "fact_owner": "test",
            "kind": "race", "priority": "b", "race_state": "active",
            "context": {"distance_km": 10}}
    write(store, commands.DEADLINE_UPSERT, race)
    state.materialize_intelligence(NOW)
    assert len(_taken_states(store)) == 1, "a race ahead changes nothing"
    write(store, commands.DEADLINE_UPSERT, {**race, "race_state": "run"})
    state.materialize_intelligence(NOW)
    recovery = store.active_cycle()
    assert recovery.kind == CycleKind.RECOVERY and recovery.race_key == "ten"
    [job] = [job for job in state.proactive.jobs(active_only=True)
             if job["kind"] == "cycle_transition"]
    assert json.loads(job["detail"])["kind"] == "recovery"
    rendered = compose_closed_proactive("cycle_transition", job["detail"])
    assert rendered is not None and "Récupération, 1 semaine" in rendered.text


def test_the_coach_reads_the_version_in_force(store, monkeypatch, capsys):
    from redline.cli import cycle
    from redline.model.errors import InputError
    monkeypatch.setattr("redline.storage.open_store", lambda actor: store)
    monkeypatch.setattr("sys.argv", ["cycle", "show", "--date", "2030-03-13"])
    with pytest.raises(InputError, match="no cycle version"):
        cycle.main()
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    assert cycle.main() == 0
    shown = capsys.readouterr().out.splitlines()
    assert shown[0].startswith("Cycle en cours : Préparation générale « maintenir », version 1 "
                               "(reprise de l'existant), de 2030-W12 à 2030-W15")


def test_the_weeks_a_taken_version_planned_low_are_not_a_start(store):
    template = TEMPLATES.preparation_for(21.1, "road")
    trame = generator.candidates(template, generator.Goal(dt.date(2030, 6, 1), 21.1),
                                 _inputs("2030-W12"), CATALOGUE)[1]
    write(store, commands.DEADLINE_UPSERT, {
        "deadline_key": "half", "due_on": dt.date(2030, 6, 1), "item": "Semi",
        "fact_owner": "test", "kind": "race", "priority": "a", "race_state": "active",
        "context": {"distance_km": 21.1, "terrain": "road"}})
    found = _apply(store, trame, CycleCause.CREATE, race_key="half")
    assert found.race_key == "half"
    low = {week.label for week in trame.weeks if week.deload or week.phase == "taper"}
    with store.database.engine.connect() as connection:
        assert store.planned_low_weeks_in(connection) == low and low
    recovery = generator.recovery(TEMPLATES.recovery_after(21.1), _inputs("2030-W23"))
    _apply(store, recovery, CycleCause.TRANSITION)
    with store.database.engine.connect() as connection:
        assert store.planned_low_weeks_in(connection) == low | {"2030-W23"}
    assert found.kind == CycleKind.PREPARATION


def test_a_week_a_replaced_version_planned_low_and_its_replacement_runs_is_not_low(store):
    def deloads(trame, *weeks):
        return dataclasses.replace(trame, weeks=tuple(
            dataclasses.replace(week, deload=week.label in weeks) for week in trame.weeks))

    _apply(store, deloads(_general("2030-W12"), "2030-W12", "2030-W14"), CycleCause.MIGRATION,
           level=GeneralLevel.MAINTAIN)
    _apply(store, deloads(_general("2030-W13"), "2030-W16"), CycleCause.BLOCK_END,
           level=GeneralLevel.MAINTAIN)
    with store.database.engine.connect() as connection:
        assert store.planned_low_weeks_in(connection) == {"2030-W12", "2030-W16"}, (
            "the first version holds its weeks up to the first week of the one after it")


def test_a_week_is_held_by_the_version_whose_trame_has_it(store):
    assert store.cycle_for_week("2030-W12") is None
    first = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    nxt = _apply(store, _general("2030-W16"), CycleCause.BLOCK_END, level=GeneralLevel.MAINTAIN)
    assert store.cycle_for_week("2030-W15").id == first.id, "a superseded version keeps its weeks"
    assert store.cycle_for_week("2030-W16").id == nxt.id
    assert store.cycle_for_week("2030-W20") is None


def test_a_week_a_replaced_version_planned_and_its_replacement_lacks_is_held_by_none(store):
    first = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    longer = _general()
    kept = {week.label for week in longer.weeks[:2]}
    shorter = dataclasses.replace(longer, weeks=longer.weeks[:2], keys=tuple(
        key for key in longer.keys if key.week in kept))
    replacing = _apply(store, shorter, CycleCause.REPLAN, level=GeneralLevel.MAINTAIN)
    assert first.last_week > replacing.last_week == "2030-W13"
    assert store.cycle_for_week("2030-W13").id == replacing.id
    assert store.cycle_for_week("2030-W14") is None, (
        "the replaced version holds no week from the first week of its replacement on")


def test_a_session_keeps_the_key_session_it_runs_and_a_revision_its_overrides(store):
    from test_weekly_plan import revision, session
    found = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    key = next(key for key in found.trame.keys if key.week == "2030-W12" and key.position == 1)
    overrides = [{"target": "key_dose", "session": "w12-q", "reason": "athlete_choice",
                  "prediction": "p-step"}]
    assert key.session_type == "mixed-ladder" and key.blocks is not None
    blocks = session_types.payload(key.blocks)
    written = store.append_plan_revision("2030-W12", revision(
        computed_at="2030-03-15T19:10:00+01:00", cycle_overrides=overrides,
        sessions=[session("w12-q", date="2030-03-19", workout="mixed",
                          key_position=key.position, session_type=key.session_type,
                          level=key.level, size=key.size, blocks=blocks)]))
    [read] = written["revisions"][-1]["sessions"]
    assert read["key_position"] == key.position
    assert (read["session_type"], read["level"], read["size"]) == (key.session_type,
                                                                   key.level, key.size)
    assert read["blocks"] == blocks, "the blocks are kept as the engine expanded them"
    assert store.cycle_version(found.id).trame.keys == found.trame.keys
    assert written["revisions"][-1]["cycle_overrides"] == overrides
    with pytest.raises(StorageError, match="no key session at position 5"):
        store.append_plan_revision("2030-W12", revision(
            2, computed_at="2030-03-16T19:10:00+01:00",
            sessions=[session("w12-q", date="2030-03-19", workout="mixed",
                              key_position=5)]))


def _goal(store, on=dt.date(2030, 6, 30)):
    write(store, commands.DEADLINE_UPSERT, {
        "deadline_key": "half", "due_on": on, "item": "Semi", "fact_owner": "test",
        "kind": "race", "priority": "a", "race_state": "active", "athlete_label": "Semi",
        "context": {"distance_km": 21.1, "terrain": "road"}})


def _proposal_trame(starts="2030-W12"):
    from conftest import VAULT_ROOT
    template = cycle_templates.load(VAULT_ROOT).preparation_for(21.1, "road")
    goal = generator.Goal(dt.date(2030, 6, 30), 21.1)
    return generator.candidates(template, goal, _inputs(starts), CATALOGUE)[0]


def test_a_proposal_waits_for_the_athlete_and_only_the_open_one_is_taken(store):
    _goal(store)
    general = _apply(store, _general("2030-W10"), CycleCause.MIGRATION,
                     level=GeneralLevel.MAINTAIN)
    now = dt.datetime(2030, 3, 13, 12, tzinfo=dt.UTC)
    later = now + dt.timedelta(days=7)
    with store.database.transaction() as connection:
        first = store.propose_cycle_in(connection, _proposal_trame(), {"by": "judgment"},
                                       "half", later)
        second = store.propose_cycle_in(connection, _proposal_trame(), {"by": "judgment"},
                                        "half", later)
    assert store.active_cycle().id == general.id, "a proposal changes nothing in force"
    assert store.open_cycle_proposal(now).id == second.id
    with store.database.transaction() as connection:
        assert store.take_cycle_in(connection, first.id, now) is None, "replaced"
        taken = store.take_cycle_in(connection, second.id, now)
    assert taken is not None and store.active_cycle().id == second.id
    assert [state for _, state in _states(store)] == ["closed", "superseded", "active"]
    assert store.cycle_version(general.id).state == "closed"
    assert store.cycle_version(first.id).state == "superseded"


def test_a_proposal_left_untaken_expires_and_nothing_changes(store):
    _goal(store)
    _apply(store, _general("2030-W10"), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    now = dt.datetime(2030, 3, 13, 12, tzinfo=dt.UTC)
    with store.database.transaction() as connection:
        found = store.propose_cycle_in(connection, _proposal_trame(), {"by": "judgment"},
                                       "half", now + dt.timedelta(days=7))
    late = now + dt.timedelta(days=8)
    with store.database.transaction() as connection:
        assert store.expire_cycle_proposals_in(connection, late) == 1
        assert store.take_cycle_in(connection, found.id, late) is None
    assert store.cycle_version(found.id).state == "expired"
    assert store.active_cycle().kind == CycleKind.GENERAL


def test_the_coach_proposes_and_the_athlete_is_sent_the_summary(store, monkeypatch, capsys):
    from conftest import VAULT_ROOT

    from redline.cli import cycle
    template = cycle_templates.load(VAULT_ROOT).preparation_for(21.1, "road")
    race_on = dt.date(2030, 6, 30)
    starts = generator.candidate_starts(template, race_on)
    week = min(starts.values())
    candidate = next(slug for slug, start in starts.items() if start == week)
    sunday = (generator.iso_week.monday(week) - dt.timedelta(days=1)).isoformat()
    _goal(store, race_on)
    _apply(store, _general(generator.iso_week.shift(week, -4)), CycleCause.MIGRATION,
           level=GeneralLevel.MAINTAIN)
    monkeypatch.setattr("redline.storage.open_store", lambda actor: store)
    monkeypatch.delenv("REDLINE_TURN_ID", raising=False)
    decision = json.dumps({"by": "judgment", "alternatives": [
        {"option": "attendre", "rejected_because": "la fenêtre est ouverte"}]})
    monkeypatch.setattr("sys.argv", ["cycle", "propose", "--candidate", candidate,
                                     "--decision", decision, "--date", sunday])
    assert cycle.main() == 0
    assert f"Candidat « {candidate} » proposé pour « Semi »" in capsys.readouterr().out
    state = PostgresStateStore(store.database)
    [job] = [job for job in state.proactive.jobs(active_only=True)
             if job["kind"] == "cycle_proposal"]
    rendered = compose_closed_proactive("cycle_proposal", job["detail"])
    assert rendered is not None and rendered.replies[0][0] == "Je la prends"
    version = uuid.UUID(json.loads(job["detail"])["version_id"])
    monday, written = state.take_cycle(version)
    assert monday == generator.iso_week.monday(week) and written == ()
    assert store.active_cycle().kind == CycleKind.PREPARATION


def test_the_coach_changes_the_level_and_the_athlete_is_told(store, monkeypatch):
    from redline.cli import cycle
    first = _apply(store, _general("2030-W10"), CycleCause.MIGRATION,
                   level=GeneralLevel.MAINTAIN)
    monkeypatch.setattr("redline.storage.open_store", lambda actor: store)
    monkeypatch.delenv("REDLINE_TURN_ID", raising=False)
    decision = json.dumps({"by": "request", "alternatives": []})
    monkeypatch.setattr("sys.argv", ["cycle", "level", "--set", "progress", "--decision",
                                     decision, "--date", "2030-03-10"])
    assert cycle.main() == 0
    found = store.active_cycle()
    assert (found.level, found.cause, found.version) == (GeneralLevel.PROGRESS,
                                                         CycleCause.LEVEL_CHANGE, 2)
    assert found.cycle_key == first.cycle_key and found.trame.weeks[0].label == "2030-W11"
    state = PostgresStateStore(store.database)
    assert [job["kind"] for job in state.proactive.jobs(active_only=True)] == [
        "cycle_transition"]


def test_the_planner_asks_for_a_plan_review_once_a_candidate_can_start(store):
    from conftest import VAULT_ROOT
    template = cycle_templates.load(VAULT_ROOT).preparation_for(21.1, "road")
    race_on = dt.date(2030, 6, 30)
    week = generator.window_start(template, race_on)
    _goal(store, race_on)
    state = PostgresStateStore(store.database)
    eve = dt.datetime.combine(generator.iso_week.monday(week) - dt.timedelta(days=1),
                              dt.time(12), tzinfo=dt.UTC)
    state.materialize_intelligence(eve - dt.timedelta(days=7))
    assert not [job for job in state.proactive.jobs(active_only=True)
                if job["kind"] == "plan_review"]
    state.materialize_intelligence(eve)
    state.materialize_intelligence(eve)
    [job] = [job for job in state.proactive.jobs(active_only=True)
             if job["kind"] == "plan_review"]
    assert job["detail"] == "Semi"


def test_a_plan_review_asked_is_not_asked_again_once_its_job_is_purged(store):
    from conftest import VAULT_ROOT
    template = cycle_templates.load(VAULT_ROOT).preparation_for(21.1, "road")
    race_on = dt.date(2030, 6, 30)
    starts = generator.candidate_starts(template, race_on).values()
    after = generator.iso_week.shift(max(starts), 1)
    _goal(store, race_on)
    state = PostgresStateStore(store.database)

    def eve(week: str) -> dt.datetime:
        return dt.datetime.combine(generator.iso_week.monday(week) - dt.timedelta(days=1),
                                   dt.time(12), tzinfo=dt.UTC)

    def reviews() -> list[dict]:
        return [job for job in state.proactive.jobs() if job["kind"] == "plan_review"]

    state.materialize_intelligence(eve(min(starts)))
    [job] = reviews()
    state.proactive.complete_job(job["id"])
    with store.database.transaction() as connection:
        connection.execute(sa.text("DELETE FROM redline.proactive_jobs"))
    state.materialize_intelligence(eve(after))
    assert reviews() == [], "the window's review was asked already"


def test_the_coach_waits_for_a_later_candidate_and_the_review_comes_back_on_its_week(
        store, monkeypatch, capsys):
    from conftest import VAULT_ROOT

    from redline.cli import cycle
    from redline.model.errors import InputError
    template = cycle_templates.load(VAULT_ROOT).preparation_for(21.1, "road")
    race_on = dt.date(2030, 6, 30)
    starts = generator.candidate_starts(template, race_on)
    first, later = min(starts.values()), max(starts.values())
    between = sorted(start for start in starts.values() if first < start < later)
    retained = next(slug for slug, start in starts.items() if start == later)
    _goal(store, race_on)
    state = PostgresStateStore(store.database)

    def eve(week: str) -> dt.datetime:
        return dt.datetime.combine(generator.iso_week.monday(week) - dt.timedelta(days=1),
                                   dt.time(12), tzinfo=dt.UTC)

    def reviews() -> list[str]:
        return [job["id"] for job in state.proactive.jobs(active_only=True)
                if job["kind"] == "plan_review"]

    state.materialize_intelligence(eve(first))
    [job] = [job for job in state.proactive.jobs(active_only=True)
             if job["kind"] == "plan_review"]
    state.proactive.complete_job(job["id"])
    monkeypatch.setattr("redline.storage.open_store", lambda actor: store)
    monkeypatch.delenv("REDLINE_TURN_ID", raising=False)
    decision = json.dumps({"by": "judgment", "alternatives": [
        {"option": "maintenant", "rejected_because": "trop tôt"}]})
    monkeypatch.setattr("sys.argv", ["cycle", "defer", "--candidate", retained, "--decision",
                                     decision, "--date", eve(first).date().isoformat()])
    assert cycle.main() == 0
    assert f"Candidat « {retained} » retenu" in capsys.readouterr().out
    for week in between:
        state.materialize_intelligence(eve(week))
        assert reviews() == [], "a candidate the coach set aside asks nothing"
    state.materialize_intelligence(eve(later))
    assert [key.rsplit(":", 1)[-1] for key in reviews()] == [later]
    monkeypatch.setattr("sys.argv", ["cycle", "defer", "--candidate", retained, "--decision",
                                     decision, "--date", eve(later).date().isoformat()])
    with pytest.raises(InputError, match="it now"):
        cycle.main()


def test_an_athlete_without_history_waits_for_the_start_the_coach_declares(
        bare_store, monkeypatch, capsys):
    store = bare_store
    from redline.analysis import cycle_report
    from redline.cli import cycle
    from redline.model.errors import InputError
    state = PostgresStateStore(store.database)
    sunday = dt.datetime(2030, 3, 10, 12, tzinfo=dt.UTC)
    state.materialize_intelligence(sunday)
    assert store.active_cycle() is None, "no cycle grown from nothing"
    lines = cycle_report.review_lines(store, "2030-W10", sunday.date())
    assert any("`redline cycle start" in line for line in lines), lines
    monkeypatch.setattr("redline.storage.open_store", lambda actor: store)
    monkeypatch.delenv("REDLINE_TURN_ID", raising=False)
    decision = json.dumps({"by": "judgment", "alternatives": [
        {"option": "attendre un historique", "rejected_because": "premier footing"}]})
    monkeypatch.setattr("sys.argv", ["cycle", "start", "--km", "12", "--long-km", "5",
                                     "--decision", decision, "--date", "2030-03-10"])
    assert cycle.main() == 0
    assert "Départ déclaré : 12 km par semaine" in capsys.readouterr().out
    state.materialize_intelligence(sunday)
    found = store.active_cycle()
    assert found is not None and found.trame.weeks[0].volume_km == pytest.approx(12.0)
    for back in range(1, 5):
        day = dt.date(2030, 3, 6) - dt.timedelta(weeks=back)
        store.add_observation({
            "occurred_on": day, "kind": "easy", "idempotency_key": f"run:{day}",
            "measurements": {"distance_km": {"state": "known", "value": 8.0},
                             "duration_s": {"state": "known", "value": 2880}}})
    monkeypatch.setattr("sys.argv", ["cycle", "start", "--km", "12", "--long-km", "5",
                                     "--decision", decision, "--date", "2030-03-10"])
    with pytest.raises(InputError, match="has run a volume"):
        cycle.main()


def test_a_first_revision_keeps_its_draft_and_the_vault_projects_the_version(store, tmp_path,
                                                                              monkeypatch,
                                                                              capsys):
    from test_weekly_plan import revision, session

    from redline.cli import week_plan
    from redline.storage import projector
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    kept = {"revision": 1, "sessions": []}
    store.append_plan_revision("2030-W12", revision(
        computed_at="2030-03-15T19:10:00+01:00", draft=kept,
        sessions=[session("w12-mar-ef", date="2030-03-19")]))
    assert store.load_plan("2030-W12")["revisions"][-1]["draft"] == kept
    projector.project_cycle(store, tmp_path)
    note = (tmp_path / "coaching" / "current-plan.md").read_text()
    assert note.startswith("# Plan en cours") and "| 2030-W12 | générale |" in note
    assert "reps=" not in note and " × " in note, "doses in words, as the Plan screen says"
    monkeypatch.setattr("redline.storage.open_store", lambda actor: store)
    monkeypatch.setattr("sys.argv", ["week-plan", "draft", "--week", "2030-W13"])
    assert week_plan.main() == 0
    drafted = json.loads(capsys.readouterr().out)
    assert drafted["revision"] == 1 and drafted["volume_target_km"] > 0
    monkeypatch.setattr("sys.argv", ["week-plan", "draft", "--week", "2030-W40"])
    from redline.model.errors import InputError
    with pytest.raises(InputError, match="no cycle version holds"):
        week_plan.main()


def _taken(store, on=dt.date(2030, 6, 30)):
    """The goal, the general preparation, then a preparation proposed and taken."""
    _goal(store, on)
    _apply(store, _general("2030-W10"), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    with store.database.transaction() as connection:
        proposed = store.propose_cycle_in(connection, _proposal_trame(), {"by": "judgment"},
                                          "half", NOW + dt.timedelta(days=7))
        return store.take_cycle_in(connection, proposed.id, NOW)


def _cause(store, version_id) -> dict:
    with store.database.engine.connect() as connection:
        return connection.execute(sa.select(cycle_versions.c.cause).where(
            cycle_versions.c.id == version_id)).scalar_one()


def test_a_replan_is_the_preparation_s_next_version_and_supersedes_it_once_taken(store):
    first = _taken(store)
    assert first.cause == CycleCause.CREATE and first.version == 1
    with store.database.transaction() as connection:
        replan = store.propose_cycle_in(connection, _proposal_trame(), {"by": "judgment"},
                                        "half", NOW + dt.timedelta(days=7),
                                        fallen=["volume_held", "goal"])
        assert (replan.cycle_key, replan.version) == (first.cycle_key, 2)
        taken = store.take_cycle_in(connection, replan.id, NOW)
    assert taken is not None and taken.cause == CycleCause.REPLAN
    assert _cause(store, replan.id) == {"kind": "replan", "fallen": ["goal", "volume_held"]}
    assert store.cycle_version(first.id).state == "superseded"


def test_the_planner_asks_once_for_the_review_a_moved_race_calls_for(store):
    taken = _taken(store)
    state = PostgresStateStore(store.database)

    def replans() -> list[dict]:
        return [job for job in state.proactive.jobs()
                if job["id"].startswith(f"plan-review:{taken.id}:")]

    state.materialize_intelligence(NOW)
    assert replans() == [], "a preparation whose hypotheses hold asks nothing"
    _goal(store, dt.date(2030, 7, 7))
    state.materialize_intelligence(NOW)
    state.materialize_intelligence(NOW)
    [job] = replans()
    assert job["id"] == f"plan-review:{taken.id}:goal" and job["detail"] == "Semi"
    state.proactive.complete_job(job["id"])
    with store.database.transaction() as connection:
        connection.execute(sa.text("DELETE FROM redline.proactive_jobs"))
    state.materialize_intelligence(NOW + dt.timedelta(days=1))
    assert replans() == [], "a replan reviewed is never asked again for the same set"


def _ruled_general() -> generator.Trame:
    """A general block generated as the planner does, with the rulebook's rule n1."""
    inputs = generator.Inputs("2030-W12", 40, 14, 50, 10, 10, qualities_max=1)
    return generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN), inputs, CATALOGUE)


def test_a_week_that_starts_without_a_plan_gets_the_engine_s_draft_once(store):
    _apply(store, _ruled_general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    state = PostgresStateStore(store.database)
    monday = dt.datetime(2030, 3, 18, 6, tzinfo=dt.UTC)
    state.materialize_intelligence(monday)
    plan = store.load_plan("2030-W12")
    assert plan is not None
    [revision] = plan["revisions"]
    assert revision["decision"] == {"by": "engine", "alternatives": []}
    assert revision["sessions"] == revision["draft"]["sessions"]
    assert revision["volume_target_km"] > 0
    state.materialize_intelligence(monday + dt.timedelta(hours=6))
    assert len(store.load_plan("2030-W12")["revisions"]) == 1, "written once"
    assert store.load_plan("2030-W13") is None, "only the week that started"


def test_a_draft_the_increase_guard_refuses_leaves_the_week_to_its_repair(store, caplog):
    from test_weekly_plan import revision, session
    _apply(store, _ruled_general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    store.append_plan_revision("2030-W11", revision(
        computed_at="2030-03-10T19:10:00+01:00",
        sessions=[session("w11-mar-ef", date="2030-03-12")]))
    state = PostgresStateStore(store.database)
    monday = dt.datetime(2030, 3, 18, 6, tzinfo=dt.UTC)
    state.materialize_intelligence(monday)
    state.materialize_intelligence(monday + dt.timedelta(hours=1))
    assert store.load_plan("2030-W12") is None, "a rise no challenged prediction allows"
    assert [job for job in state.proactive.jobs(active_only=True)
            if job["kind"] == "missed_session"], "the rest of the pass is written"
    refused = [record for record in caplog.records
               if "draft of 2030-W12 was refused" in record.getMessage()]
    assert len(refused) == 1, "logged once per week"


def test_a_cause_that_fails_is_rolled_back_alone(store, monkeypatch):
    _apply(store, _ruled_general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(PostgresStateStore, "_materialize_gear", staticmethod(broken))
    PostgresStateStore(store.database).materialize_intelligence(
        dt.datetime(2030, 3, 18, 6, tzinfo=dt.UTC))
    assert store.load_plan("2030-W12") is not None, "the causes after it still run"


def test_a_week_the_coach_wrote_is_left_to_the_coach(store):
    from test_weekly_plan import revision, session
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    store.append_plan_revision("2030-W12", revision(
        computed_at="2030-03-17T19:10:00+01:00",
        sessions=[session("w12-mar-ef", date="2030-03-19")]))
    PostgresStateStore(store.database).materialize_intelligence(
        dt.datetime(2030, 3, 18, 6, tzinfo=dt.UTC))
    [kept] = store.load_plan("2030-W12")["revisions"]
    assert (kept.get("decision") or {}).get("by") != "engine"


def test_a_general_block_older_than_the_engine_holds_is_written_anew_once(store):
    import dataclasses
    old = _apply(store, dataclasses.replace(_general("2030-W10"), generation=0),
                 CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    state = PostgresStateStore(store.database)
    state.materialize_intelligence(NOW)
    found = store.active_cycle()
    assert found.trame.generation == generator.PLAN_GENERATION
    assert (found.cycle_key, found.version, found.cause) == (old.cycle_key, 2,
                                                               CycleCause.REPLAN)
    assert found.level == GeneralLevel.MAINTAIN and found.trame.weeks[0].label == "2030-W12"
    assert _cause(store, found.id) == {"kind": "replan", "fallen": ["plan_generation"]}
    assert [job for job in state.proactive.jobs(active_only=True)
            if job["kind"] == "cycle_transition"]
    state.materialize_intelligence(NOW)
    assert store.active_cycle().id == found.id, "written anew once"


def test_a_preparation_older_than_the_engine_holds_is_replanned_with_its_levers(store):
    import dataclasses
    _goal(store)
    _apply(store, _general("2030-W10"), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    old_trame = dataclasses.replace(_proposal_trame(), generation=0)
    with store.database.transaction() as connection:
        proposed = store.propose_cycle_in(connection, old_trame, {"by": "judgment"}, "half",
                                          NOW + dt.timedelta(days=7))
        old = store.take_cycle_in(connection, proposed.id, NOW)
    PostgresStateStore(store.database).materialize_intelligence(NOW)
    found = store.active_cycle()
    assert found.kind == CycleKind.PREPARATION and found.race_key == "half"
    assert (found.cycle_key, found.cause) == (old.cycle_key, CycleCause.REPLAN)
    assert found.trame.generation == generator.PLAN_GENERATION
    assert (found.trame.candidate, found.trame.levers) == (old.trame.candidate,
                                                           old.trame.levers)
    assert all(key.session_type is not None for key in found.trame.keys
               if key.role not in ("test", "first"))


def _ran(store, distance_km=150):
    """A race run on the Sunday before 2030-W10: past the vault's last anchor, two weeks."""
    for state in ("active", "run"):
        write(store, commands.DEADLINE_UPSERT, {
            "deadline_key": "long", "due_on": dt.date(2030, 3, 3), "item": "Long",
            "fact_owner": "test", "kind": "race", "priority": "b", "race_state": state,
            "athlete_label": "Long", "context": {"distance_km": distance_km}})


def _older_recovery(weeks: int, origin: str) -> generator.Trame:
    """A recovery an older engine wrote, `weeks` long."""
    import dataclasses
    vault = cycle_templates.load(paths.vault_root())
    template = dataclasses.replace(vault.recovery_after(150),
                                   weeks=cycle_templates.Range(weeks, weeks))
    trame = generator.recovery(template, _inputs(origin))
    return dataclasses.replace(trame, generation=6)


def test_a_recovery_an_older_engine_wrote_longer_takes_the_weeks_now_written(store):
    _ran(store)
    old = _apply(store, _older_recovery(4, "2030-W11"), CycleCause.TRANSITION, race_key="long")
    assert old.last_week == "2030-W14"
    PostgresStateStore(store.database).materialize_intelligence(NOW)
    found = store.active_cycle()
    assert (found.cycle_key, found.version, found.cause) == (old.cycle_key, 2,
                                                               CycleCause.REPLAN)
    [week] = found.trame.weeks
    assert (week.label, week.long_run_km) == ("2030-W12", 0), "two weeks from W11, no long run"
    assert store.cycle_for_week("2030-W11").id == old.id, "the week run stays where it was"


def test_a_recovery_the_running_engine_has_closed_gives_way_to_the_general(store):
    _ran(store)
    old = _apply(store, _older_recovery(3, "2030-W10"), CycleCause.TRANSITION, race_key="long")
    assert old.last_week == "2030-W12"
    PostgresStateStore(store.database).materialize_intelligence(NOW)
    found = store.active_cycle()
    assert found.kind == CycleKind.GENERAL and found.cycle_key != old.cycle_key
    assert (found.cause, found.trame.weeks[0].label) == (CycleCause.TRANSITION, "2030-W12")


def test_a_forecast_that_fails_leaves_the_transition_written_before_it(store, monkeypatch,
                                                                       caplog):
    from redline.storage.repository.cycles import Cycles
    written = Cycles.forecast_cycles_in

    def failing(self, connection, chain, anchor, **kwargs):
        written(self, connection, chain, anchor, **kwargs)
        raise IndexError("a forecast without a week")

    monkeypatch.setattr(Cycles, "forecast_cycles_in", failing)
    _ran(store)
    old = _apply(store, _older_recovery(3, "2030-W10"), CycleCause.TRANSITION, race_key="long")
    PostgresStateStore(store.database).materialize_intelligence(NOW)
    found = store.active_cycle()
    assert found.kind == CycleKind.GENERAL and found.cycle_key != old.cycle_key, (
        "the transition stands")
    assert store.forecasts() == [], "what the forecast wrote is rolled back with it"
    assert "could not be written" in caplog.text


def _forecast(store, chain, anchor="a"):
    with store.database.transaction() as connection:
        return store.forecast_cycles_in(connection, chain, anchor, actor="test")


def test_forecasts_are_never_in_force_and_give_way_when_written_anew(store):
    active = _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    later = [Forecast(_general("2030-W20"), CycleCause.BLOCK_END, GeneralLevel.MAINTAIN),
             Forecast(_general("2030-W16"), CycleCause.BLOCK_END, GeneralLevel.MAINTAIN)]
    first = _forecast(store, later)
    assert [version.trame.weeks[0].label for version in store.forecasts()] == [
        "2030-W16", "2030-W20"], "in their order"
    assert {version.state for version in first} == {"forecast"}
    with store.database.engine.connect() as connection:
        anchors = connection.execute(sa.select(cycle_versions.c.forecast_anchor).where(
            cycle_versions.c.state == "forecast")).scalars().all()
    assert set(anchors) == {"a"}
    assert store.active_cycle() == active
    assert store.cycle_for_week("2030-W16") is None, "a forecast holds no week"
    again = _forecast(store, later[:1], anchor="b")
    assert [version.id for version in store.forecasts()] == [again[0].id]
    assert [state for _, state in _states(store)] == [
        "active", "superseded", "superseded", "forecast"]


def test_a_forecast_only_ever_gives_way(store):
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    _forecast(store, [Forecast(_general("2030-W16"), CycleCause.BLOCK_END,
                               GeneralLevel.MAINTAIN)])
    with store.database.engine.begin() as connection, pytest.raises(
            sa.exc.DBAPIError, match="does not move from forecast to active"):
        connection.execute(sa.text("UPDATE redline.cycle_versions SET state = 'active' "
                                   "WHERE state = 'forecast'"))
    with store.database.engine.begin() as connection, pytest.raises(
            sa.exc.IntegrityError, match="ck_cycle_versions_forecast"):
        connection.execute(sa.text(
            "INSERT INTO redline.cycle_versions (id, athlete_id, cycle_key, version, kind, "
            "level, state, starts_on, ends_on, template, hypotheses, cause) SELECT "
            "gen_random_uuid(), athlete_id, gen_random_uuid(), 1, kind, level, 'forecast', "
            "starts_on, ends_on, template, hypotheses, cause FROM redline.cycle_versions "
            "WHERE state = 'active'"))


def test_a_cycle_opens_in_place_of_its_forecast_and_the_others_give_way(store):
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    recovery = generator.recovery(TEMPLATES.recovery_after(10), _inputs("2030-W20"))
    [block, _] = _forecast(store, [
        Forecast(_general("2030-W16"), CycleCause.BLOCK_END, GeneralLevel.MAINTAIN),
        Forecast(recovery, CycleCause.TRANSITION)])
    opened = _apply(store, _general("2030-W16"), CycleCause.BLOCK_END,
                    level=GeneralLevel.MAINTAIN)
    assert opened.forecast_id == block.id and store.forecasts() == []
    unforeseen = _apply(store, recovery, CycleCause.TRANSITION)
    assert unforeseen.forecast_id is None, "its forecast gave way with the block"


def test_a_proposal_and_a_take_drop_the_forecasts(store):
    _apply(store, _general(), CycleCause.MIGRATION, level=GeneralLevel.MAINTAIN)
    write(store, commands.DEADLINE_UPSERT, {
        "deadline_key": "half", "due_on": dt.date(2030, 6, 1), "item": "Semi",
        "fact_owner": "test", "kind": "race", "priority": "a", "race_state": "active",
        "context": {"distance_km": 21.1, "terrain": "road"}})
    template = TEMPLATES.preparation_for(21.1, "road")
    trame = generator.candidates(template, generator.Goal(dt.date(2030, 6, 1), 21.1),
                                 _inputs("2030-W12"), CATALOGUE)[1]
    general = Forecast(_general("2030-W16"), CycleCause.BLOCK_END, GeneralLevel.MAINTAIN)
    _forecast(store, [general])
    with store.database.transaction() as connection:
        proposed = store.propose_cycle_in(connection, trame, {"by": "test"}, "half",
                                          NOW + dt.timedelta(days=7), actor="test")
    assert store.forecasts() == []
    _forecast(store, [general], anchor="b")
    with store.database.transaction() as connection:
        assert store.take_cycle_in(connection, proposed.id, NOW, actor="test") is not None
    assert store.forecasts() == []


def test_the_planner_forecasts_the_cycles_to_come_once_per_anchor(store):
    state = PostgresStateStore(store.database)
    state.materialize_intelligence(NOW)
    takeover = store.active_cycle()
    forecast = store.forecasts()
    assert forecast and forecast[0].trame.weeks[0].label == "2030-W16"
    assert {version.kind for version in forecast} == {CycleKind.GENERAL}
    assert forecast[-1].trame.weeks[-1].label >= "2030-W19", "to the horizon"
    state.materialize_intelligence(NOW)
    assert [version.id for version in store.forecasts()] == [
        version.id for version in forecast], "kept while what it follows holds"
    write(store, commands.DEADLINE_UPSERT, {
        "deadline_key": "half", "due_on": dt.date(2030, 9, 1), "item": "Semi",
        "fact_owner": "test", "kind": "race", "priority": "a", "race_state": "active",
        "context": {"distance_km": 21.1, "terrain": "road"}})
    state.materialize_intelligence(NOW)
    *general, preparation = store.forecasts()
    assert preparation.kind == CycleKind.PREPARATION and preparation.race_key == "half"
    assert preparation.trame.candidate == "balanced"
    assert preparation.trame.weeks[-1].label == "2030-W35"
    assert general and general[-1].trame.weeks[-1].label < preparation.trame.weeks[0].label
    assert store.active_cycle() == takeover
