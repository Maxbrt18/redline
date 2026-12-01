"""The draft of a week: the engine's revision from the cycle version, which always passes
the gate, and which the coach amends with evidence."""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest
import trajectory
from conftest import CATALOGUE

from redline.analysis import reorganize, weekly_draft
from redline.model import iso_week, session_types
from redline.model.plan_generator import Key
from redline.model.vocabulary import DayKind, KeyRole, SessionIntent, SlotRole
from redline.model.week_days import Day, Request
from redline.model.weekly_plan import draft_change_errors
from redline.service import plan_revision

#: The coach's decision, which the draft leaves to them.
JUDGMENT = {"by": "judgment", "alternatives": [
    {"option": "une semaine plus légère", "rejected_because": "rien ne l'appelle"}]}


def _lived():
    """A preparation lived to its window, each week of it ready to be drafted."""
    return trajectory.simulate(through=trajectory.window_start()).store


def _drafts():
    store = _lived()
    for week in store.cycle.trame.weeks:
        yield pytest.param(store, week.label, id=week.label)


@pytest.mark.parametrize(("store", "week"), list(_drafts()))
def test_every_draft_of_the_preparation_passes_the_gate(store, week):
    sunday = iso_week.monday(week) - dt.timedelta(days=1)
    found = weekly_draft.frame(store, week, sunday)
    assert found is not None
    stamp = f"{sunday.isoformat()}T18:00:00+01:00"
    revision = {**weekly_draft.draft(found, stamp), "decision": JUDGMENT}
    warned: list[str] = []
    plan_revision.checked(store, week, revision, None, stamp=stamp, warn=warned.append)
    assert not warned



STAMP = "2031-01-04T18:00:00+01:00"


def _frame(week=None):
    store = _lived()
    label = week or next(w.label for w in store.cycle.trame.weeks
                         if any(key.role == "key" for key in store.cycle.keys_of(w.label)))
    found = weekly_draft.frame(store, label, iso_week.monday(label) - dt.timedelta(days=1))
    assert found is not None
    return store, found


def test_a_key_session_is_linked_at_the_trame_s_level_or_its_lineage_s_when_lower():
    store, _ = _frame()
    climbed = next(key for key in store.cycle.trame.keys
                   if key.level and key.role == "key" and key.dose is not None)
    _, found = _frame(climbed.week)
    key = next(key for key in found.keys if key.position == climbed.position)
    kind = CATALOGUE.named(key.session_type)

    def drafted(frame):
        return next(session for session in weekly_draft.draft(frame, STAMP)["sessions"]
                    if session.get("key_position") == key.position)

    linked = drafted(found)
    assert linked["workout"] == key.workout and linked["reps"] == key.dose.get("reps")
    assert (linked["session_type"], linked["level"]) == (key.session_type, key.level)
    held = drafted(dataclasses.replace(found, lineages={str(key.intent): 0}))
    assert held["level"] == 0, "the lineage stands lower"
    assert held["reps"] == session_types.size_at(kind, 0, CATALOGUE.levels,
                                                 found.bound.volume_km)
    higher = drafted(dataclasses.replace(found, lineages={str(key.intent): CATALOGUE.levels}))
    assert (higher["level"], higher["reps"]) == (key.level, key.dose.get("reps")), \
        "never above the trame"


def test_a_session_served_in_blocks_carries_its_blocks_and_size_at_its_level():
    store, _ = _frame()
    climbed = next(key for key in store.cycle.trame.keys
                   if key.level and key.role == "key" and key.blocks is not None
                   and key.size is not None)
    _, found = _frame(climbed.week)
    key = next(key for key in found.keys if key.position == climbed.position)
    kind = CATALOGUE.named(key.session_type)

    def drafted(frame):
        return next(session for session in weekly_draft.draft(frame, STAMP)["sessions"]
                    if session.get("key_position") == key.position)

    linked = drafted(found)
    assert "reps" not in linked and linked["size"] == key.size
    assert linked["blocks"] == session_types.payload(key.blocks)
    held = drafted(dataclasses.replace(found, lineages={str(key.intent): 0}))
    size = session_types.size_at(kind, 0, CATALOGUE.levels, found.bound.volume_km)
    assert (held["level"], held["size"]) == (0, size), "the lineage stands lower"
    assert held["blocks"] == session_types.payload(session_types.expand(kind, size))
    assert held["distance_target_km"] <= linked["distance_target_km"]


def test_the_long_run_carries_the_portion_its_week_ends_it_on():
    store, _ = _frame()
    week = next(week for week in store.cycle.trame.weeks if week.segment is not None)
    _, found = _frame(week.label)
    [long_run] = [session for session in weekly_draft.draft(found, STAMP)["sessions"]
                  if session["workout"] == "long"]
    assert (long_run["portion_km"], long_run["portion_domain"]) == (
        week.segment.km, str(week.segment.domain))
    assert long_run.get("portion_rising") is (True if week.segment.rising else None)
    easy = next((week for week in store.cycle.trame.weeks
                 if week.segment is None and week.long_run_km and week.phase != "taper"), None)
    if easy is not None:
        _, plain = _frame(easy.label)
        assert all("portion_km" not in session
                   for session in weekly_draft.draft(plain, STAMP)["sessions"])


def test_a_key_session_s_work_is_estimated_at_its_rendered_pace_its_recoveries_easy():
    store, _ = _frame()
    paced_key = next(key for key in store.cycle.trame.keys
                     if key.role == "key" and key.intensity is not None and key.dose)
    _, found = _frame(paced_key.week)
    key = next(key for key in found.keys if key.position == paced_key.position)

    def km(frame):
        return next(session for session in weekly_draft.draft(frame, STAMP)["sessions"]
                    if session.get("key_position") == key.position)["distance_target_km"]

    reps, seconds = key.dose.get("reps"), key.dose.get("rep_seconds")
    recovery = (reps - 1) * key.dose.get("recovery_seconds")
    assert found.work_paces == {}, "uncalibrated: no pace rendered"
    assert km(found) == round(weekly_draft.AROUND_KEY_KM
                              + (reps * seconds + recovery) / found.easy_pace_s, 1)
    paced = dataclasses.replace(found, work_paces={key.position: 240.0})
    assert km(paced) == round(weekly_draft.AROUND_KEY_KM + reps * seconds / 240
                              + recovery / found.easy_pace_s, 1)


def test_the_long_run_the_easy_runs_and_the_volume_come_from_the_week():
    _, found = _frame()
    for runs in (1, 3):
        drafted = weekly_draft.draft(dataclasses.replace(found, easy_runs=runs, runs=None),
                                     STAMP)
        sessions = drafted["sessions"]
        [long_run] = [session for session in sessions if session["workout"] == "long"]
        assert long_run["distance_target_km"] == found.bound.long_run_km
        easy = [session for session in sessions if session["workout"] in ("easy", "strides")]
        assert 1 <= len(easy) <= runs, "a version without its runs: the week before's"
        assert drafted["volume_target_km"] <= found.bound.volume_km
    for runs in (4, 6):
        drafted = weekly_draft.draft(dataclasses.replace(found, runs=runs), STAMP)
        assert len([session for session in drafted["sessions"]
                    if session["kind"] in ("run", "test")]) == runs, \
            "the runs a week it was shaped on, the calibration test among them"


def test_the_strength_of_the_week_before_is_carried_and_the_race_week_runs_the_race():
    _, found = _frame()
    monday = iso_week.monday(found.week) - dt.timedelta(days=7)
    strength = {"id": "w-mar-renfo-a", "title": "Renfo A", "date": (monday + dt.timedelta(days=1)).isoformat(),
                "kind": "strength", "workout": "strength", "routine": "a", "status": "planned",
                "demanding": False, "strength": {}, "sources": ["[[strength]]"]}
    drafted = weekly_draft.draft(dataclasses.replace(found, strength=(strength,)), STAMP)
    [carried] = [session for session in drafted["sessions"] if session["kind"] == "strength"]
    assert carried["routine"] == "a" and carried["id"].startswith(found.week.lower())
    race_day = iso_week.monday(found.week) + dt.timedelta(days=6)
    drafted = weekly_draft.draft(dataclasses.replace(found, race=(race_day, 21.1, "Semi")), STAMP)
    assert [session["workout"] for session in drafted["sessions"]].count("race") == 1
    assert "long" not in [session["workout"] for session in drafted["sessions"]]


def _amended(draft, **changes):
    current = {**draft, "decision": JUDGMENT, "evidence": [*draft["evidence"], "observation:x"],
               "changes": changes.pop("entries", [])}
    current.update(changes)
    return current


def test_the_first_revision_names_what_it_changes_from_the_draft():
    _, found = _frame()
    draft = weekly_draft.draft(found, STAMP)
    assert draft_change_errors(draft, {**draft, "decision": JUDGMENT}, None) == []
    easy = next(session for session in draft["sessions"] if session["workout"] == "easy")
    shorter = [{**session, "distance_target_km": session["distance_target_km"] - 1}
               if session["id"] == easy["id"] else session for session in draft["sessions"]]
    [missing] = draft_change_errors(draft, _amended(draft, sessions=shorter), None)
    assert f"{easy['id']} differs from the draft" in missing
    entry = {"session_id": easy["id"], "fields": ["distance_target_km"],
             "trigger": "observation:x", "context": "jambes lourdes", "rule": "n2"}
    assert draft_change_errors(draft, _amended(draft, sessions=shorter, entries=[entry]),
                               None) == [], "above the floor, the evidence is enough"


def test_under_the_floor_or_without_a_key_session_a_restriction_is_needed():
    _, found = _frame()
    draft = weekly_draft.draft(found, STAMP)
    easy = next(session for session in draft["sessions"] if session["workout"] == "easy")
    shorter = [{**session, "distance_target_km": 1.0} if session["id"] == easy["id"] else session
               for session in draft["sessions"]]
    entry = {"session_id": easy["id"], "fields": ["distance_target_km"],
             "trigger": "observation:x", "context": "jambes lourdes", "rule": "n2"}
    floor = draft["volume_target_km"]
    [refused] = draft_change_errors(
        draft, _amended(draft, sessions=shorter, entries=[entry],
                        volume_target_km=floor - 5), floor)
    assert "without a typed premise" in refused
    key = next(session for session in draft["sessions"] if session.get("key_position"))
    dropped = [session for session in draft["sessions"] if session["id"] != key["id"]]
    entry = {"session_id": key["id"], "fields": ["removed"], "trigger": "observation:x",
             "context": "douleur", "rule": "n3"}
    [refused] = draft_change_errors(draft, _amended(draft, sessions=dropped, entries=[entry]),
                                    None)
    assert "without a typed premise" in refused


def test_the_gate_keeps_the_draft_with_the_first_revision():
    store, found = _frame()
    draft = weekly_draft.draft(found, STAMP)
    _, current = plan_revision.checked(store, found.week, {**draft, "decision": JUDGMENT},
                                       None, stamp=STAMP, warn=print)
    assert current["draft"]["sessions"] == draft["sessions"]


def test_the_week_of_a_first_time_carries_it_on_its_long_run():
    store = _lived()
    [first] = [key for key in store.cycle.trame.keys if key.role == "first"]
    _, found = _frame(first.week)
    assert found.firsts == ("reconnaissance",)
    drafted = weekly_draft.draft(found, STAMP)
    assert [(session["workout"], session["transition"]) for session in drafted["sessions"]
            if session.get("transition")] == [("long", "reconnaissance")]


# ------------------------------------------------------------------ the method's four weeks


def _key(week, position, workout, slug, role, intent):
    kind = CATALOGUE.named(slug)
    size = session_types.size_at(kind, 0, CATALOGUE.levels, 50)
    return Key(week, position, workout, KeyRole.KEY, session_types.dose(kind, size),
               intent=intent, session_type=slug, level=0, size=size, slot_role=role)


def _shaped(runs, open_days):
    """The draft of a week of `runs` runs on the ISO weekdays `open_days`, the others off:
    a hard session, the easier threshold from five runs, the reminder, the long run; each
    run's role by its weekday."""
    _, found = _frame()
    week = found.week
    keys = [_key(week, 1, "threshold", "threshold-5min", SlotRole.HARD,
                 SessionIntent.THRESHOLD)]
    if runs >= 5:
        keys.append(_key(week, 2, "threshold", "s1-repetitions", SlotRole.MODERATE,
                         SessionIntent.FIRST_THRESHOLD))
    keys.append(_key(week, len(keys) + 1, "strides", "strides", SlotRole.REMINDER,
                     SessionIntent.SPEED))
    dates = iso_week.dates(week)
    request = Request({date: Day(date, DayKind.OFF) for date in dates
                       if date.isoweekday() not in open_days}, {})
    frame = dataclasses.replace(
        found, keys=tuple(keys), runs=runs, short_jog_km=None, strength=(), firsts=(),
        request=request, race=None,
        bound=dataclasses.replace(found.bound, volume_km=60.0, long_run_km=18.0),
        rules=reorganize.Rules(long_run_weekdays=(6, 7), rest_before_long=runs <= 4,
                               hard_before_long=runs >= 4))
    roles = {key.position: str(key.slot_role) for key in keys}
    placed = {}
    for session in weekly_draft.draft(frame, STAMP)["sessions"]:
        role = (roles.get(session.get("key_position"))
                or ("long" if session["workout"] == "long" else "easy"))
        placed[dt.date.fromisoformat(session["date"]).isoweekday()] = role
    return placed


@pytest.mark.parametrize(("runs", "open_days", "week"), [
    (3, (2, 4, 6), {2: "reminder", 4: "hard", 6: "long"}),
    (4, (2, 4, 5, 7), {2: "hard", 4: "reminder", 5: "easy", 7: "long"}),
    (5, (2, 4, 5, 6, 7), {2: "hard", 4: "reminder", 5: "moderate", 6: "easy", 7: "long"}),
    (6, (2, 3, 4, 5, 6, 7), {2: "hard", 3: "easy", 4: "reminder", 5: "moderate", 6: "easy",
                             7: "long"}),
])
def test_the_declared_days_give_the_method_s_week(runs, open_days, week):
    assert _shaped(runs, open_days) == week


