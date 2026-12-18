"""What the coach reads of the cycles: the version in force, the week the Sunday review
prepares within it, and the goal's window while another cycle is in force."""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

import pytest
import trajectory
from conftest import CATALOGUE

from redline.analysis import cycle_report, cycle_review, weekly_dossier
from redline.coach.fr import cycle as text
from redline.model import iso_week
from redline.model import plan_generator as generator
from redline.model.cycles import CycleVersion
from redline.model.intensity import References
from redline.model.pacing import Pacing
from redline.model.vocabulary import CycleCause, CycleVersionState, GeneralLevel

TEMPLATES = trajectory.TEMPLATES


def _store(cycle: CycleVersion | None = None) -> trajectory.Store:
    store = trajectory.Store(trajectory.HALF, trajectory.RACE_ON)
    for back in range(1, trajectory.HISTORY_WEEKS + 1):
        trajectory.run_week(store, iso_week.shift(trajectory.FIRST_WEEK, -back), 30, 14)
    store.cycle = cycle
    return store


def _general(origin: str = trajectory.FIRST_WEEK) -> CycleVersion:
    trame = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN),
                              generator.Inputs(origin, 30, 14, 34, 10, 10), CATALOGUE)
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 2, CycleVersionState.ACTIVE, trame,
                        CycleCause.BLOCK_END, level=GeneralLevel.MAINTAIN)


def test_the_review_reads_the_week_it_prepares_within_the_version_in_force():
    store = _store(_general())
    lines = cycle_report.review_lines(store, iso_week.shift(trajectory.FIRST_WEEK, -1),
                                      trajectory.review_day(trajectory.FIRST_WEEK))
    assert lines[0].startswith("Cycle en cours : Préparation générale « maintenir », "
                               "version 2 (bloc suivant)")
    assert lines[1].startswith(f"  {trajectory.FIRST_WEEK} générale : ")
    beyond = cycle_report.review_lines(store, store.cycle.last_week, dt.date(2031, 1, 5))
    assert beyond[1] == f"  Aucune semaine {iso_week.shift(store.cycle.last_week, 1)} dans ce cycle."


def test_without_a_version_the_review_says_the_planner_writes_one():
    lines = cycle_report.review_lines(_store(), trajectory.FIRST_WEEK, dt.date(2030, 12, 1))
    assert lines[0].startswith("Aucun cycle en cours")


def test_the_goal_s_window_is_told_while_another_cycle_is_in_force():
    opens = trajectory.window_start()
    template = TEMPLATES.preparation_for(21.1, "road")
    assert opens >= generator.window_start(template, trajectory.RACE_ON)
    early = trajectory.review_day(generator.window_start(template, trajectory.RACE_ON))
    general = _general()
    assert cycle_report.window_line(_store(general), TEMPLATES, general,
                                    early - dt.timedelta(weeks=2)) is None
    line = cycle_report.window_line(_store(general), TEMPLATES, general, early)
    assert line is not None and "`redline cycle candidates`" in line
    week = generator.window_start(template, trajectory.RACE_ON)
    assert f"s'ouvre en {week}" in line, "the Sunday before, it opens"
    inside = cycle_report.window_line(_store(general), TEMPLATES, general,
                                      iso_week.monday(week) + dt.timedelta(days=8))
    assert inside is not None and f"est ouverte depuis {week}" in inside
    store = trajectory.simulate(through=opens).store
    assert cycle_report.window_line(store, TEMPLATES, store.cycle, early) is None, \
        "a preparation in force is the window taken"


def test_the_dossier_carries_the_cycle_and_reports_a_refusal(monkeypatch):
    store = _store(_general())
    week = iso_week.shift(trajectory.FIRST_WEEK, -1)
    today = trajectory.review_day(trajectory.FIRST_WEEK)
    found = weekly_dossier._cycle(store, week, today)
    assert found[1].startswith("Cycle en cours")

    def unreadable(*args):
        raise cycle_report.ConfigError("no general template")
    monkeypatch.setattr(cycle_report, "review_lines", unreadable)
    assert weekly_dossier._cycle(store, week, today)[1].startswith("Cycle en cours illisible")


def test_the_version_in_force_is_shown_whole():
    store = trajectory.simulate(through=trajectory.window_start()).store
    lines = cycle_report.shown(store, store.cycle, trajectory.review_day(trajectory.FIRST_WEEK))
    assert lines[0].startswith("Cycle en cours : Préparation, version 1 (créée pour l'objectif)")
    assert any(line.startswith("Préparation « half-road »") for line in lines)
    assert sum(1 for line in lines if line.startswith("  20")) == len(store.cycle.trame.weeks)


def test_a_preparation_climbing_back_tells_the_level_before_the_race():
    template = TEMPLATES.preparation_for(21.1, "road")
    goal = generator.Goal(trajectory.RACE_ON, 21.1)
    levers = generator.candidate_levers(template)["balanced"]
    inputs = generator.Inputs(trajectory.FIRST_WEEK, 30, 12, 60, 10, 10)
    told = text.HEADER_RETURN.format(level=text.number(45.0))
    back = generator.preparation(template, goal, levers,
                                 dataclasses.replace(inputs, return_km=45.0), CATALOGUE)
    assert told in cycle_report.header(back)
    assert told not in cycle_report.header(
        generator.preparation(template, goal, levers, inputs, CATALOGUE))


@pytest.mark.parametrize("cause", list(CycleCause))
def test_every_cause_has_its_words(cause):
    assert cycle_report.text.CAUSES[cause]


def test_the_dossier_carries_the_engine_s_draft_of_the_week_it_prepares():
    start = trajectory.window_start()
    store = trajectory.simulate(through=start).store
    week = iso_week.shift(start, 0)
    lines = weekly_dossier._cycle(store, week, trajectory.review_day(iso_week.shift(week, 1)))
    head = next(line for line in lines if line.startswith("BROUILLON DU MOTEUR"))
    assert iso_week.shift(week, 1) in head
    assert any("[1]" in line for line in lines), "the key session carries its number"
    assert any(" niveau " in line for line in lines), "and its type at its level"


def test_the_review_reads_whether_the_preparation_s_hypotheses_hold():
    start = trajectory.window_start()
    through, day = iso_week.shift(start, 4), trajectory.review_day(iso_week.shift(start, 5))
    held = trajectory.simulate(through=through).store
    assert cycle_review.lines(held, day) == [text.HYPOTHESES_HOLD]
    short = trajectory.simulate(short={2: 0.6, 3: 0.6}, through=through).store
    [line] = cycle_review.lines(short, day)
    assert line.startswith("  Hypothèses tombées (replanification : ")
    assert "volume : depuis le départ actuel, la rampe n'atteint que" in line
    assert cycle_review.lines(_store(_general()), day) == [], "only a preparation is checked"



def test_a_preparation_written_by_an_older_engine_says_what_the_new_one_changes():
    start = trajectory.window_start()
    through, day = iso_week.shift(start, 4), trajectory.review_day(iso_week.shift(start, 5))
    store = trajectory.simulate(through=through).store
    assert store.cycle is not None
    store.cycle = dataclasses.replace(
        store.cycle, trame=dataclasses.replace(store.cycle.trame, generation=0))
    [line] = cycle_review.lines(store, day)
    assert line.startswith("  Hypothèses tombées (replanification : ")
    assert text.FALLEN_TEXT["plan_generation"].format(
        value=generator.PLAN_GENERATION, reference=0,
        changes=text.generation_changes(0, generator.PLAN_GENERATION)) in line

def test_the_projection_replaces_whatever_the_note_holds(tmp_path):
    from redline.model import vault_layout
    from redline.storage import projector

    store = trajectory.simulate(through=trajectory.window_start()).store
    written = tmp_path / vault_layout.CURRENT_PLAN
    written.parent.mkdir(parents=True)
    written.write_text("# Plan écrit à la main\n", encoding="utf-8")
    projector.project_cycle(store, tmp_path)
    assert written.read_text(encoding="utf-8").startswith("# Plan en cours")


def test_a_key_session_served_in_blocks_lists_its_blocks_each_at_its_pace():
    general = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN),
                                generator.Inputs("2030-W10", 38, 14, 50, 10, 10,
                                                 runs_per_week=4), CATALOGUE)
    key = next(key for key in general.keys if key.session_type == "mixed-ladder")
    calibrated = Pacing(References(critical_speed_mps=4.0), TEMPLATES, CATALOGUE)
    line = cycle_report._key(key, general, calibrated)
    assert "8 min à 4:32–4:46/km, récup 2 min trot · 3 × (3 min à 4:18–4:29/km" in line
    assert line.count("/km") == line.count("km à") + line.count("min à"), \
        "each block at its pace, the session's not said again"
    assert not line.endswith(";")
    blind = cycle_report._key(key, general, Pacing(References(), TEMPLATES, CATALOGUE))
    assert "8 min à l'effort de sa durée" in blind, "the effort in words before a calibration"


def test_without_a_goal_time_the_goal_pace_is_the_calibration_s_estimate_over_its_distance():
    from redline.analysis import race_estimate
    from redline.model import race as race_model
    from redline.model.calibration import Calibration
    from redline.model.vocabulary import (
        CalibrationConfidence,
        CalibrationSource,
        Decider,
        RaceTerrain,
    )
    found = Calibration(dt.date(2030, 1, 5), CalibrationConfidence.MEASURED,
                        CalibrationSource.TEST, (), Decider.RULE, vdot=50.0)
    half = race_model.Goal(21.1, RaceTerrain.ROAD)
    assert cycle_report.goal_speed(half, found) == pytest.approx(
        21100 / race_estimate.time_for(50.0, 21.1))
    timed = race_model.Goal(21.1, RaceTerrain.ROAD, goal_time_s=5400)
    assert cycle_report.goal_speed(timed, found) == pytest.approx(21100 / 5400), "a time first"
    assert cycle_report.goal_speed(half, None) is None
    assert cycle_report.goal_speed(None, found) is None


def test_an_effort_band_of_one_value_is_said_once():
    from redline.model.cycle_templates import Range
    from redline.model.intensity import Rendered
    from redline.model.vocabulary import IntensityRef
    assert cycle_report.intensity_words(Rendered(IntensityRef.RPE, rpe=Range(8, 8))) == "RPE 8"
    assert cycle_report.intensity_words(Rendered(IntensityRef.RPE, rpe=Range(7, 8))) == "RPE 7–8"
