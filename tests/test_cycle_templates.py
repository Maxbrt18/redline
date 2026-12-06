"""The cycle templates, version 7: every sort parsed into frozen objects, every rule
refused with where it fails."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import TEST_VAULT

from redline.model import cycle_templates
from redline.model.cycle_templates import (
    PREPARATION_PHASES,
    Intensity,
    Range,
    TemplateError,
    WeekRule,
)
from redline.model.vocabulary import (
    Climbs,
    CycleKind,
    DeloadMode,
    GeneralLevel,
    IntensityRef,
    PaceDomain,
    PlanPhase,
    RaceTerrain,
    SessionIntent,
    SlotRole,
    StrengthDose,
    StrengthTrait,
)

SOURCE = TEST_VAULT / cycle_templates.INSTANCE_NAME
TEXT = SOURCE.read_text(encoding="utf-8")


def parse(text=TEXT):
    return cycle_templates.parse(text, SOURCE)


def refused(old, new, match, count=1):
    assert TEXT.count(old) >= count, old
    with pytest.raises(TemplateError, match=match):
        parse(TEXT.replace(old, new, count))


def test_every_sort_is_read_into_frozen_objects():
    found = parse()
    [half] = found.preparation
    assert (half.slug, half.terrain, half.taper_weeks) == ("half-road", RaceTerrain.ROAD, 2)
    assert half.deload.mode == DeloadMode.SCHEDULED and half.deload.every_weeks == Range(3, 4)
    assert [phase.name for phase in half.phases] == [
        PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC, PlanPhase.TAPER]
    development, specific, taper = half.phases
    hard, moderate = development.slots
    assert (hard.role, moderate.role) == (SlotRole.HARD, SlotRole.MODERATE)
    [threshold] = hard.serve
    assert threshold.intent == SessionIntent.THRESHOLD
    assert threshold.intensity.ref == IntensityRef.CRITICAL_SPEED
    assert threshold.intensity.band == Range(90, 95)
    assert (development.climbs, specific.climbs, taper.climbs) == (
        Climbs.VOLUME, Climbs.QUALITY, None)
    [race] = specific.slots
    assert [serve.intent for serve in race.serve] == [SessionIntent.RACE_PACE,
                                                       SessionIntent.THRESHOLD]
    assert (race.heavy_max, race.heavy_spacing_days) == (2, 7)
    goal, progressive = specific.long_runs.turns
    assert (goal.slug, goal.portion.domain, goal.portion.share) == (
        "goal-pace", PaceDomain.GOAL_PACE, Range(0.2, 0.5))
    assert goal.portion.intensity == Intensity(IntensityRef.GOAL_PACE, Range(98, 102))
    assert progressive.portion.rising and not specific.long_runs.from_cap
    assert half.long_run_minutes_by_runs == ((3, 60), (5, 80))
    assert half.week == found.week == WeekRule(((1, 0), (2, 1), (5, 2)), 3, 7, 25, 4)
    assert taper.weeks == Range(2, 2), "the taper lasts the template's taper weeks"
    assert found.default_level == GeneralLevel.MAINTAIN
    assert found.general_at(GeneralLevel.PROGRESS).ramp_max_pct == 8
    assert found.general_at(GeneralLevel.LIGHT).slots == ()
    assert [recovery.distance_km for recovery in found.recovery] == [25, 100]
    assert found.climb_m_per_effort_km == 100
    assert (found.rebuild.floor_pct, found.rebuild.ramp_max_pct) == (50, 10)


def test_the_pace_tables_move_a_band_along_a_straight_line_held_beyond_its_ends():
    found = parse()
    assert found.pace.threshold_pct(30) == found.pace.threshold_pct(60) == 104
    assert found.pace.threshold_pct(180) == pytest.approx(102)
    assert found.pace.threshold_pct(300) == 100
    assert found.pace.threshold_pct(600) == pytest.approx(97.5)
    assert found.pace.threshold_pct(3600) == 95
    assert found.pace.by_duration(30) == Range(104, 108)
    assert found.pace.by_duration(315) == Range(94.5, 99)
    assert found.pace.by_duration(1200) == Range(85, 90)


def test_the_goal_pace_rises_to_the_goal_as_the_race_comes():
    [half] = parse().preparation
    assert half.goal_pace_pct(70) == 95, "held beyond its furthest point"
    assert half.goal_pace_pct(35) == pytest.approx(97.5)
    assert half.goal_pace_pct(21) == half.goal_pace_pct(3) == 100
    unramped = parse(TEXT.replace("goal_pace_pct_by_weeks = [[3, 100], [7, 95]]\n", ""))
    assert unramped.preparation[0].goal_pace_pct(70) == 100, "absent, the band itself"


@pytest.mark.parametrize(("old", "new", "match"), [
    ("threshold_pct_by_seconds = [[60, 104], [300, 100], [900, 95]]",
     "threshold_pct_by_seconds = [[300, 100], [60, 104], [900, 95]]", "x positive and rising"),
    ("threshold_pct_by_seconds = [[60, 104], [300, 100], [900, 95]]",
     "threshold_pct_by_seconds = [[60, 100], [300, 104]]", "never rises"),
    ("threshold_pct_by_seconds = [[60, 104], [300, 100], [900, 95]]",
     "threshold_pct_by_seconds = [[60, 140]]", "from 50 to 130"),
    ("by_duration_pct_by_seconds = [[30, 104, 108], [600, 85, 90]]",
     "by_duration_pct_by_seconds = [[30, 108, 104]]", "in order"),
    ("by_duration_pct_by_seconds = [[30, 104, 108], [600, 85, 90]]",
     "by_duration_pct_by_seconds = [[30, 104]]", "minimum 3"),
    ("goal_pace_pct_by_weeks = [[3, 100], [7, 95]]",
     "goal_pace_pct_by_weeks = [[3, 95], [7, 100]]", "never rises"),
    ("[pace]\n", "[pacing]\n", "unknown"),
])
def test_a_pace_curve_rises_in_x_and_never_in_pace(old, new, match):
    refused(old, new, match)


def test_the_instance_file_is_read_when_it_exists(tmp_path):
    assert cycle_templates.load_instance(TEST_VAULT) == parse()
    assert cycle_templates.load_instance(tmp_path) is None


def test_the_file_says_its_version_and_declares_every_sort():
    refused("version = 10", "version = 8", "this engine reads version 10")
    refused("[[rebuild]]\nfloor_pct = 50\nramp_max_pct = 10\nlong_run_share_max = 0.25\n"
            'strength = { sessions = 2, dose = "reduced" }\n', "", "'rebuild' missing")
    assert set(cycle_templates.SORTS) == set(CycleKind)


@pytest.mark.parametrize(("band", "ref", "match"), [
    ("[90, 140]", "critical_speed", r"from 50 to 130 for critical_speed"),
    ("[7, 11]", "rpe", r"from 1 to 10 for rpe"),
    ("[95, 90]", "critical_speed", r"\[95, 90\] is not a \[minimum, maximum\] range"),
])
def test_a_band_stays_within_its_reference(band, ref, match):
    refused('intensity = { ref = "critical_speed", band = [90, 95] }',
            f'intensity = {{ ref = "{ref}", band = {band} }}', match)


def test_a_slot_serves_intents_its_catalogue_holds_once_each_and_no_dose():
    refused('intent = "first_threshold"\n    intensity = { ref = "first_threshold", band = '
            '[95, 100] }', 'intent = "speed"\n    intensity = { ref = "first_threshold", '
            'band = [95, 100] }', "'speed' unknown")
    refused('intent = "threshold"\n    intensity = { ref = "critical_speed", band = [90, 95] }'
            '\n\n  [[preparation.development.slot]]',
            'intent = "threshold"\n    intensity = { ref = "critical_speed", band = [90, 95] }'
            '\n    start = { reps = 3 }\n\n  [[preparation.development.slot]]',
            "field 'start' unknown")
    refused('    [[preparation.specific.slot.serve]]\n    intent = "threshold"',
            '    [[preparation.specific.slot.serve]]\n    intent = "race_pace"',
            "each once")


def test_a_phase_holds_one_slot_of_each_role_the_moderate_with_a_hard_one():
    refused('  [[preparation.development.slot]]\n  role = "moderate"',
            '  [[preparation.development.slot]]\n  role = "hard"', "one hard slot at most")
    refused('  [[preparation.taper.slot]]\n  role = "hard"',
            '  [[preparation.taper.slot]]\n  role = "moderate"',
            "a moderate slot goes with a hard one")
    refused("  heavy_spacing_days = 7\n", "", "heavy_max and heavy_spacing_days go together")


@pytest.mark.parametrize(("old", "new", "match"), [
    ("long_run_minutes_by_runs = [[3, 60], [5, 80]]",
     "long_run_minutes_by_runs = [[5, 60], [3, 80]]", "runs rising"),
    ("qualities_by_runs = [[1, 0], [2, 1], [5, 2]]",
     "qualities_by_runs = [[2, 1], [5, 2]]", "from 1 run"),
    ('climbs = "volume"', 'climbs = "pace"', "'pace' unknown"),
])
def test_the_week_and_the_caps_by_runs_hold_together(old, new, match):
    refused(old, new, match)


def test_the_phases_run_in_order_each_with_its_table_and_fit_the_window():
    refused('phases = ["development", "specific", "taper"]',
            'phases = ["specific", "development", "taper"]', "in the order development")
    refused('phases = ["development", "specific", "taper"]',
            'phases = ["development", "specific"]', "the taper last")
    refused("window_weeks = [8, 12]", "window_weeks = [8, 9]",
            "the phases last 10 weeks at least, beyond the window's 9")


def test_each_deload_mode_carries_its_own_rhythm():
    refused('deload_mode = "scheduled"', 'deload_mode = "triggered"',
            "a triggered deload needs deload_days")
    refused("deload_every_weeks = [3, 4]\ndeload_cut_pct = 25",
            "deload_every_weeks = [3, 4]", "a scheduled deload needs deload_cut_pct")
    refused('deload_mode = "triggered"\ndeload_days = [2, 4]',
            'deload_mode = "triggered"\ndeload_days = [2, 4]\ndeload_every_weeks = [3, 4]',
            "deload_every_weeks does not apply to a triggered deload")


def test_only_the_progress_level_ramps():
    refused("ramp_max_pct = 8\n", "", "the progress level needs ramp_max_pct")
    refused("min_held_km = 20", "min_held_km = 20\nramp_max_pct = 5",
            "ramp_max_pct belongs to the progress level, not light")


def test_the_sorts_are_unique_and_the_default_level_exists():
    refused('level = "light"', 'level = "maintain"', "one general template per level")
    without_light = TEXT[:TEXT.index('[[general]]\nlevel = "light"')] + TEXT[
        TEXT.index("[[recovery]]"):]
    with pytest.raises(TemplateError, match="default_level light has no general template"):
        parse(without_light.replace('default_level = "maintain"', 'default_level = "light"'))
    refused("distance_km = 100", "distance_km = 25", "two recovery anchors at 25.0 km")


def test_every_problem_is_reported_at_once():
    broken = (TEXT.replace("min_held_km = 40", "min_held_km = -1", 1)
                  .replace('default_level = "maintain"', 'default_level = "lazy"'))
    with pytest.raises(TemplateError) as raised:
        parse(broken)
    assert "min_held_km" in str(raised.value) and "'lazy' unknown" in str(raised.value)


# ------------------------------------------------------------------ vault-check


def _checked(root):
    from conftest import load_script

    vault_check = load_script("vault-check")
    report = vault_check.Report(quiet=True)
    vault_check.check_cycle_templates(vault_check.Vault(root=root, files={}), report)
    return report


def test_vault_check_reads_the_instance_templates_or_the_engine_s(tmp_path):
    assert _checked(TEST_VAULT).failed == 0
    assert _checked(tmp_path).failed == 0, "an instance without the file reads the engine's"
    (tmp_path / cycle_templates.INSTANCE_NAME).write_text(TEXT.replace("version = 10",
                                                                       "version = 6"))
    assert _checked(tmp_path).failed == 1


def test_the_engine_s_templates_serve_every_distance_and_level():
    found = cycle_templates.load(TEST_VAULT.parent / "no-vault")
    assert found.preparation_for(10, RaceTerrain.ROAD).slug == "short-road"
    assert found.preparation_for(21.1, RaceTerrain.ROAD).slug == "half-road"
    assert found.preparation_for(42.2, RaceTerrain.ROAD).slug == "marathon-road"
    assert found.preparation_for(30, RaceTerrain.TRAIL).slug == "trail"
    assert found.preparation_for(80, RaceTerrain.TRAIL).slug == "ultra"
    assert {template.level for template in found.general} == set(GeneralLevel)
    assert found.recovery_after(21.1).weeks == Range(1, 2)


def test_a_slot_takes_turns_among_its_intents_from_a_number_of_runs():
    [maintain] = [general for general in parse().general if general.level == "maintain"]
    hard = next(slot for slot in maintain.slots if slot.role == SlotRole.HARD)
    assert hard.turns == (SessionIntent.MIXED, SessionIntent.FIRST_THRESHOLD)
    assert [serve.intent for serve in hard.order(4, 1)] == [
        SessionIntent.MIXED, SessionIntent.FIRST_THRESHOLD], "under its runs, its order"
    assert [serve.intent for serve in hard.order(5, 1)] == [
        SessionIntent.FIRST_THRESHOLD, SessionIntent.MIXED], "the second turn first"
    assert hard.order(None, 1) == hard.serve
    refused("  turns_from_runs = 5\n", "", "turns and turns_from_runs go together")
    refused('turns = ["mixed", "first_threshold"]', 'turns = ["mixed", "threshold"]',
            "threshold is not an intent the slot serves")


def test_every_effort_domain_declares_the_intensity_it_is_rendered_from():
    pace = parse().pace
    assert pace.domain(PaceDomain.EFFORT_10K) == Intensity(IntensityRef.CRITICAL_SPEED,
                                                           Range(96, 99))
    assert pace.domain(PaceDomain.GOAL_PACE) == Intensity(IntensityRef.GOAL_PACE,
                                                          Range(99, 101))
    assert pace.domain(PaceDomain.BY_DURATION) is None and pace.domain(PaceDomain.SPRINT) is None
    refused('effort_3k = { ref = "critical_speed", band = [105, 108] }\n', "",
            "effort_3k")
    refused('effort_5k = { ref = "critical_speed", band = [101, 104] }',
            'effort_5k = { ref = "critical_speed", band = [101, 140] }', "from 50 to 130")


def test_a_long_run_takes_its_formats_in_turn_from_its_cap():
    [maintain] = [general for general in parse().general if general.level == "maintain"]
    long_runs = maintain.long_runs
    assert long_runs.from_cap and [item.slug for item in long_runs.turns] == ["progressive",
                                                                              "easy"]
    assert long_runs.format_for(0, capped=False) is None, "easy below its cap"
    assert long_runs.format_for(0, capped=True).slug == "progressive"
    assert long_runs.format_for(1, capped=True).portion is None
    first = long_runs.turns[0].portion
    assert first.intensity == Intensity(IntensityRef.FIRST_THRESHOLD, Range(90, 100))
    refused('long_run_turns = ["progressive", "easy"]', 'long_run_turns = ["tempo"]',
            "long run format tempo is not declared")
    refused('[[long_run_format]]\nslug = "easy"', '[[long_run_format]]\nslug = "goal-pace"',
            "duplicate long run format: goal-pace")
    refused('domain = "first_threshold", band = [90, 100]', 'domain = "by_duration", band = [90, 100]',
            "by_duration")


def test_a_triggered_deload_says_its_cut_and_its_spacing_and_a_recovery_no_quality_days():
    maintain = parse().general_at(GeneralLevel.MAINTAIN)
    assert (maintain.deload.days, maintain.deload.cut_pct, maintain.deload.spacing_days) == \
        (Range(2, 4), 25, 7)
    refused('deload_days = [2, 4]\ndeload_cut_pct = 25\ndeload_spacing_days = 7',
            'deload_days = [2, 4]\ndeload_cut_pct = 25',
            "a triggered deload needs deload_spacing_days")
    refused("weeks = [1, 2]\nearly_weeks = 1",
            "weeks = [1, 2]\nno_quality_days = 7\nearly_weeks = 1", "no_quality_days")


def test_each_phase_and_sort_says_its_strength():
    found = parse()
    [half] = found.preparation
    development, specific, taper = (half.phase(phase) for phase in PREPARATION_PHASES)
    assert (development.strength.sessions, development.strength.dose) == (2, StrengthDose.FULL)
    assert development.strength.deload_dose is StrengthDose.REDUCED
    assert specific.strength.sessions == 1
    assert taper.strength.dose is StrengthDose.REDUCED
    assert taper.strength.drop_traits == (StrengthTrait.ECCENTRIC,)
    assert taper.strength.last_days_before_race == 4
    assert all(general.strength.sessions == 2 for general in found.general)
    recovery = found.recovery[0]
    assert recovery.strength_of(0).dose is StrengthDose.MINIMAL
    assert recovery.strength_of(5).dose is StrengthDose.REDUCED
    assert found.rebuild.strength.dose is StrengthDose.REDUCED


def test_a_strength_field_belongs_where_it_applies():
    refused('strength = { sessions = 2, dose = "full", deload_dose = "reduced" }',
            'strength = { sessions = 2, dose = "full", last_days_before_race = 4 }',
            "last_days_before_race")
    refused('strength = { sessions = 2, dose = "full" }', 'strength = { sessions = 2 }',
            "'dose' missing")
    refused('strength = { sessions = 2, dose = "full" }',
            'strength = { sessions = 2, dose = "heavy" }', "heavy")


def test_a_recovery_lies_on_the_straight_line_between_the_anchors_around_its_effort():
    found = parse()
    short, long = found.recovery
    assert found.recovery_after(10) == replace(short, distance_km=10), "under the first"
    assert found.recovery_after(250) == replace(long, distance_km=250), "beyond the last"
    middle = found.recovery_after(62.5)
    assert (middle.distance_km, middle.weeks, middle.early_weeks) == (62.5, Range(2, 3), 1)
    assert (middle.volume_pct, middle.run_minutes_max) == (Range(35, 55), 55)
    assert middle.strength == short.strength, "the shorter anchor's strength"
    assert middle.slug == "recovery-62.5"
    climbed = found.recovery_after(42.5, climb_m=2000)
    assert climbed.distance_km == 62.5, "one km more for each 100 m of climb"
    assert climbed == middle


def test_a_recovery_ends_early_no_sooner_than_its_planned_weeks():
    refused("weeks = [2, 4]\nearly_weeks = 1", "weeks = [2, 4]\nearly_weeks = 3",
            "early_weeks 3 is longer than the 2 weeks planned")
    refused("weeks = [1, 2]\nearly_weeks = 1\n", "weeks = [1, 2]\n", "early_weeks")
