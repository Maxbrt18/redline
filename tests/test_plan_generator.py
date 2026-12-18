"""The trame of a cycle, generated whole: what every engine template promises, and the
rules one by one."""

from __future__ import annotations

import dataclasses
import datetime as dt
import itertools
import math

import pytest

from redline.model import cycle_templates, iso_week, session_types
from redline.model import plan_generator as generator
from redline.model.plan_generator import Goal, Inputs, TrameRisk
from redline.model.vocabulary import (
    CycleKind,
    FatigueClass,
    GeneralLevel,
    KeyRole,
    PaceDomain,
    PlanPhase,
    RaceTerrain,
    SessionIntent,
    SlotRole,
    StrengthDose,
    StrengthTrait,
)

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
RACE = dt.date(2031, 4, 6)
GOALS = ((10, RaceTerrain.ROAD), (21.1, RaceTerrain.ROAD), (42.2, RaceTerrain.ROAD),
         (30, RaceTerrain.TRAIL), (80, RaceTerrain.TRAIL))
CATALOGUE = session_types.parse(session_types.DEFAULT.read_text(encoding="utf-8"),
                                session_types.DEFAULT)
HALF = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
INPUTS = Inputs("2030-W30", start_km=40, start_long_km=15, held_km=50, ramp_max_pct=10,
                long_step_max_pct=10, easy_pace_s=360, calibrated=True)
#: A trame's figures are rounded to 0.1 km.
ROUNDING_KM = 0.1
#: The first times every generated race requires.
FIRSTS = ("night", "reconnaissance")


def _trames():
    for (distance, terrain), start, origin in itertools.product(
            GOALS, ((25, 10, None), (40, 15, None), (60, 22, None), (25, 10, 45.0)),
            ("2030-W30", "2031-W05")):
        template = TEMPLATES.preparation_for(distance, terrain)
        inputs = dataclasses.replace(INPUTS, origin=origin, start_km=start[0],
                                     start_long_km=start[1], return_km=start[2])
        back = f"-back-to-{start[2]:g}km" if start[2] else ""
        for trame in generator.candidates(template, Goal(RACE, distance, firsts=FIRSTS),
                                          inputs, CATALOGUE):
            yield pytest.param((template, trame), id=f"{template.slug}-{trame.candidate}-"
                                                     f"{start[0]}km{back}-{origin}")


@pytest.fixture(params=list(_trames()))
def generated(request):
    return request.param


def _builds(trame):
    return [week for week in trame.weeks if week.phase in generator.BUILD_PHASES
            and not week.deload]


# ------------------------------------------------------------------ what every template promises


def test_the_trame_ends_with_the_taper_on_the_race_week(generated):
    template, trame = generated
    assert trame.weeks[-1].label == iso_week.of(RACE)
    assert [week.phase for week in trame.weeks[-template.taper_weeks:]] == \
        [PlanPhase.TAPER] * template.taper_weeks
    ranks = [generator.BUILD_PHASES.index(week.phase) for week in trame.weeks
             if week.phase in generator.BUILD_PHASES]
    assert ranks == sorted(ranks)


def test_no_build_week_climbs_faster_than_the_ramp(generated):
    _, trame = generated
    for before, week in itertools.pairwise(_builds(trame)):
        assert week.volume_km <= before.volume_km * 1.1 + ROUNDING_KM, week.label
        assert week.long_run_km <= before.long_run_km * 1.1 + ROUNDING_KM, week.label


def test_the_peak_never_exceeds_the_templates_share_of_the_volume_held(generated):
    template, trame = generated
    held = max(trame.hypotheses.held_km, trame.hypotheses.start_km)
    assert max(week.volume_km for week in trame.weeks) <= \
        held * template.peak_pct_of_held / 100 + ROUNDING_KM
    assert max(week.long_run_km for week in trame.weeks) <= template.long_run_km_max


def test_volume_and_levels_never_climb_in_the_same_week(generated):
    """Read on a type's exposures after its first, served one level below."""
    _, trame = generated
    levels, seen = {}, set()
    for before, week in itertools.pairwise(trame.weeks):
        keys = [key for key in trame.keys if key.week == week.label and key.level is not None]
        known = [key for key in keys if key.session_type in seen]
        if week.phase in generator.BUILD_PHASES and (
                week.deload or (week.volume_km > before.volume_km + ROUNDING_KM / 2
                                and not before.deload)):
            assert all(key.level <= levels.get(key.intent, key.level)
                       for key in known), week.label
        levels.update({key.intent: key.level for key in known})
        seen.update(key.session_type for key in keys)


def test_every_key_session_is_a_type_of_its_intent_at_the_size_of_its_level(generated):
    _, trame = generated
    for key in trame.keys:
        if key.role in (KeyRole.TEST, KeyRole.FIRST):
            continue
        kind = CATALOGUE.named(key.session_type)
        week = trame.week(key.week)
        assert kind.intent == key.intent and week.phase in kind.phases
        assert 0 <= key.level <= CATALOGUE.levels
        assert key.size == session_types.size_at(kind, key.level, CATALOGUE.levels,
                                                 week.volume_km)
        if key.size is not None and session_types.repeated(kind):
            assert (key.dose, key.blocks) == (session_types.dose(kind, key.size), None)
        else:
            assert (key.dose, key.blocks) == (None, session_types.expand(kind, key.size))


def test_the_taper_cuts_progressively_within_its_band(generated):
    template, trame = generated
    taper = [week for week in trame.weeks if week.phase == PlanPhase.TAPER]
    peak = _builds(trame)[-1].volume_km
    cuts = [1 - week.volume_km / peak for week in taper]
    assert cuts == sorted(cuts), "the cut deepens towards the race"
    mean = sum(cuts) / len(cuts) * 100
    assert template.taper_cut_pct.low - 1 <= mean <= template.taper_cut_pct.high + 1


def test_no_deload_falls_on_the_week_before_the_taper(generated):
    _, trame = generated
    taper = next(index for index, week in enumerate(trame.weeks)
                 if week.phase == PlanPhase.TAPER)
    assert not trame.weeks[taper - 1].deload


def test_a_flagship_session_never_falls_in_a_deload(generated):
    _, trame = generated
    for key in trame.keys:
        if key.role == KeyRole.FLAGSHIP:
            assert not trame.week(key.week).deload, key.week


def test_each_first_time_is_placed_on_a_quiet_build_week_or_named_a_risk(generated):
    _, trame = generated
    weeks = {week.label: week for week in trame.weeks}
    firsts = [key for key in trame.keys if key.role == KeyRole.FIRST]
    unplaced = [risk.workout for risk in trame.risks if risk.kind == TrameRisk.FIRST_UNPLACED]
    assert sorted([key.transition for key in firsts] + unplaced) == sorted(FIRSTS)
    for key in firsts:
        week = weeks[key.week]
        assert week.phase in generator.BUILD_PHASES and not week.deload
        assert key.week != _builds(trame)[0].label, "the first build week changes nothing else"
    per_week = [key.week for key in firsts]
    assert all(per_week.count(week) <= trame.hypotheses.transitions_max for week in per_week)
    positions = [(key.week, key.position) for key in trame.keys]
    assert len(positions) == len(set(positions))


def test_the_same_inputs_give_the_same_trame(generated):
    template, trame = generated
    assert generator.preparation(template, trame.goal, trame.levers, trame.hypotheses,
                                 CATALOGUE, candidate=trame.candidate) == trame


# ------------------------------------------------------------------ the rules one by one


def _specific(inputs=INPUTS, template=HALF, catalogue=CATALOGUE, distance=21.1):
    """The candidate that serves its second quality from the development on."""
    return generator.preparation(template, Goal(RACE, distance),
                                 generator.candidate_levers(template)["specific"], inputs,
                                 catalogue, candidate="specific")


def _balanced(inputs=INPUTS, template=HALF, catalogue=CATALOGUE):
    return generator.preparation(template, Goal(RACE, 21.1),
                                 generator.candidate_levers(template)["balanced"], inputs,
                                 catalogue, candidate="balanced")


def _qualities(trame, week):
    return [key for key in trame.keys if key.week == week.label
            and key.slot_role in (SlotRole.HARD, SlotRole.MODERATE)]


def _reminders(trame, week):
    return [key for key in trame.keys if key.week == week.label
            and key.slot_role == SlotRole.REMINDER]


def _levels(trame, intent, phase=None):
    return [(trame.week(key.week), key.level) for key in trame.keys if key.intent == intent
            and (phase is None or trame.week(key.week).phase == phase)]


def test_the_window_starts_as_late_as_its_levers_allow_never_before_the_origin():
    trame = _balanced()
    assert len(trame.weeks) == 2 + 5 + 6, "taper, the balanced specific block, the longest development"
    late = _balanced(dataclasses.replace(INPUTS, origin="2031-W08"))
    assert late.weeks[0].label == "2031-W08"
    assert TrameRisk.WINDOW_SHORT in {risk.kind for risk in late.risks}


def _slugs(intent):
    return tuple(kind.slug for kind in CATALOGUE.serving(intent))


def test_an_intent_s_level_climbs_one_step_on_a_week_that_holds_its_volume():
    trame = _balanced(dataclasses.replace(INPUTS, types_run=_slugs(SessionIntent.THRESHOLD)))
    levels = [(week, level) for week, level in _levels(trame, SessionIntent.THRESHOLD)
              if week.phase != PlanPhase.TAPER]
    # A deload serves its quality a level lower and climbs nothing: the weeks around it are
    # read against each other.
    served = [(week, level) for week, level in levels if not week.deload]
    assert served[0][1] == 0
    weeks = [week.label for week in trame.weeks]
    for (_, low), (week, high) in itertools.pairwise(served):
        # A deload cuts the volume it comes back to: the week after it is read against the
        # last week that built.
        previous = next(earlier for earlier in reversed(trame.weeks[:weeks.index(week.label)])
                        if not earlier.deload)
        assert high - low in (0, 1), week.label
        if week.volume_km > previous.volume_km:
            assert high == low, week.label
    for week, level in levels:
        if week.deload:
            before = [held for earlier, held in served if earlier.label < week.label]
            assert not before or level == max(before[-1] - 1, 0), week.label
    assert served[-1][1] > served[0][1]


def test_the_level_belongs_to_the_intent_across_the_phases():
    without = dataclasses.replace(CATALOGUE, types=tuple(
        kind for kind in CATALOGUE.types if kind.intent != SessionIntent.RACE_PACE))
    # The specific candidate serves its second quality, a threshold, from the development.
    trame = _specific(_runs(5), catalogue=without)
    development = [(week, level) for week, level in
                   _levels(trame, SessionIntent.THRESHOLD, PlanPhase.DEVELOPMENT)
                   if not week.deload]
    specific = [(week, level) for week, level in
                _levels(trame, SessionIntent.THRESHOLD, PlanPhase.SPECIFIC) if not week.deload]
    assert specific[0][1] >= development[-1][1] > 0, "the specific block does not start over"


THRESHOLDS = _slugs(SessionIntent.THRESHOLD)


def test_a_lineage_s_level_starts_its_intent_and_a_new_type_one_level_below():
    held = dataclasses.replace(INPUTS, lineages=(("threshold", 3),))
    trame = _balanced(held)
    new = next(key for key in trame.keys if key.intent == SessionIntent.THRESHOLD)
    # A deload serves it one level lower still.
    assert (new.session_type, new.level) == \
        ("threshold-3min", 2 - trame.week(new.week).deload), "rule n8"
    run = _balanced(dataclasses.replace(held, types_run=THRESHOLDS))
    known = next(key for key in run.keys if key.intent == SessionIntent.THRESHOLD)
    assert known.level == 3 - run.week(known.week).deload
    assert known.dose == session_types.dose(CATALOGUE.named("threshold-3min"), 9)
    three = dataclasses.replace(CATALOGUE, types=tuple(
        kind for kind in CATALOGUE.types
        if kind.intent != SessionIntent.THRESHOLD or session_types.repeated(kind)))
    served = [key for key in _balanced(held, catalogue=three).keys
              if key.intent == SessionIntent.THRESHOLD]
    again = next(key for index, key in enumerate(served)
                 if key.session_type in {other.session_type for other in served[:index]})
    assert again.level >= 3, "the intent's level goes on unchanged"


def test_each_taper_week_serves_one_level_less_than_the_week_before():
    trame = _balanced(dataclasses.replace(INPUTS, lineages=(("race_pace", 5),),
                                          types_run=_slugs(SessionIntent.RACE_PACE)))
    built = _levels(trame, SessionIntent.RACE_PACE, PlanPhase.SPECIFIC)[-1][1]
    taper = [level for _, level in _levels(trame, SessionIntent.RACE_PACE, PlanPhase.TAPER)]
    assert taper == [built - 1, built - 2]


def test_a_week_no_type_is_eligible_for_carries_no_key_session_there_a_risk():
    without = dataclasses.replace(CATALOGUE, types=tuple(
        kind for kind in CATALOGUE.types if kind.intent != SessionIntent.RACE_PACE))
    trame = _balanced(catalogue=without)
    assert not [key for key in trame.keys if key.intent == SessionIntent.RACE_PACE]
    assert {(risk.intent, risk.phase) for risk in trame.risks
            if risk.kind == TrameRisk.NO_SESSION_TYPE} == {("race_pace", PlanPhase.TAPER)}, \
        "the specific block's hard slot serves its next intent"
    taper = [key for key in trame.keys if trame.week(key.week).phase == PlanPhase.TAPER]
    assert [key.slot_role for key in taper] == [SlotRole.REMINDER] * 2
    assert {key.position for key in taper} == {1}, "the week's key sessions are numbered from 1"


def test_a_missing_or_stale_calibration_opens_the_window_with_a_test():
    trame = _balanced(dataclasses.replace(INPUTS, calibrated=False))
    first = [key for key in trame.keys if key.week == trame.weeks[0].label]
    assert first[0].role == KeyRole.TEST and first[0].dose is None
    assert all(key.role != KeyRole.TEST for key in _balanced().keys)


def _rises(trame):
    """The build weeks whose volume rises from the build week before."""
    return [week.label for before, week in itertools.pairwise(_builds(trame))
            if week.volume_km > before.volume_km + ROUNDING_KM / 2]


def _development(trame):
    return [week for week in _builds(trame) if week.phase == PlanPhase.DEVELOPMENT]


def test_below_the_volume_held_before_a_race_every_volume_week_climbs_back():
    low = dataclasses.replace(INPUTS, start_km=30, held_km=60)
    back = _balanced(dataclasses.replace(low, return_km=39))
    climbs = math.ceil(math.log(39 / 30) / math.log(1.1))
    development = _development(back)
    assert len(_rises(_balanced(low))) < climbs, "the alternation alone climbs fewer weeks"
    assert _rises(back)[:climbs] == [week.label for week in development[1:climbs + 1]], (
        "every build week climbs, one after the other, until the ramp brings it back")
    assert development[climbs].volume_km >= 39
    assert development[climbs + 1].volume_km == development[climbs].volume_km, (
        "back at the level, the volume and the levels alternate again")


def test_a_development_too_short_to_climb_back_climbs_every_build_week():
    low = dataclasses.replace(INPUTS, start_km=30, held_km=60)
    back = _balanced(dataclasses.replace(low, return_km=45))
    assert [week.label for week in _development(back)[1:]] == \
        [label for label in _rises(back) if label <= _development(back)[-1].label]
    assert max(week.volume_km for week in back.weeks) < 45
    assert max(week.volume_km for week in back.weeks) > \
        max(week.volume_km for week in _balanced(low).weeks)


def test_a_level_to_climb_back_to_under_the_start_changes_nothing():
    assert _balanced(dataclasses.replace(INPUTS, return_km=INPUTS.start_km - 5)).weeks == \
        _balanced().weeks


def test_the_athlete_s_time_caps_the_peak_and_says_so():
    tight = _balanced(dataclasses.replace(INPUTS, minutes_per_week=240))
    assert max(week.volume_km for week in tight.weeks) <= 240 * 60 / 360 + ROUNDING_KM
    assert TrameRisk.TIME_BOUND in {risk.kind for risk in tight.risks}


def test_a_volume_held_under_the_template_s_domain_is_a_risk():
    low = _balanced(dataclasses.replace(INPUTS, start_km=20, held_km=25))
    assert TrameRisk.BELOW_DOMAIN in {risk.kind for risk in low.risks}


def test_the_specific_block_carries_growing_segments_at_goal_pace():
    trame = _balanced()
    segments = [week.segment.km for week in trame.weeks
                if week.phase == PlanPhase.SPECIFIC and week.segment]
    assert segments and segments == sorted(segments)


def _general(level, inputs=INPUTS):
    return generator.general(TEMPLATES.general_at(level), inputs, CATALOGUE)


def test_a_general_block_after_a_recovery_opens_on_a_week_of_resumption():
    low = dataclasses.replace(INPUTS, start_km=24)
    plain = _general(GeneralLevel.MAINTAIN, low)
    trame = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN), low, CATALOGUE,
                              resumes=True)
    first, second = trame.weeks[:2]
    assert first.volume_km == 24 < plain.weeks[0].volume_km, "the volume it starts from"
    assert first.qualities == 0 and first.segment is None and not _qualities(trame, first)
    assert len(_reminders(trame, first)) == 1, "the reminder stays"
    assert 0 < first.long_run_km <= plain.weeks[0].long_run_km, "held by its share"
    assert second.volume_km == plain.weeks[0].volume_km, "the climb starts the week after"
    assert second.qualities == plain.weeks[0].qualities


def test_a_general_block_holds_its_level_s_band():
    maintain = _general(GeneralLevel.MAINTAIN)
    assert maintain.kind == CycleKind.GENERAL and len(maintain.weeks) == 4
    assert all(35 <= week.volume_km <= 40 for week in maintain.weeks), "70-80 % of 50 km"
    assert [len(_qualities(maintain, week)) for week in maintain.weeks] == [2] * 4, \
        "every day open: two qualities a week"
    assert all(len(_reminders(maintain, week)) == 1 for week in maintain.weeks)
    progress = _general(GeneralLevel.PROGRESS)
    volumes = [week.volume_km for week in progress.weeks]
    assert volumes == sorted(volumes) and volumes[-1] <= 50 + ROUNDING_KM
    light = _general(GeneralLevel.LIGHT, dataclasses.replace(
        INPUTS, types_run=_slugs(SessionIntent.FIRST_THRESHOLD)))
    hard = [key for key in light.keys if key.slot_role == SlotRole.HARD]
    assert [len(_qualities(light, week)) for week in light.weeks] == [1] * 4, \
        "one quality a week, every day open"
    assert {key.intent for key in hard} == {SessionIntent.FIRST_THRESHOLD}
    assert {key.level for key in hard} == {0}, "its level holds"
    assert {(key.intensity.band.low, key.intensity.band.high) for key in hard} == {(90, 95)}


def test_a_general_block_s_level_climbs_each_week_its_volume_holds():
    four = dataclasses.replace(INPUTS, start_km=38, lineages=(("mixed", 2),),
                               types_run=("mixed-ladder",), runs_per_week=4)
    maintain = _general(GeneralLevel.MAINTAIN, four)
    hard = [key for key in maintain.keys if key.slot_role == SlotRole.HARD]
    assert [week.segment is not None for week in maintain.weeks] == [True, False, True, True]
    assert [key.session_type for key in hard] == [
        "mixed-ladder", "mixed-ladder", "mixed-ladder", "mixed-pyramid"], \
        "the pyramid, a fixed form, waits until its first time one level below reaches its entry"
    assert [key.level for key in hard] == [1, 3, 3, 3], \
        "a week whose long run is active serves its hard session a level lower"
    assert [key.size for key in hard] == [19, 22, 22, None]
    assert hard[3].blocks == CATALOGUE.named("mixed-pyramid").blocks and hard[3].dose is None
    progress = _general(GeneralLevel.PROGRESS, dataclasses.replace(four, lineages=(),
                                                                    start_km=40))
    assert [week.volume_km for week in progress.weeks] == [43.2, 46.7, 50.0, 50.0]
    assert [key.level for key in progress.keys if key.slot_role == SlotRole.HARD] == \
        [0, 0, 0, 0], ("it climbs once its volume holds at the band's top, and that week's "
                       "active long run takes the step back: half a quality")


def test_a_long_run_at_its_cap_grows_in_intensity_in_turn_and_lightens_one_quality():
    # 75 minutes at 6:00 per km cap the long run at 12.5 km, under 30 % of the volume.
    four = dataclasses.replace(INPUTS, start_km=40, start_long_km=10.5, runs_per_week=4)
    block = _general(GeneralLevel.PROGRESS, four)
    capped = [week for week in block.weeks if week.long_run_km >= 12.5 - ROUNDING_KM]
    assert [week.segment for week in block.weeks if week not in capped] == [None, None], \
        "below its cap a long run grows in duration, easy"
    assert [(week.segment.domain, week.segment.rising) for week in capped] == [
        (PaceDomain.EFFORT_MARATHON, False), (PaceDomain.FIRST_THRESHOLD, True)], \
        "the formats follow the calendar: progressive, easy, marathon finish"
    assert all(week.segment.km <= week.long_run_km * 0.4 + ROUNDING_KM for week in capped)
    later = _general(GeneralLevel.PROGRESS, dataclasses.replace(four, origin="2030-W31"))
    assert later.week("2030-W33").segment.domain == block.week("2030-W33").segment.domain, \
        "the turn of a week is the calendar's, whatever version holds it"


def test_the_reminder_is_flat_strides_under_five_runs_and_alternates_from_five():
    reminders = {runs: [key.session_type for key in _general(
        GeneralLevel.MAINTAIN, dataclasses.replace(INPUTS, runs_per_week=runs)).keys
        if key.slot_role == SlotRole.REMINDER] for runs in (4, 6)}
    assert reminders[4] == ["strides"] * 4
    assert reminders[6] == ["strides", "short-hills"] * 2


def test_a_specific_block_ends_its_long_runs_at_the_goal_pace_a_marathon_s_in_turn():
    half = _balanced(_runs(5))
    specific = [week for week in half.weeks if week.phase == PlanPhase.SPECIFIC]
    assert all((week.segment is None) == week.deload for week in specific), \
        "every week of the half's block but its deloads"
    assert {week.segment.domain for week in specific if week.segment} == {PaceDomain.GOAL_PACE}
    shares = [week.segment.km / week.long_run_km for week in specific if week.segment]
    assert shares == sorted(shares) and shares[0] >= 0.19 and shares[-1] <= 0.51
    marathon = TEMPLATES.preparation_for(42.2, RaceTerrain.ROAD)
    goal = generator.Goal(RACE, 42.2, RaceTerrain.ROAD)
    trame = generator.candidates(marathon, goal, _runs(5), CATALOGUE)[1]
    worked = [week.segment is not None for week in trame.weeks
              if week.phase == PlanPhase.SPECIFIC and not week.deload]
    assert True in worked and False in worked, "a long one easy, one with the goal pace"
    assert all(week.segment is None for week in trame.weeks if week.phase == PlanPhase.TAPER)


def test_from_five_runs_the_general_hard_slot_serves_two_mixed_for_one_first_threshold():
    four = dataclasses.replace(INPUTS, start_km=38, runs_per_week=4)
    weeks = 9
    inputs = {runs: dataclasses.replace(four, runs_per_week=runs) for runs in (4, 5)}
    hard = {runs: [key.intent for key in _general(GeneralLevel.MAINTAIN, value).keys
                   if key.slot_role == SlotRole.HARD] for runs, value in inputs.items()}
    assert hard[4] == [SessionIntent.MIXED] * 4, "under five runs, always a mixed session"
    assert hard[5] == [SessionIntent.MIXED, SessionIntent.MIXED,
                       SessionIntent.FIRST_THRESHOLD, SessionIntent.MIXED]
    later = _general(GeneralLevel.MAINTAIN, dataclasses.replace(
        inputs[5], origin=iso_week.shift("2030-W30", weeks)))
    assert [key.intent for key in later.keys if key.slot_role == SlotRole.HARD] == hard[5], \
        "the turns follow the calendar: a block three weeks on the beat takes the same turns"


def test_a_small_volume_held_is_its_own_general_band():
    small = _general(GeneralLevel.MAINTAIN, dataclasses.replace(INPUTS, start_km=30,
                                                                 held_km=30))
    assert all(week.volume_km == 30 for week in small.weeks)


def test_a_recovery_comes_back_within_its_band_without_a_quality_session():
    trame = generator.recovery(TEMPLATES.recovery_after(42.2), INPUTS)
    assert trame.kind == CycleKind.RECOVERY and trame.keys == ()
    assert [week.volume_km for week in trame.weeks] == [15.0, 25.0], "30 then 50 % of 50 km"


def test_a_recovery_week_has_no_long_run_and_easy_runs_of_an_hour_at_most():
    recovery = TEMPLATES.recovery_after(42.2)
    trame = generator.recovery(recovery, INPUTS)
    assert all(week.long_run_km == 0 for week in trame.weeks), "no long run"
    assert all(week.run_km_max == 10.0 for week in trame.weeks), "60 min at 6:00/km"
    [extended] = generator.recovery_extension(recovery, INPUTS).weeks
    assert (extended.long_run_km, extended.run_km_max) == (0, 10.0)
    paceless = generator.recovery(recovery, dataclasses.replace(INPUTS, easy_pace_s=None))
    assert all(week.run_km_max is None for week in paceless.weeks), "no pace, no km"
    general = _general(GeneralLevel.MAINTAIN, INPUTS)
    assert all(week.run_km_max is None for week in general.weeks)


def test_a_rebuild_climbs_from_its_floor_to_the_volume_held():
    trame = generator.rebuild(TEMPLATES.rebuild, dataclasses.replace(INPUTS, start_km=5))
    volumes = [week.volume_km for week in trame.weeks]
    assert volumes[0] == 25.0 and volumes[-1] == 50.0
    for before, week in itertools.pairwise(volumes):
        assert week <= before * 1.1 + ROUNDING_KM


def test_no_week_carries_more_quality_sessions_than_rule_n1_allows():
    template = TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD)
    goal = Goal(dt.date(2030, 11, 1), 21.1)
    free = generator.candidates(template, goal, INPUTS, CATALOGUE)[2]
    assert max(week.qualities for week in free.weeks) == 2
    capped = generator.candidates(template, goal, dataclasses.replace(INPUTS, qualities_max=1),
                                  CATALOGUE)[2]
    assert max(week.qualities for week in capped.weeks) == 1
    assert all(len(_qualities(capped, week)) <= 1 for week in capped.weeks)
    general = _general(GeneralLevel.MAINTAIN, dataclasses.replace(INPUTS, qualities_max=0))
    assert all(not _qualities(general, week) and week.qualities == 0
               for week in general.weeks)


def test_a_first_time_no_quiet_week_can_hold_is_a_risk():
    many = tuple(f"first-{index}" for index in range(40))
    trame = generator.preparation(HALF, Goal(RACE, 21.1, firsts=many),
                                  generator.candidate_levers(HALF)["balanced"], INPUTS,
                                  CATALOGUE)
    placed = [key for key in trame.keys if key.role == KeyRole.FIRST]
    assert placed and len(placed) < len(many)
    assert [risk.workout for risk in trame.risks if risk.kind == TrameRisk.FIRST_UNPLACED] \
        == list(many[len(placed):])


# ------------------------------------------------------------------ slots and the week


def _runs(runs, **changes):
    return dataclasses.replace(INPUTS, runs_per_week=runs, **changes)


def test_the_runs_a_week_give_the_week_its_qualities():
    assert {week.qualities for week in _balanced(_runs(1)).weeks} == {0}
    assert {week.qualities for week in _balanced(_runs(4)).weeks} == {1}
    five = _balanced(_runs(5))
    assert {week.qualities for week in five.weeks
            if week.phase == PlanPhase.SPECIFIC and not week.deload} == {2}
    assert {week.qualities for week in five.weeks if week.phase == PlanPhase.DEVELOPMENT} \
        == {1}, "the balanced candidate's second quality comes with the specific block"
    assert {week.qualities for week in five.weeks if week.deload} == {1}, "a deload: one"
    assert [risk.kind for risk in _balanced(_runs(2)).risks
            if risk.kind == TrameRisk.FEW_RUNS] == [TrameRisk.FEW_RUNS]
    assert not [risk for risk in five.risks if risk.kind == TrameRisk.FEW_RUNS]


def test_runs_declared_above_the_days_open_hold_the_days_and_say_so():
    above = _balanced(_runs(6, days_open=4))
    assert {week.qualities for week in above.weeks} == {1}, "four days: one quality"
    assert [(risk.value, risk.reference) for risk in above.risks
            if risk.kind == TrameRisk.RUNS_ABOVE_DAYS] == [(6.0, 4.0)]
    assert not [risk for risk in _balanced(_runs(4, days_open=6)).risks
                if risk.kind == TrameRisk.RUNS_ABOVE_DAYS]


def test_the_two_qualities_of_a_week_never_serve_one_intent_the_hard_one_first():
    trame = _balanced(_runs(5))
    for week in trame.weeks:
        served = _qualities(trame, week)
        if week.deload:
            assert [key.slot_role for key in served] == [SlotRole.MODERATE], week.label
            continue
        assert [key.slot_role for key in served] == \
            [SlotRole.HARD, SlotRole.MODERATE][:len(served)]
        assert len({key.intent for key in served}) == len(served), week.label


def test_every_week_carries_one_reminder_never_a_quality_that_alternates():
    trame = _balanced(_runs(5))
    reminders = [key for key in trame.keys if key.slot_role == SlotRole.REMINDER]
    assert len(reminders) == len(trame.weeks)
    assert {(key.intent, key.workout, key.level) for key in reminders} == {
        (SessionIntent.SPEED, "strides", 0)}
    build = [key.session_type for key in reminders
             if trame.week(key.week).phase != PlanPhase.TAPER]
    assert build[:4] == ["strides", "short-hills", "strides", "short-hills"]


def test_the_specific_block_holds_the_volume_and_climbs_the_levels():
    trame = _balanced(_runs(5, types_run=THRESHOLDS))
    specific = [week for week in trame.weeks
                if week.phase == PlanPhase.SPECIFIC and not week.deload]
    assert len({week.volume_km for week in specific}) == 1, "the volume holds"
    moderate = [key.level for key in trame.keys if key.slot_role == SlotRole.MODERATE
                and not trame.week(key.week).deload]
    assert moderate == sorted(moderate) and moderate[-1] - moderate[0] == len(moderate) - 1, \
        "one level each build week"


def test_a_slot_serves_the_type_served_least_recently():
    trame = _specific(_runs(5))
    moderate = [key.session_type for key in trame.keys if key.slot_role == SlotRole.MODERATE]
    assert tuple(moderate[:6]) == THRESHOLDS, "every type once, in the catalogue's order"
    assert all(before != after for before, after in itertools.pairwise(moderate))


def test_the_heavy_sessions_come_last_spaced_and_never_in_a_deload():
    trame = _balanced(_runs(5))
    heavy = [key for key in trame.keys if key.slot_role == SlotRole.HARD
             and CATALOGUE.named(key.session_type).fatigue == FatigueClass.HEAVY
             and trame.week(key.week).phase == PlanPhase.SPECIFIC]
    specific = [week for week in trame.weeks if week.phase == PlanPhase.SPECIFIC]
    loaded = [week.label for week in specific if not week.deload]
    assert heavy and {key.week for key in heavy} <= set(loaded[-3:]), \
        "three at most, the last weeks"
    assert all(not trame.week(key.week).deload for key in heavy)


def test_an_active_long_run_lightens_the_only_quality_of_the_week():
    held = {"lineages": (("race_pace", 5),), "types_run": ("goal-pace-10min",)}
    four, five = _balanced(_runs(4, **held)), _balanced(_runs(5, **held))

    def first_race_pace(trame):
        return next(key for key in trame.keys if key.intent == SessionIntent.RACE_PACE)
    assert four.week(first_race_pace(four).week).segment is not None
    assert first_race_pace(four).level == first_race_pace(five).level - 1


def test_the_long_run_stays_within_the_minutes_its_runs_allow():
    four = _balanced(_runs(4))
    assert max(week.long_run_km for week in four.weeks) <= 75 * 60 / 360 + ROUNDING_KM
    six = _balanced(_runs(6))
    assert max(week.long_run_km for week in six.weeks) > \
        max(week.long_run_km for week in four.weeks)
    marathon = TEMPLATES.preparation_for(42.2, RaceTerrain.ROAD)
    assert marathon.long_run_minutes_by_runs == (), "the marathon is not capped by its runs"


def test_a_flagship_session_is_a_type_the_catalogue_declares_flagship():
    flagged = dataclasses.replace(CATALOGUE, types=tuple(
        dataclasses.replace(kind, flagship=kind.slug == "goal-pace-10min")
        for kind in CATALOGUE.types))
    trame = _balanced(_runs(5), catalogue=flagged)
    assert {key.session_type for key in trame.keys if key.role == KeyRole.FLAGSHIP} == {
        "goal-pace-10min"}
    assert {key.session_type for key in _balanced(_runs(5)).keys
            if key.role == KeyRole.FLAGSHIP} == {"race-pace-blocks"}


def _intents(trame, role, phase):
    return [key.intent for key in trame.keys if key.slot_role == role
            and trame.week(key.week).phase == phase]


@pytest.mark.parametrize("distance", [10, 21.1])
@pytest.mark.parametrize("runs", [3, 5])
def test_the_development_hard_session_turns_between_mixed_and_vo2(distance, runs):
    template = TEMPLATES.preparation_for(distance, RaceTerrain.ROAD)
    trame = _specific(_runs(runs), template, distance=distance)
    hard = _intents(trame, SlotRole.HARD, PlanPhase.DEVELOPMENT)
    assert set(hard) == {SessionIntent.MIXED, SessionIntent.VO2}
    assert hard.count(SessionIntent.VO2) <= -(-len(hard) // 3), "a mono every third week"
    vo2 = [key for key in trame.keys if key.intent == SessionIntent.VO2]
    assert {key.workout for key in vo2} == {"vo2"}
    assert {key.session_type for key in vo2} <= {"vo2-1000s", "vo2-400s"}


def test_the_second_quality_is_a_threshold_between_marathon_and_half_effort_when_specific():
    trame = _specific(_runs(5))
    moderate = [key for key in trame.keys if key.slot_role == SlotRole.MODERATE]
    assert {key.intent for key in moderate} == {SessionIntent.THRESHOLD}
    bands = {trame.week(key.week).phase: (key.intensity.band.low, key.intensity.band.high)
             for key in moderate if key.intensity is not None}
    assert bands == {PlanPhase.DEVELOPMENT: (90, 95), PlanPhase.SPECIFIC: (86, 93)}


def test_a_marathon_of_four_runs_or_fewer_takes_threshold_intervals_for_its_one_quality():
    marathon = TEMPLATES.preparation_for(42.2, RaceTerrain.ROAD)
    four = _specific(_runs(4), marathon, distance=42.2)
    assert set(_intents(four, SlotRole.HARD, PlanPhase.DEVELOPMENT)) == \
        {SessionIntent.THRESHOLD}
    five = _specific(_runs(5), marathon, distance=42.2)
    assert set(_intents(five, SlotRole.HARD, PlanPhase.DEVELOPMENT)) == \
        {SessionIntent.MIXED, SessionIntent.VO2}
    assert set(_intents(five, SlotRole.MODERATE, PlanPhase.DEVELOPMENT)) == \
        {SessionIntent.THRESHOLD}


@pytest.mark.parametrize(("distance", "phases"), [
    (30, (PlanPhase.SPECIFIC,)), (80, (PlanPhase.DEVELOPMENT, PlanPhase.SPECIFIC))])
def test_trail_and_ultra_serve_a_threshold_beside_their_hills_from_five_runs(distance, phases):
    template = TEMPLATES.preparation_for(distance, RaceTerrain.TRAIL)
    trame = _specific(_runs(5), template, distance=distance)
    for phase in phases:
        assert set(_intents(trame, SlotRole.HARD, phase)) == {SessionIntent.HILLS}
        assert set(_intents(trame, SlotRole.MODERATE, phase)) == {SessionIntent.THRESHOLD}
        assert {week.qualities for week in trame.weeks
                if week.phase == phase and not week.deload} == {2}
    three = _specific(_runs(3), template, distance=distance)
    assert not [key for key in three.keys if key.slot_role == SlotRole.MODERATE
                and three.week(key.week).phase == phases[-1]
                and not three.week(key.week).deload], "one quality under five runs"


@pytest.mark.parametrize("runs", [3, 4, 5, 6])
def test_every_slot_of_every_template_finds_a_session_type(runs):
    for distance, terrain in GOALS:
        template = TEMPLATES.preparation_for(distance, terrain)
        for trame in generator.candidates(template, Goal(RACE, distance), _runs(runs),
                                          CATALOGUE):
            assert TrameRisk.NO_SESSION_TYPE not in {risk.kind for risk in trame.risks}, \
                f"{template.slug} {trame.candidate} at {runs} runs"


def test_a_long_run_held_by_its_share_takes_its_formats_once_at_that_ceiling():
    # 80 minutes at 5:30 per km allow 14.5 km; 30 % of the peak holds the long run first.
    inputs = _runs(5, start_km=38, start_long_km=12, held_km=45, easy_pace_s=330)
    trame = _balanced(inputs)
    development = [week for week in trame.weeks
                   if week.phase == PlanPhase.DEVELOPMENT and not week.deload]
    ceiling = max(week.long_run_km for week in development)
    assert ceiling < 80 * 60 / 330 - ROUNDING_KM, "the share holds it under the minutes"
    assert all(week.segment is None for week in development
               if week.long_run_km < ceiling - ROUNDING_KM), "below its ceiling, easy"
    assert any(week.segment is not None for week in development), \
        "at its ceiling, it grows in intensity"


def test_the_general_long_run_takes_thirty_percent_of_the_week_the_light_level_a_quarter():
    # 85 minutes at 5:00 per km allow 17 km: the share holds the long run first.
    inputs = dataclasses.replace(INPUTS, start_km=40, start_long_km=20, runs_per_week=6,
                                 easy_pace_s=300)
    for level, share in ((GeneralLevel.MAINTAIN, 0.30), (GeneralLevel.PROGRESS, 0.30),
                         (GeneralLevel.LIGHT, 0.25)):
        block = _general(level, inputs)
        assert all(abs(week.long_run_km - week.volume_km * share) <= ROUNDING_KM
                   for week in block.weeks), level


def test_a_specific_block_climbs_its_long_run_a_step_a_week_towards_its_share():
    marathon = TEMPLATES.preparation_for(42.2, RaceTerrain.ROAD)
    inputs = _runs(5, start_km=60, start_long_km=22, held_km=65, easy_pace_s=320)
    trame = _balanced(inputs, marathon)
    specific = [week for week in trame.weeks if week.phase == PlanPhase.SPECIFIC]
    built = [week for week in specific if not week.deload]
    assert len({week.volume_km for week in built}) == 1, "the volume holds"
    longs = [week.long_run_km for week in built]
    assert longs == sorted(longs) and longs[-1] > longs[0], "the long run climbs"
    assert all(after <= before * 1.1 + ROUNDING_KM
               for before, after in itertools.pairwise(longs)), "a step at most"
    assert longs[-1] <= min(marathon.long_run_km_max, built[0].volume_km * 0.35) + ROUNDING_KM
    development = max(week.long_run_km for week in trame.weeks
                      if week.phase == PlanPhase.DEVELOPMENT)
    assert longs[0] == development, "the week that adds a quality holds the long run"
    short = TEMPLATES.preparation_for(10, RaceTerrain.ROAD)
    ten = _balanced(_runs(5), short)
    assert len({week.long_run_km for week in ten.weeks
                if week.phase == PlanPhase.SPECIFIC and not week.deload}) == 1, \
        "a specific block whose share is the development's holds the long run"


def test_a_peak_the_ramp_holds_under_the_template_s_share_is_a_risk():
    def kinds(**changes):
        trame = _balanced(_runs(5, **changes))
        return {risk.kind: risk for risk in trame.risks}
    low = kinds(start_km=38, held_km=45)[TrameRisk.RAMP_BOUND]
    assert (low.value, low.reference) == (46.0, 54.0), "two volume weeks lift 38 km to 46"
    assert TrameRisk.RAMP_BOUND not in kinds(start_km=45, held_km=45), "the ramp reaches 54"
    timed = kinds(start_km=38, held_km=45, minutes_per_week=200, easy_pace_s=330)
    assert TrameRisk.TIME_BOUND in timed and TrameRisk.RAMP_BOUND not in timed, \
        "the time holds it first"


# ------------------------------------------------------------------ strength

def test_every_week_of_a_preparation_says_its_strength_by_phase(generated):
    template, trame = generated
    for week in trame.weeks:
        plan = template.phase(week.phase).strength
        assert week.strength == generator.strength_week(plan, week.deload)
    development = [week for week in trame.weeks
                   if week.phase == PlanPhase.DEVELOPMENT and not week.deload]
    assert all(week.strength.sessions == 2 and week.strength.dose == StrengthDose.FULL
               for week in development)


def test_a_deload_week_keeps_its_sessions_one_set_fewer():
    trame = generator.candidates(HALF, Goal(RACE, 21.1), INPUTS, CATALOGUE)[0]
    deload = next(week for week in trame.weeks if week.deload)
    assert deload.strength.dose == StrengthDose.REDUCED
    assert deload.strength.sessions == HALF.phase(deload.phase).strength.sessions


def test_the_taper_serves_one_reduced_session_without_eccentrics_far_from_the_race():
    trame = generator.candidates(HALF, Goal(RACE, 21.1), INPUTS, CATALOGUE)[0]
    race_week = trame.weeks[-1].strength
    assert (race_week.sessions, race_week.dose) == (1, StrengthDose.REDUCED)
    assert race_week.drop_traits == (StrengthTrait.ECCENTRIC,)
    assert race_week.last_days_before_race == 4


def test_general_recovery_and_rebuild_weeks_say_their_strength():
    general = _general(GeneralLevel.MAINTAIN, INPUTS)
    assert {week.strength.sessions for week in general.weeks} == {2}
    recovery = generator.recovery(TEMPLATES.recovery_after(42.2), INPUTS)
    assert [week.strength.dose for week in recovery.weeks] == [StrengthDose.MINIMAL,
                                                              StrengthDose.REDUCED]
    extension = generator.recovery_extension(TEMPLATES.recovery_after(42.2), INPUTS)
    assert extension.weeks[0].strength.dose == StrengthDose.REDUCED
    rebuild = generator.rebuild(TEMPLATES.rebuild, INPUTS)
    assert all(week.strength == generator.StrengthWeek(2, StrengthDose.REDUCED)
               for week in rebuild.weeks)


@pytest.mark.parametrize("peak_km", [45.0, 42.0, 40.0])
def test_a_lower_peak_chosen_never_brings_a_long_run_portion_sooner(peak_km):
    levers = generator.candidate_levers(HALF)["balanced"]
    proposed = generator.preparation(HALF, Goal(RACE, 21.1), levers, INPUTS, CATALOGUE)
    lower = generator.preparation(HALF, Goal(RACE, 21.1),
                                  dataclasses.replace(levers, peak_km=peak_km), INPUTS, CATALOGUE)
    portioned = {week.label for week in proposed.weeks if week.segment is not None}
    assert {week.label for week in lower.weeks if week.segment is not None} <= portioned
