"""A weekly revision held to its week in the cycle version (`redline.model.cycle_gate`)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from conftest import CATALOGUE

from redline.model import cycle_gate, cycle_templates, intensity, iso_week, session_types
from redline.model import plan_generator as generator
from redline.model.cycles import CycleVersion
from redline.model.pacing import Pacing
from redline.model.vocabulary import (
    CycleCause,
    CycleVersionState,
    GeneralLevel,
    OverrideTarget,
    PlanPhase,
    RaceTerrain,
    SessionIntent,
)

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
WEEK = "2030-W49"
INPUTS = generator.Inputs(WEEK, 40, 14, 50, 10, 10, runs_per_week=4)
#: The first threshold at 3.5 m/s: the general key session's band, 95 to 100 % of it.
REFS = intensity.References(first_threshold_mps=3.5)
PACING = Pacing(REFS, TEMPLATES, CATALOGUE)
FAST, SLOW = 1000 / 3.5, 1000 / (3.5 * 0.95)


def _version(trame) -> CycleVersion:
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, trame,
                        CycleCause.TRANSITION)


#: The catalogue without its mixed sessions: the general week's hard slot then serves the
#: first threshold, a dose.
NO_MIXED = dataclasses.replace(CATALOGUE, types=tuple(
    kind for kind in CATALOGUE.types if kind.intent != SessionIntent.MIXED))


def _general_frame(catalogue=NO_MIXED, **kwargs) -> cycle_gate.Frame:
    trame = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN), INPUTS, catalogue)
    version = _version(trame)
    week = version.week(WEEK)
    return cycle_gate.Frame(version, week, PACING, frozenset({"p-step"}), **kwargs)


def _session(id_, workout="easy", **fields):
    kind = "run"
    return {"id": id_, "kind": kind, "workout": workout, "status": "planned",
            "date": "2030-12-04", **fields}


def _revision(volume_km, *sessions, overrides=()):
    found = {"revision": 1, "volume_target_km": volume_km,
             "sessions": list(sessions) or [_session("easy-1", distance_target_km=8)]}
    if overrides:
        found["cycle_overrides"] = [
            {"target": target, "reason": "athlete_choice", "prediction": "p-step",
             **({"session": session} if session else {})} for target, session in overrides]
    return found


def _threshold(**fields):
    """The general week's key session as the trame serves it: 2 x 10 min at level 0."""
    return _session("q-1", "threshold", **{"key_position": 1, "reps": 2, "rep_seconds": 600,
                                           "recovery_seconds": 60,
                                           "session_type": "s1-repetitions", "level": 0,
                                           **fields})


def test_a_week_within_its_bounds_passes_and_a_plan_may_ask_less():
    frame = _general_frame()
    assert cycle_gate.errors(frame, _revision(frame.week.volume_km, _threshold()), None) == []
    assert cycle_gate.errors(frame, _revision(10), None) == []


def test_the_general_preparation_goes_one_ramp_step_beyond_with_an_override():
    frame = _general_frame()
    above = round(frame.week.volume_km * 1.08, 1)
    [refused] = cycle_gate.errors(frame, _revision(above), None)
    assert "above the" in refused and "change the version" in refused
    assert cycle_gate.errors(frame, _revision(above, overrides=[("volume", "")]), None) == []
    beyond = round(frame.week.volume_km * 1.2, 1)
    [refused] = cycle_gate.errors(frame, _revision(beyond, overrides=[("volume", "")]), None)
    assert "an override reaches" in refused


def test_an_override_needs_an_open_prediction_and_never_comes_twice_in_a_row():
    frame = _general_frame(overridden_before=frozenset({(OverrideTarget.VOLUME, "")}))
    above = round(frame.week.volume_km * 1.05, 1)
    revision = _revision(above, overrides=[("volume", "")])
    revision["cycle_overrides"][0]["prediction"] = "p-unknown"
    found = cycle_gate.errors(frame, revision, None)
    assert any("not an open prediction" in line for line in found)
    assert any("never twice in a row" in line for line in found)


def test_an_override_nothing_goes_beyond_is_refused():
    frame = _general_frame()
    [refused] = cycle_gate.errors(frame, _revision(10, overrides=[("volume", "")]), None)
    assert "that nothing goes beyond" in refused


def test_a_preparation_s_bounds_take_no_override():
    template = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
    trame = generator.candidates(template, generator.Goal(dt.date(2031, 3, 30), 21.1),
                                 INPUTS, CATALOGUE)[1]
    version = _version(trame)
    week = trame.weeks[0]
    frame = cycle_gate.Frame(version, week, PACING, frozenset({"p-step"}))
    revision = _revision(round(week.volume_km * 1.05, 1), overrides=[("volume", "")])
    [refused] = cycle_gate.errors(frame, revision, None)
    assert "for the general preparation only" in refused


def test_a_taper_week_is_bounded_by_the_week_before_the_taper():
    template = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
    trame = generator.candidates(template, generator.Goal(dt.date(2031, 3, 30), 21.1),
                                 INPUTS, CATALOGUE)[1]
    version = _version(trame)
    taper = next(week for week in trame.weeks if week.phase == PlanPhase.TAPER)
    before = trame.weeks[trame.weeks.index(taper) - 1]
    frame = cycle_gate.Frame(version, taper, PACING)
    assert taper.volume_km < before.volume_km
    assert cycle_gate.errors(frame, _revision(before.volume_km), None) == [], \
        "its cut is the taper band's"
    assert cycle_gate.errors(frame, _revision(before.volume_km + 1), None)


def test_quality_sessions_keep_to_the_week_s_count_and_key_sessions():
    frame = _general_frame()
    hills = _session("q-2", "hills", reps=6, rep_seconds=60)
    found = cycle_gate.errors(frame, _revision(20, _threshold(), hills), None)
    assert any("2 quality sessions for 1" in line for line in found)
    assert any("hills is not a key session of the week (threshold)" in line for line in found)
    held = _revision(20, _threshold(), hills)
    assert cycle_gate.errors(frame, held, held) == [], "what the week already held is carried"


def test_a_session_runs_its_key_session_within_its_level_one_beyond_with_an_override():
    frame = _general_frame()
    wrong = _session("q-1", "hills", key_position=1, reps=6, rep_seconds=60)
    assert any("runs the key session 1, a threshold, as a hills" in line
               for line in cycle_gate.errors(frame, _revision(20, wrong), None))
    assert "no key session at position 5" in cycle_gate.errors(
        frame, _revision(20, _session("q-1", "threshold", key_position=5)), None)[0]
    assert "name its session_type and level" in cycle_gate.errors(
        frame, _revision(20, _threshold(session_type=None, level=None)), None)[0]
    step = _threshold(level=2, reps=3)
    [refused] = cycle_gate.errors(frame, _revision(20, step), None)
    assert "s1-repetitions at level 2 (1800 s of work) above the key session's level 0" \
        in refused
    one = _threshold(level=1)
    assert cycle_gate.errors(frame, _revision(20, one, overrides=[("key_dose", "q-1")]),
                             None) == []
    assert cycle_gate.errors(frame, _revision(20, step, overrides=[("key_dose", "q-1")]), None)
    assert cycle_gate.errors(frame, _revision(20, _threshold(reps=3)), None), \
        "the work stays the type's at the level"


def _threshold_week():
    template = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
    # From five runs a week, the specific block's second quality is a threshold.
    five = dataclasses.replace(INPUTS, runs_per_week=5)
    trame = generator.candidates(template, generator.Goal(dt.date(2031, 3, 30), 21.1),
                                 five, CATALOGUE)[1]
    key = next(key for key in trame.keys if key.intent == "threshold" and key.level)
    version = _version(trame)
    return cycle_gate.Frame(version, version.week(key.week), PACING), key


def test_the_coach_swaps_the_type_for_another_of_its_intent_at_the_same_level():
    frame, key = _threshold_week()
    kind = CATALOGUE.named("threshold-5min")
    size = session_types.size_at(kind, key.level, CATALOGUE.levels, frame.week.volume_km)
    swapped = _session("q-1", "threshold", key_position=key.position, reps=size,
                       rep_seconds=300, recovery_seconds=60, session_type="threshold-5min",
                       level=key.level)
    assert cycle_gate.errors(frame, _revision(20, swapped), None) == []
    other = {**swapped, "session_type": "s1-repetitions"}
    [refused] = cycle_gate.errors(frame, _revision(20, other), None)
    assert "s1-repetitions is not a threshold type" in refused


def test_a_key_session_s_pace_stays_in_its_band_or_takes_an_override():
    frame = _general_frame()
    assert cycle_gate.errors(frame, _revision(20, _threshold(rep_pace_s=round(SLOW) - 3)),
                             None) == []
    fast = _threshold(rep_pace_s=round(FAST) - 10)
    [refused] = cycle_gate.errors(frame, _revision(20, fast), None)
    assert "outside the key session's band (286-301 s/km)" in refused
    assert cycle_gate.errors(frame, _revision(20, fast, overrides=[("rep_pace", "q-1")]),
                             None) == []
    uncalibrated = cycle_gate.Frame(frame.version, frame.week,
                                    Pacing(intensity.References(), TEMPLATES, CATALOGUE))
    assert cycle_gate.errors(uncalibrated, _revision(20, fast), None) == [], \
        "no band without the reference"


def test_a_threshold_pace_is_held_to_the_band_of_the_repetitions_the_session_runs():
    threshold, key = _threshold_week()
    frame = cycle_gate.Frame(threshold.version, threshold.week,
                             Pacing(intensity.References(critical_speed_mps=4.0), TEMPLATES,
                                    CATALOGUE))
    kind = CATALOGUE.named("threshold-10min")
    size = session_types.size_at(kind, key.level, CATALOGUE.levels, frame.week.volume_km)
    # 270 s/km: within the band of a 3-minute repetition, faster than a 10-minute one's.
    long = _session("q-1", "threshold", key_position=key.position, reps=size,
                    rep_seconds=600, recovery_seconds=90, session_type="threshold-10min",
                    level=key.level, rep_pace_s=270)
    [refused] = cycle_gate.errors(frame, _revision(20, long), None)
    assert "outside the key session's band (277-299 s/km)" in refused
    kind = CATALOGUE.named("threshold-3min")
    short = {**long, "reps": session_types.size_at(kind, key.level, CATALOGUE.levels,
                                                   frame.week.volume_km),
             "rep_seconds": 180, "recovery_seconds": 60, "session_type": "threshold-3min"}
    assert cycle_gate.errors(frame, _revision(20, short), None) == []


def test_the_week_s_reminder_rides_on_an_easy_run_at_its_level_never_as_a_quality():
    frame = _general_frame()
    reminder = next(key for key in frame.keys if key.slot_role == "reminder")
    strides = _session("e-1", "strides", key_position=reminder.position, reps=reminder.size,
                       rep_seconds=reminder.dose.get("rep_seconds"),
                       recovery_seconds=reminder.dose.get("recovery_seconds"),
                       session_type=reminder.session_type, level=0)
    assert cycle_gate.errors(frame, _revision(20, _threshold(), strides), None) == [], \
        "one quality and its reminder"
    harder = {**strides, "level": 1}
    assert "above the key session's level 0" in cycle_gate.errors(
        frame, _revision(20, _threshold(), harder), None)[0]



def _mixed(**fields):
    """The general week's key session with the mixed sessions served: the ladder at level 0,
    18 fast minutes, in blocks."""
    kind = CATALOGUE.named("mixed-ladder")
    return _session("q-1", "mixed", **{
        "key_position": 1, "session_type": "mixed-ladder", "level": 0, "size": 18,
        "blocks": session_types.payload(session_types.expand(kind, 18)), **fields})


def test_a_session_served_in_blocks_runs_its_type_at_its_size_and_level():
    frame = _general_frame(CATALOGUE)
    key = next(key for key in frame.keys if key.position == 1)
    assert (key.workout, key.session_type, key.size, key.dose) == ("mixed", "mixed-ladder",
                                                                   18, None)
    assert cycle_gate.errors(frame, _revision(20, _mixed()), None) == []
    bigger = _mixed(size=19, blocks=session_types.payload(
        session_types.expand(CATALOGUE.named("mixed-ladder"), 19)))
    [refused] = cycle_gate.errors(frame, _revision(20, bigger), None)
    assert "mixed-ladder at level 0 (size 19) above the key session's level 0" in refused
    assert cycle_gate.errors(frame, _revision(20, {**bigger, "level": 1},
                                              overrides=[("key_dose", "q-1")]), None) == [], \
        "one level above, its size there, with an override"
    [refused] = cycle_gate.errors(frame, _revision(20, _mixed(size=19)), None)
    assert "the blocks are not those of mixed-ladder at size 19" in refused, \
        "the blocks are the engine's expansion, never written apart from the size"
    [refused] = cycle_gate.errors(frame, _revision(20, _mixed(size=None)), None)
    assert "give its size" in refused


def test_a_fixed_form_is_served_from_its_entry_level_only():
    frame = _general_frame(CATALOGUE)
    pyramid = CATALOGUE.named("mixed-pyramid")
    fixed = _mixed(session_type="mixed-pyramid", size=None,
                   blocks=session_types.payload(pyramid.blocks))
    [refused] = cycle_gate.errors(frame, _revision(20, fixed), None)
    assert "above the key session's level 0" in refused, "its entry level is 3"
    [refused] = cycle_gate.errors(frame, _revision(20, {**fixed, "size": 21}), None)
    assert "a fixed form; it takes no size" in refused


def test_a_long_run_ends_on_its_week_s_portion_at_most():
    four = dataclasses.replace(INPUTS, start_km=40, runs_per_week=4, easy_pace_s=360)
    trame = generator.general(TEMPLATES.general_at(GeneralLevel.PROGRESS), four, NO_MIXED)
    version = _version(trame)
    week = next(week for week in trame.weeks if week.segment is not None)
    easy = next(week for week in trame.weeks if week.segment is None)
    frame = cycle_gate.Frame(version, week, PACING)
    portion = {"portion_km": week.segment.km, "portion_domain": str(week.segment.domain),
               **({"portion_rising": True} if week.segment.rising else {})}
    long_run = _session("sl", "long", distance_target_km=week.long_run_km, **portion)
    assert cycle_gate.errors(frame, _revision(20, long_run), None) == []
    more = {**long_run, "portion_km": week.segment.km + 2}
    assert "above the week's" in cycle_gate.errors(frame, _revision(20, more), None)[0]
    other = {**long_run, "portion_domain": "goal_pace"}
    assert "is not the week's" in cycle_gate.errors(frame, _revision(20, other), None)[0]
    plain = cycle_gate.Frame(version, easy, PACING)
    [refused] = cycle_gate.errors(plain, _revision(10, {**long_run,
                                                       "distance_target_km": easy.long_run_km}),
                                  None)
    assert "the week's long run is easy" in refused


def _recovery_frame() -> cycle_gate.Frame:
    trame = generator.recovery(TEMPLATES.recovery_after(42.2),
                               dataclasses.replace(INPUTS, easy_pace_s=360))
    version = _version(trame)
    return cycle_gate.Frame(version, version.week(WEEK), PACING, frozenset())


def test_a_recovery_week_takes_easy_runs_up_to_its_longest_and_no_long_run():
    frame = _recovery_frame()
    assert frame.week.run_km_max == 10.0
    volume = frame.week.volume_km
    assert cycle_gate.errors(frame, _revision(volume, _session("easy-1", distance_target_km=7),
                                              _session("easy-2", distance_target_km=8)),
                             None) == [], "two easy runs under the hour"
    [long] = cycle_gate.errors(frame, _revision(volume, _session(
        "long-1", "long", distance_target_km=7)), None)
    assert "no long run" in long
    [past] = cycle_gate.errors(frame, _revision(volume, _session(
        "easy-1", distance_target_km=12)), None)
    assert "above the 10 km a recovery run reaches" in past
    held = _revision(volume, _session("easy-1", distance_target_km=12))
    assert cycle_gate.errors(frame, held, held) == [], "a run already planned stays"


def test_a_type_with_a_window_falls_on_one_of_its_days_before_the_race():
    template = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
    race = dt.date(2031, 4, 6)
    inputs = generator.Inputs("2030-W50", 40, 14, 50, 10, 10, runs_per_week=6)
    trame = generator.preparation(template, generator.Goal(race, 21.1, RaceTerrain.ROAD),
                                  generator.candidate_levers(template)["balanced"], inputs,
                                  CATALOGUE)
    key = next(key for key in trame.keys
               if key.session_type and CATALOGUE.named(key.session_type).window_days)
    version = _version(trame)
    frame = cycle_gate.Frame(version, version.week(key.week), PACING)
    first, last = session_types.window_dates(CATALOGUE.named(key.session_type), race)

    def on(date):
        session = _session("flagship", key.workout, key_position=key.position,
                           session_type=key.session_type, level=key.level, date=date.isoformat())
        return [problem for problem in cycle_gate.errors(frame, _revision(10, session), None)
                if "before the race" in problem]

    inside = [date for date in iso_week.dates(key.week) if first <= date <= last]
    outside = [date for date in iso_week.dates(key.week) if not first <= date <= last]
    assert inside and outside
    assert on(inside[0]) == [] and on(outside[0])
