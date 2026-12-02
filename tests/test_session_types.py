"""Session types: the intents they serve, named for the coach, and the catalogue that
declares them, every rule refused with where it fails."""

from __future__ import annotations

from pathlib import Path

import pytest

from redline.coach.fr import session_types as wording
from redline.model import session_types
from redline.model.cycle_templates import Range
from redline.model.session_types import SIZE, CatalogueError, Recovery, Size
from redline.model.vocabulary import (
    FatigueClass,
    PaceDomain,
    PlanPhase,
    RecoveryKind,
    SessionIntent,
    SizeUnit,
)

SOURCE = Path("session_types.toml")
TEXT = """\
version = 1
levels = 6

[[type]]
slug = "reps-10min"
intent = "first_threshold"
fatigue = "moderate"
phases = ["general", "development"]
rpe = [6.0, 6.5]
blocks = [{ repeat = "size", progressive = true, segments = [
  { seconds = 600, domain = "first_threshold", recovery = { seconds = 60, kind = "jog" } } ] }]
size = { unit = "reps", range = [2, 4] }

[[type]]
slug = "alternation"
intent = "race_pace"
fatigue = "heavy"
phases = ["specific"]
window_days = [18, 24]
race_km = [16, 25]
min_weekly_km = 30
blocks = [{ repeat = "size", segments = [
  { metres = 1000, domain = "goal_pace", recovery = { metres = 1000, kind = "float", domain = "steady" } } ] }]
size = { unit = "reps", range = [4, 8], max_by_weekly_km = [[0, 5], [50, 6], [70, 7], [100, 8]] }

[[type]]
slug = "blocks"
intent = "race_pace"
fatigue = "heavy"
flagship = true
phases = ["specific"]
rpe = [8.0, 8.5]
blocks = [{ repeat = 2, segments = [
  { metres = "size", domain = "goal_pace", recovery = { seconds = 240, kind = "jog" } } ] }]
size = { unit = "metres", range = [5000, 6000], step = 500 }

[[type]]
slug = "ladder"
intent = "mixed"
fatigue = "moderate"
phases = ["general"]
blocks = [
  { repeat = 1, segments = [
    { seconds = 480, domain = "by_duration", recovery = { seconds = 120, kind = "jog" } }] },
  { repeat = 3, segments = [
    { seconds = 180, domain = "by_duration", recovery = { seconds = 90, kind = "jog" } }] },
  { repeat = "size", segments = [
    { seconds = 60, domain = "by_duration", recovery = { seconds = 60, kind = "jog" } }] } ]
size = { unit = "fast_minutes", range = [18, 25] }

[[type]]
slug = "fixed-form"
intent = "first_threshold"
fatigue = "moderate"
phases = ["general"]
entry_level = 6
blocks = [{ repeat = 1, segments = [
  { seconds = 1800, domain = "first_threshold", recovery = { seconds = 210, kind = "jog" } },
  { seconds = 600, domain = "first_threshold" } ] }]
size = { unit = "fixed" }

[[type]]
slug = "hills"
intent = "speed"
fatigue = "light"
phases = ["general", "development", "specific"]
blocks = [{ repeat = "size", segments = [
  { seconds = 20, domain = "sprint", grade_pct = [3, 4], recovery = { seconds = 60, kind = "walk" } } ] }]
size = { unit = "reps", range = [4, 5] }
"""


def parse(text=TEXT):
    return session_types.parse(text, SOURCE)


def refused(old, new, match):
    assert old in TEXT, old
    with pytest.raises(CatalogueError, match=match):
        parse(TEXT.replace(old, new, 1))


def test_every_intent_has_a_french_label():
    assert set(wording.INTENTS) == set(SessionIntent)


def test_every_type_is_read_into_frozen_objects():
    found = parse()
    assert found.levels == 6
    reps = found.named("reps-10min")
    assert (reps.intent, reps.fatigue, reps.phases) == (
        SessionIntent.FIRST_THRESHOLD, FatigueClass.MODERATE,
        (PlanPhase.GENERAL, PlanPhase.DEVELOPMENT))
    assert reps.rpe == Range(6.0, 6.5)
    [block] = reps.blocks
    assert block.repeat == SIZE and block.progressive
    assert block.segments[0].recovery == Recovery(RecoveryKind.JOG, seconds=60)
    alternation = found.named("alternation")
    assert alternation.size == Size(SizeUnit.REPS, 4, 8, 1, (
        (0.0, 5), (50.0, 6), (70.0, 7), (100.0, 8)))
    assert alternation.blocks[0].segments[0].recovery == Recovery(
        RecoveryKind.FLOAT, metres=1000, domain=PaceDomain.STEADY)
    assert (alternation.window_days, alternation.race_km) == (Range(18, 24), Range(16, 25))
    assert found.named("blocks").blocks[0].segments[0].metres == SIZE
    assert found.named("fixed-form").entry_level == 6
    assert found.named("hills").blocks[0].segments[0].grade_pct == Range(3, 4)
    assert [kind.slug for kind in found.serving(SessionIntent.RACE_PACE)] == [
        "alternation", "blocks"]


def test_the_instance_file_replaces_the_engine_catalogue(tmp_path):
    assert session_types.load_instance(tmp_path) is None
    (tmp_path / session_types.INSTANCE_NAME).write_text(TEXT, encoding="utf-8")
    assert session_types.load(tmp_path).named("ladder") is not None


def test_the_file_says_its_version():
    refused("version = 1", "version = 2", "this engine reads version 1")


@pytest.mark.parametrize(("old", "new", "match"), [
    ('slug = "blocks"', 'slug = "alternation"', "duplicate session type: alternation"),
    ('intent = "mixed"', 'intent = "tempo"', "'tempo' unknown"),
    ("entry_level = 6", "entry_level = 7", "entry_level 7 beyond the top level 6"),
    ('domain = "sprint"', 'domain = "flat_out"', "'flat_out' unknown"),
    ("seconds = 20, domain", "seconds = 20, metres = 100, domain", "seconds or metres"),
    ('kind = "float", domain = "steady"', 'kind = "float"', "a float recovery names"),
    ('seconds = 60, kind = "walk"', 'seconds = 60, kind = "walk", domain = "steady"',
     "a walk recovery has no domain"),
    ('repeat = 2,', "repeat = 0,", r"repeat 0: an integer from 1 to 50, or \"size\""),
    ('metres = "size"', 'metres = "half"', r"metres 'half': an integer"),
    ("grade_pct = [3, 4]", "grade_pct = [4, 3]", r"grade_pct \[4, 3\] is not"),
])
def test_a_field_out_of_the_format_is_refused(old, new, match):
    refused(old, new, match)


def test_a_by_duration_segment_is_given_in_seconds():
    refused('seconds = 480, domain = "by_duration"', 'metres = 1600, domain = "by_duration"',
            "a by_duration segment is given in seconds")


def test_a_race_bound_type_lists_only_preparation_phases():
    refused('phases = ["specific"]\nwindow_days', 'phases = ["general"]\nwindow_days',
            "window_days, race_km, a goal_pace segment need.* no phase general")


def test_a_flagship_is_heavy():
    refused('fatigue = "heavy"\nflagship = true', 'fatigue = "moderate"\nflagship = true',
            "a flagship session is heavy")


@pytest.mark.parametrize(("old", "new", "match"), [
    ('blocks = [{ repeat = 2, segments', 'blocks = [{ repeat = "size", segments',
     r"a metres size is written \"size\" once, as a metres; found 2"),
    ('blocks = [{ repeat = "size", progressive', 'blocks = [{ repeat = 3, progressive',
     r"a reps size is written \"size\" once, as a repeat; found 0"),
    ('size = { unit = "fixed" }', 'size = { unit = "fixed", range = [1, 2] }',
     "a fixed size has no range"),
    ("entry_level = 6\n", "", "a fixed form declares its entry_level"),
    ('range = [2, 4] }', 'range = [2, 4] }\nentry_level = 2',
     "entry_level belongs to a fixed form"),
    ("range = [5000, 6000], step = 500", "range = [5000, 6000], step = 300",
     "not a whole number of steps of 300"),
    ("range = [2, 4]", "range = [4, 4]", "the minimum below the maximum"),
    ('unit = "reps", range = [4, 5]', 'unit = "reps"', "a reps size declares its range"),
])
def test_a_type_has_exactly_one_free_size(old, new, match):
    refused(old, new, match)


def test_fast_minutes_are_reached_by_whole_repetitions():
    refused("range = [18, 25]", "range = [15, 25]",
            "15 fast minutes is not reached by whole repetitions of 60 s after 1020 s")
    refused('{ seconds = 180, domain = "by_duration"', '{ metres = 600, domain = "steady"',
            "every segment is given in seconds")


@pytest.mark.parametrize(("caps", "match"), [
    ("[[0, 5], [70, 6], [50, 7]]", "volumes rising"),
    ("[[0, 6], [50, 5]]", "never falls"),
    ("[[40, 5], [70, 6]]", "starts at 40 km"),
    ("[[0, 5], [50, 9]]", r"9 is outside the range \[4, 8\]"),
    ("[[0, 5.5]]", "each largest size an integer"),
])
def test_the_volume_caps_rise_with_the_volume_within_the_range(caps, match):
    refused("max_by_weekly_km = [[0, 5], [50, 6], [70, 7], [100, 8]]",
            f"max_by_weekly_km = {caps}", match)


def test_the_engine_catalogue_loads_and_serves_every_intent(tmp_path):
    found = session_types.load(tmp_path)
    assert found == session_types.parse(session_types.DEFAULT.read_text(encoding="utf-8"),
                                        session_types.DEFAULT)
    assert {kind.intent for kind in found.types} == set(SessionIntent)
    assert found.named("alternation-1k").size.max_by_weekly_km[-1] == (100.0, 8)
    assert [kind.slug for kind in found.types if kind.flagship] == [
        "race-pace-blocks", "marathon-10-8"]


ENGINE = session_types.parse(session_types.DEFAULT.read_text(encoding="utf-8"),
                             session_types.DEFAULT)
SIZED = [kind for kind in ENGINE.types if kind.size.unit != SizeUnit.FIXED]


@pytest.mark.parametrize("kind", SIZED, ids=lambda kind: kind.slug)
@pytest.mark.parametrize("weekly_km", [30, 55, 80, 120])
def test_a_size_never_falls_as_the_level_rises(kind, weekly_km):
    sizes = [session_types.size_at(kind, level, ENGINE.levels, weekly_km)
             for level in range(ENGINE.levels + 1)]
    assert sizes == sorted(sizes), sizes
    assert sizes[0] == kind.size.low
    assert sizes[-1] == session_types.largest_size(kind, weekly_km)
    assert all((size - kind.size.low) % kind.size.step == 0 for size in sizes)


def test_the_top_level_is_the_largest_size_the_volume_allows():
    alternation = ENGINE.named("alternation-1k")
    assert [session_types.size_at(alternation, 6, 6, km) for km in (45, 50, 69, 70, 150)] == [
        5, 6, 6, 7, 8]
    assert [session_types.size_at(alternation, level, 6, 60) for level in range(7)] == [
        5, 5, 5, 6, 6, 6, 6], "under a lower volume the scale narrows, it never stops"


def test_a_size_moves_by_whole_steps_half_up():
    blocks = ENGINE.named("race-pace-blocks")
    assert [session_types.size_at(blocks, level, 6, 60) for level in range(7)] == [
        5000, 5000, 5500, 5500, 5500, 6000, 6000]
    ladder = ENGINE.named("mixed-ladder")
    assert [session_types.size_at(ladder, level, 6, 40) for level in range(7)] == [
        18, 19, 20, 22, 23, 24, 25]


def test_a_level_outside_the_scale_is_a_programming_error():
    with pytest.raises(ValueError, match="level 7 outside 0 to 6"):
        session_types.size_at(ENGINE.named("strides"), 7, 6, 40)


def test_a_fixed_form_has_no_size_and_is_served_whole():
    fixed = ENGINE.named("descending-30-20-10")
    assert session_types.size_at(fixed, 6, 6, 60) is None
    assert session_types.expand(fixed, None) == fixed.blocks
    with pytest.raises(ValueError, match="a fixed type takes no size"):
        session_types.expand(fixed, 3)


def test_expanding_a_type_puts_its_size_where_it_is_written():
    [block] = session_types.expand(ENGINE.named("s1-repetitions"), 3)
    assert block.repeat == 3
    [block] = session_types.expand(ENGINE.named("race-pace-blocks"), 5500)
    assert (block.repeat, block.segments[0].metres) == (2, 5500)
    ladder = session_types.expand(ENGINE.named("mixed-ladder"), 22)
    assert [block.repeat for block in ladder] == [1, 3, 5]


@pytest.mark.parametrize("kind", [kind for kind in ENGINE.types
                                  if kind.size.unit == SizeUnit.FAST_MINUTES],
                         ids=lambda kind: kind.slug)
def test_fast_minutes_expand_to_exactly_their_minutes(kind):
    for level in range(ENGINE.levels + 1):
        size = session_types.size_at(kind, level, ENGINE.levels, 50)
        blocks = session_types.expand(kind, size)
        fast = sum(int(block.repeat) * sum(segment.seconds or 0 for segment in block.segments)
                   for block in blocks)
        assert fast == size * 60


def test_only_the_types_of_one_repeated_segment_carry_a_dose():
    assert [kind.slug for kind in ENGINE.types if session_types.repeated(kind)
            and kind.intent != SessionIntent.SPEED] == [
        "s1-repetitions", "threshold-3min", "threshold-5min", "threshold-10min",
        "goal-pace-3min", "goal-pace-10min", "goal-pace-15min", "hills-1min", "hills-10min",
        "hills-5min"]
    assert str(session_types.dose(ENGINE.named("threshold-5min"), 5)) == (
        "reps=5, rep_seconds=300, recovery_seconds=60")
    with pytest.raises(ValueError, match="not one repeated segment"):
        session_types.dose(ENGINE.named("race-pace-blocks"), 5000)


def test_expanded_blocks_are_stored_and_read_back_whole():
    for kind in ENGINE.types:
        blocks = session_types.expand(kind, session_types.size_at(kind, 3, ENGINE.levels, 60))
        stored = session_types.payload(blocks)
        assert session_types.blocks_of(stored) == blocks, kind.slug
        assert "size" not in str(stored), "every size marker is replaced"
    fartlek = session_types.payload(session_types.expand(ENGINE.named("fartlek-1-1"), 12))
    assert fartlek == [{"repeat": 12, "segments": [
        {"domain": "goal_pace", "seconds": 60,
         "recovery": {"kind": "float", "seconds": 60, "domain": "first_threshold"}}]}]


def slot(intent, phase, **values):
    return session_types.Serving(intent, phase, values.pop("weekly_km", 50.0),
                              values.pop("level", 3), **values)


def served(found):
    return [kind.slug for kind in session_types.eligible(ENGINE, found)]


def test_the_types_eligible_for_a_slot_follow_its_phase_race_and_intent():
    assert served(slot(SessionIntent.THRESHOLD, PlanPhase.GENERAL))[0] == "threshold-3min"
    assert served(slot(SessionIntent.RACE_PACE, PlanPhase.SPECIFIC, days_to_race=40,
                       race_km=21.1)) == ["goal-3000s-relances", "multi-pace", "goal-pace-10min"]
    assert served(slot(SessionIntent.MIXED, PlanPhase.GENERAL, level=2)) == ["mixed-ladder"]
    assert served(slot(SessionIntent.SPEED, PlanPhase.GENERAL, runs=4)) == ["strides"]
    assert served(slot(SessionIntent.SPEED, PlanPhase.GENERAL, runs=5)) == [
        "strides", "short-hills"], "the short hills from five runs a week"
    assert served(slot(SessionIntent.MIXED, PlanPhase.GENERAL, level=3)) == [
        "mixed-ladder", "mixed-pyramid"], "a fixed form from its entry level"
    assert served(slot(SessionIntent.RACE_PACE, PlanPhase.TAPER, days_to_race=6,
                       race_km=42.195)) == ["goal-pace-15min"]
    assert served(slot(SessionIntent.RACE_PACE, PlanPhase.SPECIFIC, race_km=None)) == []
    assert served(slot(SessionIntent.HILLS, PlanPhase.DEVELOPMENT, race_km=21.1)) == [
        "hills-1min", "hills-5min"]
    assert served(slot(SessionIntent.HILLS, PlanPhase.SPECIFIC, race_km=80)) == [
        "hills-10min", "hills-5min"]


def test_a_window_is_open_when_one_day_of_the_week_falls_in_it(tmp_path):
    windowed = TEXT.replace('intent = "first_threshold"', 'intent = "first_threshold"\n'
                            'window_days = [10, 14]\nrace_km = [16, 25]', 1)
    windowed = windowed.replace('phases = ["general", "development"]',
                                'phases = ["specific"]', 1)
    catalogue = session_types.parse(windowed, SOURCE)
    open_on = [days for days in range(30) if session_types.eligible(
        catalogue, slot(SessionIntent.FIRST_THRESHOLD, PlanPhase.SPECIFIC, days_to_race=days,
                        race_km=21.1))]
    assert open_on == list(range(10, 21))


def test_vault_check_reads_the_instance_catalogue_or_the_engine_s(tmp_path):
    from conftest import load_script

    vault_check = load_script("vault-check")

    def checked():
        report = vault_check.Report(quiet=True)
        vault_check.check_session_types(vault_check.Vault(root=tmp_path, files={}), report)
        return report

    assert checked().failed == 0, "an instance without the file reads the engine's"
    (tmp_path / session_types.INSTANCE_NAME).write_text(TEXT.replace("version = 1",
                                                                     "version = 2"))
    assert checked().failed == 1
