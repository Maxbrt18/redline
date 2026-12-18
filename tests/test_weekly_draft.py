"""The draft of a week: the engine's revision from the cycle version, which always passes
the gate, and which the coach amends with evidence."""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest
import trajectory
from conftest import CATALOGUE

from redline.analysis import reorganize, weekly_draft
from redline.coach.fr import plan as text
from redline.model import iso_week, session_kinds, session_types
from redline.model import plan_generator as generator
from redline.model.plan_generator import Key, StrengthWeek
from redline.model.program import Program
from redline.model.vocabulary import (
    DayKind,
    KeyRole,
    PlanPhase,
    SessionIntent,
    SessionStatus,
    SlotRole,
    StrengthDose,
    StrengthTrait,
)
from redline.model.week_days import Day, Request
from redline.model.weekly_plan import QualityHold, draft_change_errors, is_quality, pain_rule_errors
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
                         if any(key.role == "key" for key in store.cycle.keys_of(w.label))
                         and not any(key.role == KeyRole.TEST
                                     for key in store.cycle.keys_of(w.label)))
    found = weekly_draft.frame(store, label, iso_week.monday(label) - dt.timedelta(days=1))
    assert found is not None
    return store, found


def test_a_quality_session_inside_a_hold_is_written_cancelled_with_the_hold_s_fact():
    store, _ = _frame()
    _, found = _frame(next(key.week for key in store.cycle.trame.keys
                           if key.workout in session_kinds.QUALITY))
    monday = iso_week.monday(found.week)
    hold = QualityHold("n3", monday, monday + dt.timedelta(days=13),
                       "observation: wake trace above base (rule n3)")
    held = dataclasses.replace(found, holds=(hold,))
    stamp = f"{monday.isoformat()}T00:10:00+01:00"
    free, drafted = weekly_draft.draft(found, stamp), weekly_draft.draft(held, stamp)
    quality = [session for session in drafted["sessions"] if is_quality(session)]
    assert quality and all(session["status"] == SessionStatus.CANCELLED for session in quality)
    assert hold.fact in drafted["evidence"]
    assert not pain_rule_errors(drafted, [hold], []), "the gate takes the draft"
    assert drafted["volume_target_km"] < free["volume_target_km"], \
        "a cancelled session carries no volume"


def test_the_planner_writes_a_session_dated_before_its_day_cancelled():
    _, found = _frame()
    tuesday = iso_week.monday(found.week) + dt.timedelta(days=1)
    drafted = weekly_draft.draft(found, f"{tuesday.isoformat()}T00:10:00+01:00")
    written = weekly_draft.without_past(drafted, tuesday)
    past = [session for session in written["sessions"] if session["date"] < tuesday.isoformat()]
    assert past and all(session["status"] == SessionStatus.CANCELLED for session in past)
    assert any(evidence.startswith(past[0]["title"]) for evidence in written["evidence"])
    assert written["volume_target_km"] == drafted["volume_target_km"]
    assert weekly_draft.without_past(drafted, iso_week.monday(found.week)) is drafted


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
        written = [session for session in drafted["sessions"] if session["kind"] == "run"]
        fewer = runs - len(written)
        assert fewer >= 0, "never more than the runs a week it was shaped on"
        assert (fewer == 0) != any(line.startswith(f"Sorties : {fewer} de moins")
                                   for line in drafted["evidence"]), \
            "a run fewer is said, and only then"
        assert all(session["distance_target_km"] >= found.easy_min_km for session in written
                   if session["workout"] == "easy"
                   and session["distance_target_km"] != found.short_jog_km), \
            "no easy run under the minimum but the short jog the template declares"


def test_the_easy_runs_stay_above_the_rulebook_s_minimum_one_run_fewer_when_they_cannot():
    _, found = _frame()
    roomy = dataclasses.replace(found, runs=4, easy_min_km=0.0)
    tight = dataclasses.replace(found, runs=4, easy_min_km=found.bound.volume_km)
    assert len([s for s in weekly_draft.draft(roomy, STAMP)["sessions"] if s["kind"] == "run"]) == 4
    drafted = weekly_draft.draft(tight, STAMP)
    assert not [s for s in drafted["sessions"] if s["workout"] in ("easy", "strides")]
    assert any(line.startswith("Sorties :") for line in drafted["evidence"])


def test_without_strength_in_its_week_the_strength_of_the_week_before_is_carried():
    _, found = _frame()
    monday = iso_week.monday(found.week) - dt.timedelta(days=7)
    strength = {"id": "w-mar-renfo-a", "title": "Renfo A", "date": (monday + dt.timedelta(days=1)).isoformat(),
                "kind": "strength", "workout": "strength", "routine": "a", "status": "planned",
                "demanding": False, "strength": {}, "sources": ["[[strength]]"]}
    unsaid = dataclasses.replace(found.bound, strength=None)
    drafted = weekly_draft.draft(dataclasses.replace(found, bound=unsaid, strength=(strength,)),
                                 STAMP)
    [carried] = [session for session in drafted["sessions"] if session["kind"] == "strength"]
    assert carried["routine"] == "a" and carried["id"].startswith(found.week.lower())


def test_the_race_week_runs_the_race():
    _, found = _frame()
    race_day = iso_week.monday(found.week) + dt.timedelta(days=6)
    drafted = weekly_draft.draft(dataclasses.replace(found, race=(race_day, 21.1, "Semi")), STAMP)
    assert [session["workout"] for session in drafted["sessions"]].count("race") == 1
    assert "long" not in [session["workout"] for session in drafted["sessions"]]


def test_the_race_takes_nothing_from_the_easy_runs_of_its_week():
    """The trame's volume of a race week leaves the race aside, as the taper does: the
    easy runs share what the other sessions leave of it, and so does the target."""
    _, found = _frame()
    race_day = iso_week.monday(found.week) + dt.timedelta(days=6)
    raced = weekly_draft.draft(dataclasses.replace(found, race=(race_day, 21.1, "Semi")), STAMP)
    plain = weekly_draft.draft(dataclasses.replace(
        found, bound=dataclasses.replace(found.bound, long_run_km=0.0)), STAMP)

    def easy_km(drafted):
        return sum(session["distance_target_km"] for session in drafted["sessions"]
                   if session["workout"] in ("easy", "strides"))

    # The race holds one of the week's runs: one easy run fewer, the same kilometres.
    assert easy_km(raced) == pytest.approx(easy_km(plain), abs=1.0) and easy_km(raced) > 0
    besides = sum(session["distance_target_km"] for session in raced["sessions"]
                  if session["kind"] == "run" and session["workout"] != "race")
    assert raced["volume_target_km"] == round(min(found.bound.volume_km, besides), 1)


@pytest.mark.parametrize("offset", range(7))
def test_the_race_keeps_its_day_whatever_the_placement_prefers(offset):
    _, found = _frame()
    race_day = iso_week.monday(found.week) + dt.timedelta(days=offset)
    drafted = weekly_draft.draft(dataclasses.replace(found, race=(race_day, 21.1, "Semi")), STAMP)
    [race] = [session for session in drafted["sessions"] if session["workout"] == "race"]
    assert race["date"] == race_day.isoformat()


def _strength(drafted):
    return [session for session in drafted["sessions"] if session["kind"] == "strength"]


def _checked(store, found, monkeypatch):
    """The draft of `found`, which the gate keeps as the draft of its week."""
    monkeypatch.setattr(weekly_draft, "frame", lambda *_: found)
    drafted = weekly_draft.draft(found, STAMP)
    warned: list[str] = []
    plan_revision.checked(store, found.week, {**drafted, "decision": JUDGMENT}, None,
                          stamp=STAMP, warn=warned.append)
    assert not warned
    return drafted


def test_the_week_serves_the_strength_its_trame_gives_it_without_the_week_before(monkeypatch):
    store, found = _frame()
    assert found.bound.strength == StrengthWeek(2, StrengthDose.FULL)
    drafted = _checked(store, dataclasses.replace(found, strength=(), reintroduce=False),
                       monkeypatch)
    first, second = _strength(drafted)
    assert first["routine"] == second["routine"] == "a", "full is served with routine a"
    assert first["strength"] == {}, "the first session keeps everything, its plyometrics too"
    assert second["strength"] == {"drop": ["plyometrics"]}, "one session a week jumps"
    assert not [line for line in drafted["evidence"] if line.startswith("Renfo")], \
        "nothing reduced, nothing to say of the strength"


def test_after_days_without_strength_the_first_session_comes_back_reduced_without_damage(monkeypatch):
    store, found = _frame()
    assert found.reintroduce and found.last_strength is None, "the ledger holds no strength"
    drafted = _checked(store, found, monkeypatch)
    first, second = _strength(drafted)
    assert first["strength"] == {"half_dose": True,
                                 "drop": ["bulgarian-split-squat", "plyometrics"]}
    assert second["strength"] == {}, "the plyometrics of the week go to the next session"
    assert text.DRAFT_STRENGTH_FIRST in drafted["evidence"]


def test_the_ledger_says_when_strength_comes_back():
    store = _lived()
    label = next(w.label for w in store.cycle.trame.weeks
                 if any(key.role == "key" for key in store.cycle.keys_of(w.label)))
    monday = iso_week.monday(label)
    store.observations.append({"occurred_on": monday - dt.timedelta(days=3),
                               "kind": "strength", "note": "", "measurements": {}})
    recent = weekly_draft.frame(store, label, monday - dt.timedelta(days=1))
    assert recent.last_strength == monday - dt.timedelta(days=3) and not recent.reintroduce
    store.observations[-1]["occurred_on"] = monday - dt.timedelta(days=20)
    stale = weekly_draft.frame(store, label, monday - dt.timedelta(days=1))
    assert stale.reintroduce
    assert weekly_draft.draft(stale, STAMP)["evidence"][1] == text.DRAFT_STRENGTH_BACK.format(
        day=monday - dt.timedelta(days=20))


def test_a_reduced_week_serves_one_set_fewer_and_drops_the_traits_its_phase_drops(monkeypatch):
    store, found = _frame()
    taper = StrengthWeek(1, StrengthDose.REDUCED, (StrengthTrait.ECCENTRIC,))
    drafted = _checked(store, dataclasses.replace(
        found, bound=dataclasses.replace(found.bound, strength=taper), reintroduce=False), monkeypatch)
    [session] = _strength(drafted)
    assert session["strength"] == {"half_dose": True, "drop": ["bulgarian-split-squat"]}


def test_a_minimal_week_serves_its_own_routine_and_reintroduction_never_raises_it(monkeypatch):
    store, found = _frame()
    minimal = StrengthWeek(1, StrengthDose.MINIMAL)
    drafted = _checked(store, dataclasses.replace(
        found, bound=dataclasses.replace(found.bound, strength=minimal)), monkeypatch)
    [session] = _strength(drafted)
    assert session["routine"] == "assimilation" and session["strength"] == {}


def test_no_strength_session_goes_in_the_days_the_taper_keeps_before_the_race():
    _, found = _frame()
    monday = iso_week.monday(found.week)
    until = monday + dt.timedelta(days=2)
    drafted = weekly_draft.draft(dataclasses.replace(found, strength_until=until), STAMP)
    assert _strength(drafted), "a session still fits before the cut"
    assert all(session["date"] <= until.isoformat() for session in _strength(drafted))
    before = dataclasses.replace(found, strength_until=monday - dt.timedelta(days=1))
    assert _strength(weekly_draft.draft(before, STAMP)) == []


def test_a_strength_session_the_days_cannot_hold_is_named_in_the_evidence():
    _, found = _frame()
    until = iso_week.monday(found.week)
    drafted = weekly_draft.draft(dataclasses.replace(found, strength_until=until), STAMP)
    assert len(_strength(drafted)) == 1
    [dropped] = [line for line in drafted["evidence"] if line.startswith("Placement")]
    assert f"({found.week.lower()}-strength-2)" in dropped


def test_a_program_without_serve_carries_the_week_before():
    _, found = _frame()
    bare = Program(found.program.exercises, found.program.sessions, found.program.placement)
    drafted = weekly_draft.draft(dataclasses.replace(found, program=bare, strength=()), STAMP)
    assert _strength(drafted) == []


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
        if session["kind"] == "strength":
            continue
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




def test_a_recovery_week_drafts_easy_runs_only_none_past_its_longest():
    _, found = _frame()
    week = generator.Week(found.week, PlanPhase.RECOVERY, False, 30.0, 0.0, 0, run_km_max=7.0)
    recovery = dataclasses.replace(found, bound=week, keys=(), runs=3, short_jog_km=None,
                                   race=None, strength=())
    sessions = [session for session in weekly_draft.draft(recovery, STAMP)["sessions"]
                if session["kind"] == "run"]
    assert {session["workout"] for session in sessions} == {"easy"}, "no long run"
    assert all(session["distance_target_km"] <= 7 for session in sessions)
    assert len(sessions) == 5, "more runs rather than one past its longest"


# ------------------------------------------------------------------ the easy runs first


def _week_of(runs=6, open_days=(1, 2, 3, 4, 5, 6, 7), *, phase=PlanPhase.DEVELOPMENT,
             portion=False, anchor=False, volume=50.0):
    """A week of `runs` runs on the ISO weekdays `open_days`: a hard session (flagship when
    `anchor`), the easier threshold, the reminder, a long run ending on a portion when
    `portion`."""
    store, found = _frame()
    week = found.week
    hard = _key(week, 1, "threshold", "threshold-5min", SlotRole.HARD, SessionIntent.THRESHOLD)
    if anchor:
        hard = dataclasses.replace(hard, role=KeyRole.FLAGSHIP)
    keys = (hard,
            _key(week, 2, "threshold", "s1-repetitions", SlotRole.MODERATE,
                 SessionIntent.FIRST_THRESHOLD),
            _key(week, 3, "strides", "short-hills", SlotRole.REMINDER, SessionIntent.SPEED))
    segment = next(week.segment for week in store.cycle.trame.weeks if week.segment)
    dates = iso_week.dates(week)
    request = Request({date: Day(date, DayKind.OFF) for date in dates
                       if date.isoweekday() not in open_days}, {})
    return dataclasses.replace(
        found, keys=keys, runs=runs, short_jog_km=None, strength=(), firsts=(),
        request=request, race=None,
        bound=dataclasses.replace(found.bound, phase=phase, deload=False, volume_km=volume,
                                  long_run_km=15.0, segment=segment if portion else None),
        rules=reorganize.Rules(long_run_weekdays=(6, 7), hard_before_long=True))


def _runs(drafted):
    return [session for session in drafted["sessions"]
            if session["kind"] == "run" and session["status"] != SessionStatus.CANCELLED]


def _quality(drafted):
    return [session for session in _runs(drafted) if is_quality(session)]


def _long(drafted):
    return next(session for session in _runs(drafted) if session["workout"] == "long")


def test_a_week_of_four_open_days_writes_one_quality_and_keeps_its_easy_runs():
    drafted = weekly_draft.draft(_week_of(open_days=(2, 4, 5, 7)), STAMP)
    assert len(_quality(drafted)) == 1 and _quality(drafted)[0]["key_position"] == 1, \
        "the easier threshold goes first"
    assert any(session["workout"] in ("easy", "strides") for session in _runs(drafted))
    assert {dt.date.fromisoformat(session["date"]).isoweekday()
            for session in drafted["sessions"]} <= {2, 4, 5, 7}, "never a closed day"
    assert any(line.startswith("Seuil : remplacée par du facile") for line in
               drafted["evidence"])


def test_six_open_days_keep_both_qualities_beside_an_easy_long_run():
    drafted = weekly_draft.draft(_week_of(), STAMP)
    assert len(_quality(drafted)) == 2 and "portion_km" not in _long(drafted)


def test_beside_a_long_run_finish_the_specific_block_keeps_the_finish_development_the_threshold():
    specific = weekly_draft.draft(_week_of(phase=PlanPhase.SPECIFIC, portion=True), STAMP)
    assert [session["key_position"] for session in _quality(specific)] == [1]
    assert _long(specific).get("portion_km"), "the long run carries the specific work"
    assert text.DRAFT_LONG_CARRIES.format(title="Seuil") in specific["evidence"]
    development = weekly_draft.draft(_week_of(portion=True), STAMP)
    assert len(_quality(development)) == 2
    assert "portion_km" not in _long(development), "the threshold carries the week's work"
    assert text.DRAFT_SECOND_KEEPS in development["evidence"]


def test_a_flagship_session_runs_alone_beside_an_easy_long_run():
    drafted = weekly_draft.draft(_week_of(phase=PlanPhase.SPECIFIC, portion=True, anchor=True),
                                 STAMP)
    assert [session["key_position"] for session in _quality(drafted)] == [1]
    assert "portion_km" not in _long(drafted)


def test_hills_come_back_to_the_flat_on_fewer_runs_than_their_type_asks():
    def reminder(frame):
        return next(session for session in _runs(weekly_draft.draft(frame, STAMP))
                    if session.get("key_position") == 3)
    assert reminder(_week_of())["session_type"] == "short-hills"
    flat = reminder(_week_of(runs=4, open_days=(2, 4, 6, 7)))
    assert flat["session_type"] == "strides" and flat["level"] == 0


def test_the_easy_runs_share_the_volume_by_tenths_and_never_go_past_it():
    drafted = weekly_draft.draft(_week_of(volume=47.3), STAMP)
    easy = [session["distance_target_km"] for session in _runs(drafted)
            if session["workout"] in ("easy", "strides")]
    summed = sum(session["distance_target_km"] for session in _runs(drafted))
    assert round(summed, 1) <= 47.3 and 47.3 - summed < 0.1
    assert max(easy) - min(easy) <= 0.5, "half kilometres, the rest on the first ones"


def test_the_last_easy_run_takes_its_minimum_from_the_long_run():
    frame = _week_of(runs=3, open_days=(2, 4, 7))
    free = weekly_draft.draft(frame, STAMP)
    without = round(sum(session["distance_target_km"] for session in _runs(free)
                        if session["workout"] != "easy" and session["workout"] != "strides"), 1)
    drafted = weekly_draft.draft(dataclasses.replace(
        frame, bound=dataclasses.replace(frame.bound, volume_km=without + 2)), STAMP)
    easy = [session for session in _runs(drafted) if session["workout"] in ("easy", "strides")]
    assert len(easy) == 1 and easy[0]["distance_target_km"] >= frame.easy_min_km - 0.05
    assert _long(drafted)["distance_target_km"] < 15.0, "the long run gave it its minimum"


def test_a_deload_writes_no_easy_run_under_the_rulebook_s_minimum():
    store, _ = _frame()
    deload = next(week.label for week in store.cycle.trame.weeks if week.deload)
    _, found = _frame(deload)
    runs = _runs(weekly_draft.draft(found, STAMP))
    assert all(session["distance_target_km"] >= found.easy_min_km - 0.05 for session in runs
               if session["workout"] == "easy"
               and session["distance_target_km"] != found.short_jog_km), \
        "the short jog a week of seven runs keeps is short by design"
    assert runs and found.bound.deload


@pytest.mark.parametrize(("store", "week"), list(_drafts()))
def test_no_draft_targets_more_than_its_trame(store, week):
    sunday = iso_week.monday(week) - dt.timedelta(days=1)
    found = weekly_draft.frame(store, week, sunday)
    runs = _runs(weekly_draft.draft(found, STAMP))
    summed = sum(session["distance_target_km"] for session in runs
                 if session["workout"] != "race")
    assert summed <= found.bound.volume_km + weekly_draft.VOLUME_GAP_KM


def test_a_flagship_session_falls_on_a_day_of_its_window():
    store, _ = _frame()
    flagship = next(key for key in store.cycle.trame.keys if key.role == KeyRole.FLAGSHIP)
    _, found = _frame(flagship.week)
    first, last = session_types.window_dates(CATALOGUE.named(flagship.session_type),
                                             found.race_on)
    session = next(session for session in weekly_draft.draft(found, STAMP)["sessions"]
                   if session.get("key_position") == flagship.position)
    assert first.isoformat() <= session["date"] <= last.isoformat()


def test_a_session_of_a_window_no_open_day_holds_is_left_out_and_said():
    store, _ = _frame()
    flagship = next(key for key in store.cycle.trame.keys if key.role == KeyRole.FLAGSHIP)
    _, found = _frame(flagship.week)
    first, last = session_types.window_dates(CATALOGUE.named(flagship.session_type),
                                             found.race_on)
    closed = {date: Day(date, DayKind.OFF) for date in iso_week.dates(found.week)
              if first <= date <= last}
    drafted = weekly_draft.draft(dataclasses.replace(found, request=Request(closed, {})), STAMP)
    assert not any(session.get("key_position") == flagship.position
                   for session in drafted["sessions"])
    assert any("retirée du brouillon" in line and "aucun jour libre" in line
               for line in drafted["evidence"])


def test_a_week_begun_places_nothing_before_the_day_of_writing():
    _, found = _frame()
    wednesday = iso_week.monday(found.week) + dt.timedelta(days=2)
    drafted = weekly_draft.draft(dataclasses.replace(found, first_day=wednesday), STAMP)
    assert all(session["date"] >= wednesday.isoformat() for session in drafted["sessions"])
    assert len(_quality(drafted)) <= 1


def test_a_cancellation_leaving_too_few_days_is_written_and_the_coach_is_told():
    store, found = _frame()
    draft = weekly_draft.draft(found, STAMP)
    key = next(session for session in _quality(draft))
    alone = {**draft, "revision": 2, "sessions": [
        {**session, "status": SessionStatus.CANCELLED}
        if session["kind"] == "run" and session["id"] != key["id"] else session
        for session in draft["sessions"]]}
    warned: list[str] = []
    assert plan_revision.cycle_errors(store, found.week, alone, draft, warned.append) == []
    assert any(line.startswith("Fréquence : 1 séance(s) de qualité sur 1 jour(s)") for line in warned)
    assert plan_revision.cycle_errors(store, found.week, {**alone, "revision": 1}, None,
                                      warned.append), "never so on a first writing"
