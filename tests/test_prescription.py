"""The typed prescription of a run: relief, climb and descent intents, structure."""

import pytest
from conftest import CATALOGUE
from test_weekly_plan import plan, revision, session

from redline.model import prescription, session_types, weekly_plan
from redline.model.schema import SchemaError
from redline.model.vocabulary import ClimbIntent, SessionStructure

#: The ladder at its smallest size, as the engine expands it.
LADDER = session_types.payload(session_types.expand(CATALOGUE.named("mixed-ladder"), 18))


def test_absent_fields_take_their_defaults():
    easy, hills = session(), session("w32-mer-cotes", workout="hills")
    assert prescription.climb_intent(easy) == ClimbIntent.EASY
    assert prescription.climb_intent(hills) == ClimbIntent.HARD
    assert prescription.structure(easy) == SessionStructure.STEADY
    assert not prescription.has_efforts(easy) and prescription.has_efforts(hills)
    assert prescription.has_efforts(session(structure="efforts"))


def test_the_plan_schema_reads_the_typed_fields():
    weekly_plan.validate(plan([session(dplus_cap_m=250, dminus_cap_m=250, dplus_target_m=200,
                                       climb_intent="run_slow", descent_intent="held")]))
    with pytest.raises(SchemaError, match="climb_intent"):
        weekly_plan.validate(plan([session(climb_intent="walk")]))


@pytest.mark.parametrize("overrides, message", [
    ({"dplus_cap_m": 200, "dplus_target_m": 300}, "D+ target 300 m above the cap 200 m"),
    ({"climb_intent": "hard"}, "hard climbs belong to a hill session"),
    ({"climb_intent": "power_hike"}, "power_hike_from_pct"),
    ({"power_hike_from_pct": 10}, "power_hike_from_pct"),
    ({"structure": "efforts", "hr_zone": "Z2", "hr_cap_bpm": 157},
     "no cap on the session's mean HR over prescribed efforts"),
])
def test_a_contradictory_prescription_is_refused(overrides, message):
    problems = prescription.errors(None, revision(sessions=[session(**overrides)]))
    assert any(message in problem for problem in problems), problems


def test_coherent_prescriptions_pass():
    sessions = [
        session(climb_intent="power_hike", power_hike_from_pct=10, dplus_cap_m=400),
        session("w32-mer-cotes", workout="hills", climb_intent="hard"),
        session("w32-jeu-ef", structure="efforts"),
    ]
    assert prescription.errors(None, revision(sessions=sessions)) == []


def test_a_hill_session_declares_no_other_climb_intent_and_others_no_structure():
    hills = session("w32-mer-cotes", workout="hills", climb_intent="run_slow")
    threshold = session("w32-mer-seuil", workout="threshold", structure="efforts")
    problems = prescription.errors(None, revision(sessions=[hills, threshold]))
    assert any("a hill session's climbs are hard" in problem for problem in problems)
    assert any("only an easy or long run declares a structure" in problem
               for problem in problems)


def test_only_runs_carry_intents_and_only_feet_carry_relief():
    bike = session("w32-sam-velo", workout="bike", dplus_cap_m=300, climb_intent="easy")
    hike = session("w32-dim-rando", workout="hike", dplus_cap_m=600)
    problems = prescription.errors(None, revision(sessions=[bike, hike]))
    assert any("w32-sam-velo.dplus_cap_m: only a run or a hike" in p for p in problems)
    assert any("w32-sam-velo.climb_intent: only a run" in p for p in problems)
    assert not any("w32-dim-rando" in p for p in problems)


def test_a_mean_hr_cap_the_previous_revision_held_over_efforts_is_carried():
    """A week planned before the rule stays revisable; a new cap is still refused."""
    held = session(structure="efforts", hr_zone="Z2", hr_cap_bpm=157)
    previous = revision(sessions=[held])
    assert prescription.errors(previous, revision(2, sessions=[dict(held)])) == []
    lowered = dict(held, hr_cap_bpm=150)
    assert prescription.errors(previous, revision(2, sessions=[lowered]))


def test_the_readout_shows_only_what_the_coach_declared():
    assert prescription.readout(session()) == []
    assert prescription.readout(session(dplus_cap_m=250, dminus_cap_m=250)) == [
        "D+ et D- 250 m au plus"]
    hilly = session(dplus_target_m=350, dplus_cap_m=400, dminus_cap_m=300,
                    climb_intent="power_hike", power_hike_from_pct=10, descent_intent="held")
    assert prescription.readout(hilly) == [
        "D+ ~350 m, 400 m au plus, D- 300 m au plus",
        "marche vite dès 10 %, cours facile en dessous", "descentes retenues ou marchées"]


def test_every_rendering_carries_the_typed_prescription():
    """The text message, journal and card read `details_of`; the notebook its own parts."""
    from redline.service import notebook_board

    pyramid = session(structure="efforts", climb_intent="run_slow", dplus_cap_m=150)
    details = weekly_plan.details_of(pyramid)
    assert "D+ 150 m au plus" in details
    assert any(part.startswith("montées toutes en courant") for part in details)
    assert any(part.startswith("efforts prescrits") for part in details)
    assert "D+ 150 m au plus" in notebook_board._planned(pyramid)


# ------------------------------------------------------------------ the dose of repetitions


def test_a_session_of_repetitions_types_its_dose_and_reads_it():
    threshold = session("w32-jeu-seuil", workout="threshold", reps=5, rep_seconds=420,
                        recovery_seconds=120, rep_pace_s=275)
    weekly_plan.validate(plan([threshold]))
    assert prescription.errors(None, revision(sessions=[threshold])) == []
    assert prescription.dose_of(threshold) == "5 × 7 min, récup 2 min, à 4:35/km"
    assert prescription.readout(threshold)[0] == "5 × 7 min, récup 2 min, à 4:35/km"
    short = session("w32-jeu-seuil", workout="threshold", reps=8, rep_seconds=90)
    assert prescription.dose_of(short) == "8 × 1 min 30"
    assert prescription.dose_of(session(workout="strides", reps=6, rep_seconds=20)) == "6 × 20 s"
    served = {**threshold, "session_type": "threshold-5min", "level": 3}
    weekly_plan.validate(plan([served]))
    assert prescription.errors(None, revision(sessions=[served])) == []


@pytest.mark.parametrize("workout, overrides, message", [
    ("easy", {"reps": 5, "rep_seconds": 60}, "only a session of repetitions types its dose"),
    ("threshold", {"reps": 5}, "reps and rep_seconds go together"),
    ("threshold", {"recovery_seconds": 60}, "needs reps and rep_seconds"),
    ("hills", {"reps": 6, "rep_seconds": 60, "rep_pace_s": 300}, "its pace is the grade's"),
    ("threshold", {"reps": 5, "rep_seconds": 60, "override_reason": "tolerated_more"},
     "override_reason and override_prediction go together"),
    ("threshold", {"override_reason": "race_demand", "override_prediction": "w11-seuil"},
     "needs reps and rep_seconds"),
    ("threshold", {"reps": 5, "rep_seconds": 300, "session_type": "threshold-5min"},
     "session_type and level go together"),
    ("threshold", {"level": 2}, "needs reps and rep_seconds"),
    ("easy", {"session_type": "threshold-5min", "level": 2},
     "only a session of repetitions types its dose"),
    ("mixed", {"session_type": "mixed-ladder", "level": 0, "size": 18, "blocks": LADDER,
               "rep_pace_s": 260}, "a session served in blocks types no repetitions"),
    ("mixed", {"size": 18, "blocks": LADDER}, "only a session type is served in blocks"),
    ("threshold", {"reps": 5, "rep_seconds": 300, "session_type": "threshold-5min",
                   "level": 2, "size": 5}, "the size of a session served in blocks"),
])
def test_a_contradictory_dose_is_refused(workout, overrides, message):
    found = prescription.errors(None, revision(sessions=[session(workout=workout, **overrides)]))
    assert any(message in problem for problem in found), found


# ------------------------------------------------------------------ sessions served in blocks


def test_a_session_served_in_blocks_reads_one_line_a_block_each_segment_at_its_effort():
    ladder = session("w32-mar-mixte", workout="mixed", session_type="mixed-ladder", level=0,
                     size=18, blocks=LADDER, demanding=True)
    weekly_plan.validate(plan([ladder]))
    assert prescription.errors(None, revision(sessions=[ladder])) == []
    assert prescription.readout(ladder)[:3] == [
        "8 min à l'effort de sa durée, récup 2 min trot",
        "3 × (3 min à l'effort de sa durée, récup 1 min 30 trot)",
        "1 min à l'effort de sa durée, récup 1 min trot"]
    fartlek = session_types.payload(session_types.expand(CATALOGUE.named("fartlek-1-1"), 12))
    assert prescription.blocks_of({"blocks": fartlek}) == [
        "12 × (1 min à l'allure objectif, récup 1 min au premier seuil)"]
    multi = session_types.payload(CATALOGUE.named("multi-pace").blocks)
    assert prescription.blocks_of({"blocks": multi}, lambda domain, seconds: "vite") == [
        "4 km vite, récup 3 min 30 trot puis 4 km vite, récup 3 min 30 trot puis 3 km vite "
        "puis 1 km vite"], "a renderer replaces every effort"


def test_the_engine_expands_the_blocks_of_a_session_type_and_keeps_those_a_plan_took():
    named = session("w32-mar-mixte", workout="mixed", session_type="mixed-ladder", level=0,
                    size=18)
    [filled] = prescription.with_blocks(None, revision(sessions=[named]), CATALOGUE)["sessions"]
    assert filled["blocks"] == LADDER
    older = [{**LADDER[0], "repeat": 2}]
    held = revision(sessions=[{**named, "blocks": older}])
    [kept] = prescription.with_blocks(held, revision(sessions=[named]), CATALOGUE)["sessions"]
    assert kept["blocks"] == older, "the same type at the same size keeps what was taken"
    [grown] = prescription.with_blocks(held, revision(sessions=[{**named, "size": 19}]),
                                       CATALOGUE)["sessions"]
    assert grown["blocks"] == session_types.payload(
        session_types.expand(CATALOGUE.named("mixed-ladder"), 19))
    sizeless = {**named, "size": None}
    assert prescription.with_blocks(None, revision(sessions=[sizeless]), CATALOGUE)[
        "sessions"] == [sizeless], "a sized type without its size is left to be refused"
    threshold = session(workout="threshold", reps=5, rep_seconds=300,
                        session_type="threshold-5min", level=2)
    assert prescription.with_blocks(None, revision(sessions=[threshold]), CATALOGUE)[
        "sessions"] == [threshold], "a dose carries a type of one repeated segment"


# ------------------------------------------------------------------ a long run's portion


def test_a_long_run_ends_on_its_portion_held_or_rising():
    finish = session("w32-dim-sl", workout="long", portion_km=4.5, portion_domain="effort_marathon",
                     demanding=True)
    weekly_plan.validate(plan([finish]))
    assert prescription.errors(None, revision(sessions=[finish])) == []
    assert prescription.readout(finish)[0] == "dont les 4,5 derniers km à l'allure marathon"
    rising = {**finish, "portion_domain": "first_threshold", "portion_rising": True}
    assert prescription.readout(rising)[0] == (
        "finir en progressif sur les 4,5 derniers km, jusqu'au premier seuil")


@pytest.mark.parametrize("workout, overrides, message", [
    ("easy", {"portion_km": 3.0, "portion_domain": "goal_pace"}, "only a long run ends on"),
    ("long", {"portion_km": 3.0}, "portion_km and portion_domain go together"),
    ("long", {"portion_rising": True}, "needs portion_km and portion_domain"),
])
def test_a_contradictory_portion_is_refused(workout, overrides, message):
    found = prescription.errors(None, revision(sessions=[session(workout=workout, **overrides)]))
    assert any(message in problem for problem in found), found
