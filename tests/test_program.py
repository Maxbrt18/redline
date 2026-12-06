"""A whole program, loaded from the fictional test vault.

These tests read the `strength.toml` of the vault the suite runs on, as the service
would. A declaration broken by hand fails the suite instead of failing on Saturday
morning -- which is the entire point of having a schema.
"""

from pathlib import Path

import pytest
from conftest import VAULT_ROOT

from redline.model import program as program_module
from redline.model.dose import Dose
from redline.model.notes import NoteError
from redline.model.program import (
    EXERCISE_SCHEMA,
    ROUTINE_SCHEMA,
    Program,
    ProgramError,
    load,
    parse,
)
from redline.model.schema import SchemaError
from redline.model.vocabulary import StrengthCompanion, StrengthDose, StrengthTrait

VAULT = VAULT_ROOT


@pytest.fixture(scope="module")
def program():
    return load(VAULT)


def test_the_whole_program_loads_and_validates(program):
    assert len(program.exercises) >= 20
    assert sorted(program.sessions) == ["a", "assimilation", "b"]


def test_page_setup_is_frozen_and_load_override_is_local_to_selection(program):
    from redline.service.strength import page_session
    original = program.build({"session": "a"})
    changed = program.build({"session": "a", "loads": [{"exercise": "rdl-single-leg", "kg": 6, "count": 2}]})
    def rdl(built):
        return next(exercise for exercise in page_session(built, {})["exercises"]
                    if exercise["slug"] == "rdl-single-leg")
    assert rdl(original)["load"] == {"kg": 10, "count": 1}
    assert rdl(changed)["load"] == {"kg": 6, "count": 2}
    assert rdl(original)["cue"] and rdl(original)["equipment"] == ["Haltère"]
    assert rdl(program.build({"session": "a"}))["load"] == rdl(original)["load"]
    assert all(item.cue for key in ("a", "b", "assimilation")
               for item in program.prescriptions(key))


def test_load_override_refuses_absent_or_duplicate_exercise(program):
    entry = {"exercise": "rdl-single-leg", "kg": 6, "count": 2}
    with pytest.raises(NoteError, match="missing or duplicated"):
        program.build({"session": "a", "loads": [entry, entry]})
    with pytest.raises(NoteError, match="missing or duplicated"):
        program.build({"session": "b", "loads": [entry]})


def test_every_exercise_note_renders_its_dose(program):
    """If the program ever gains a shape the algebra cannot say, it fails
    here -- not in front of the athlete."""
    for slug, note in program.exercises.items():
        assert Dose.read(note["dose"], slug).human()


@pytest.mark.parametrize("key,first,last,count", [
    # Motor-control work enters session A right after the warm-up and in the accessory
    # block. The bounds do not move: warmup-a always opens, short-foot always closes.
    ("a", "warmup-a", "plyometrics", 9),
    # Box drops are suspended: the session ends on calf-drop. When reinstated, this line
    # becomes box-drop-single/7.
    ("b", "warmup-b", "calf-drop", 5),
    ("assimilation", "calf-iso-seated-bent", "hip-abduction-light", 4),
])
def test_each_session_resolves_in_its_prescribed_order(program, key, first, last, count):
    """The order is declared non-negotiable in strength.md: glutes first, before
    fatigue spoils posture; abduction last; plyometrics at the end when
    everything is warm."""
    slugs = [p.slug for p in program.prescriptions(key)]
    assert len(slugs) == count
    assert slugs[0] == first and slugs[-1] == last


def test_the_single_session_never_goes_to_failure(program):
    """Calf loading is the first load on the injury, and going to failure slows
    recovery; calves stop 2 repetitions short."""
    assert [p.dose.measure for p in program.prescriptions("a")].count("amrap") == 0
    for slug in ("calf-raise-straight", "calf-raise-bent"):
        assert program.exercises[slug]["dose"]["measure"] == "reps"
        assert "AVANT l'échec" in program.exercises[slug]["cue"] or \
            "avant l'échec" in program.exercises[slug]["cue"]


def test_every_unilateral_dose_says_so(program):
    """"unipodal" in the name, nothing in the dose, and the page
    offered three sets instead of six -- losing the left/right gap that flags
    the calf test."""
    for slug, note in program.exercises.items():
        name = note["name"].lower()
        if any(word in name for word in ("unipodal", "unijambiste", "bulgare")):
            assert Dose.read(note["dose"], slug).per_side, f"{slug}: side missing"


def test_a_session_may_override_a_dose_and_only_that_session_sees_it(program):
    """Assimilation holds the mid-range calf 30 s with 30 s rest, where the
    exercise note itself asks 45 s of rest."""
    held = {p.slug: p.dose for p in program.prescriptions("assimilation")}
    assert held["calf-iso"].human() == "3 × 30 s"
    assert held["calf-iso"].rest_s == 30
    canonical = Dose.read(program.exercises["calf-iso"]["dose"])
    assert canonical.human() == "3 × 30 s" and canonical.rest_s == 45


def test_the_card_titles_and_rules_come_from_the_notes(program):
    """A title or rule written elsewhere goes stale: a converted session kept an old
    title, and a footer contradicted the dose printed above it."""
    assert program.session("a")["title"] == "Renfo, séance unique"
    assert "descente & excentrique" in program.session("b")["title"]
    assert "avant l'échec" in program.session("a")["rule"]


# ---------------------------------------------------------------- refusals

def test_an_unknown_slug_names_the_ones_that_exist(program):
    # A Programme of its own: the module fixture is shared, and a test that
    # mutates it would break whichever test happens to run next.
    broken = Program(program.exercises,
                       {"a": dict(program.session("a"), exercises=["mollet-fléchi"])})
    with pytest.raises(NoteError, match="not found"):
        broken.prescriptions("a")


def test_an_unknown_session_names_the_ones_that_exist(program):
    with pytest.raises(NoteError, match="known: a, assimilation, b"):
        program.prescriptions("c")


def test_an_exercise_missing_its_dose_is_refused():
    with pytest.raises(SchemaError, match="field 'dose' missing"):
        EXERCISE_SCHEMA.validate({"slug": "mollet", "name": "Mollet"}, "x")


def test_a_routine_without_exercises_is_refused():
    problems = ROUTINE_SCHEMA.errors(
        {"slug": "x", "title": "T", "rule": "une règle assez longue", "exercises": []}, "x")
    assert problems == ["x: field 'exercises': length 0, minimum 1"]


# ---------------------------------------------------------------- the declaration

EXERCISE = ('[[exercise]]\nslug = "{slug}"\nname = "Mollet tendu"\n'
            'dose = {{ measure = "reps", sets = 2, reps = 10 }}\n{extra}\n')
ROUTINE = ('[[routine]]\nslug = "r"\ntitle = "Renfo"\nrule = "Arrête avant l\'échec."\n'
           'exercises = [{exercises}]\n')


PLACEMENT = ('[placement]\ngap_days = { strength = 2 }\nnot_eve_of_demanding = true\n'
             'share_day_with = ["easy"]\n')
SERVE = ('[serve]\nfull = "r"\nreduced = "r"\nminimal = "r"\n'
         '[habits]\nplyometrics_per_week = 1\nreintroduce_after_days = 14\n')


def declaration(*exercises: str, routine: str = '"calf"', version: int = 1) -> str:
    return (f"version = {version}\n" + PLACEMENT + SERVE + "".join(exercises)
            + ROUTINE.format(exercises=routine))


def test_the_engine_program_is_served_without_an_instance_file(tmp_path):
    found = load(tmp_path)
    assert program_module.location(tmp_path) == program_module.DEFAULT
    assert found.sessions and all(found.prescriptions(key) for key in found.sessions)


def test_an_instance_program_replaces_the_engine_one_as_a_whole(tmp_path):
    (tmp_path / "strength.toml").write_text(
        declaration(EXERCISE.format(slug="calf", extra="")), encoding="utf-8")
    assert sorted(load(tmp_path).exercises) == ["calf"]


@pytest.mark.parametrize("text,expected", [
    (declaration(EXERCISE.format(slug="calf", extra=""), version=2), "version 2"),
    (declaration(EXERCISE.format(slug="calf", extra=""), EXERCISE.format(slug="calf", extra="")),
     "exercise 'calf' declared twice"),
    (declaration(EXERCISE.format(slug="calf", extra=""), routine='"other"'),
     "exercise 'other' not found"),
    (declaration(EXERCISE.format(slug="calf", extra='traits = ["springy"]')), "springy"),
    (declaration(EXERCISE.format(
        slug="calf", extra='progression = { family = "strength-time", '
                           'seconds = { minimum = 10, maximum = 30, step = 5 } }')),
     "family strength-time does not follow a reps dose"),
])
def test_a_broken_declaration_is_refused_by_name(text, expected):
    with pytest.raises(ProgramError, match=expected):
        parse(text, Path("strength.toml"))


def test_a_gap_names_a_planned_kind():
    text = declaration(EXERCISE.format(slug="calf", extra="")).replace(
        "strength = 2", "swimming = 2")
    with pytest.raises(ProgramError, match="swimming: 2"):
        parse(text, Path("strength.toml"))


def test_the_placement_is_read_as_declared(program):
    assert program.placement.gap_days == (("strength", 2),)
    assert program.placement.not_eve_of_demanding
    assert program.placement.share_day_with == {StrengthCompanion.EASY}


def test_a_plyometric_exercise_makes_its_routine_an_impact(program):
    assert StrengthTrait.PLYOMETRIC in program.traits("plyometrics")
    assert program.impact("a")
    assert not program.impact("a", drop=("plyometrics",))


def test_the_program_declares_the_lineages_of_its_exercises(program):
    assert program.lineages["plyometrics"]["family"] == "strength-contacts"
    assert "bulgarian-split-squat" not in program.lineages


def test_each_dose_class_is_served_with_a_routine(program):
    assert program.serve == {StrengthDose.FULL: "a", StrengthDose.REDUCED: "a",
                             StrengthDose.MINIMAL: "assimilation"}
    assert program.habits.plyometrics_per_week == 1
    assert program.habits.reintroduce_after_days == 14
    assert program.carrying("a", program_module.DAMAGING) == ["bulgarian-split-squat",
                                                              "plyometrics"]


@pytest.mark.parametrize("serve,expected", [
    ('full = "r"\nreduced = "r"\n', "minimal"),
    ('full = "r"\nreduced = "r"\nminimal = "gone"\n', "'gone' is not an active routine"),
])
def test_a_dose_class_without_an_active_routine_is_refused(serve, expected):
    text = declaration(EXERCISE.format(slug="calf", extra="")).replace(
        'full = "r"\nreduced = "r"\nminimal = "r"\n', serve)
    with pytest.raises(ProgramError, match=expected):
        parse(text, Path("strength.toml"))


def test_a_minimal_routine_never_jumps_nor_lengthens_under_load():
    text = declaration(EXERCISE.format(slug="calf", extra='traits = ["eccentric"]'))
    with pytest.raises(ProgramError, match="routine r keeps calf, plyometric or eccentric"):
        parse(text, Path("strength.toml"))
