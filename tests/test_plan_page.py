"""A plan page for a runner the instance does not follow: the declaration, the plan, the
page and the command."""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
import subprocess
from pathlib import Path

import pytest
from conftest import ENGINE_ROOT, cli_command

from redline.analysis import runner_plan
from redline.coach.fr import plan_page as text
from redline.model import iso_week, session_kinds
from redline.model.errors import InputError
from redline.model.vocabulary import CycleKind, PlanPhase
from redline.service import plan_page

EXAMPLE = ENGINE_ROOT / "config" / "runner.example.toml"
TODAY = dt.date(2030, 12, 18)
EFFORTS = """
[[efforts]]
date = 2030-12-10
distance_m = 1200
time = "4:36"

[[efforts]]
date = 2030-12-10
distance_m = 3600
time = "15:30"
"""


def _runner(text: str = "", **changes) -> runner_plan.Runner:
    found = runner_plan.parse(EXAMPLE.read_text(encoding="utf-8") + text, EXAMPLE)
    return dataclasses.replace(found, **changes)


def _runs(week: runner_plan.PlanWeek) -> list[dict]:
    return [session for session in week.sessions if session["kind"] == "run"]


def test_the_example_declares_a_runner():
    runner = _runner()
    assert (runner.race_on, runner.distance_km, runner.goal_time_s) == (
        dt.date(2031, 4, 13), 21.1, 6600)
    assert runner.days == (2, 4, 6, 7) and runner.long_run_days == (7,)
    assert runner.easy_pace_s == 370 and runner.efforts == () and runner.link is None


def test_a_declaration_is_refused_with_every_problem_named():
    broken = EXAMPLE.read_text(encoding="utf-8").replace("days = [2, 4, 6, 7]", "days = [8]")
    broken = broken.replace('easy_pace = "6:10"', 'easy_pace = "fast"') + "\nshoes = 2\n"
    with pytest.raises(InputError) as refused:
        runner_plan.parse(broken, EXAMPLE)
    message = str(refused.value)
    assert "shoes" in message and "easy_pace" in message and "day" in message


def test_the_plan_runs_from_next_week_to_the_race_on_its_open_days():
    runner = _runner()
    plan = runner_plan.plan(runner, TODAY)
    labels = [week.week.label for week in plan.weeks]
    assert labels[0] == iso_week.shift(iso_week.of(TODAY), 1)
    assert labels[-1] == iso_week.of(runner.race_on)
    assert labels == [iso_week.shift(labels[0], index) for index in range(len(labels))]
    sessions = [session for week in plan.weeks for session in _runs(week)]
    assert {dt.date.fromisoformat(session["date"]).isoweekday()
            for session in sessions} <= set(runner.days)
    race = [session for session in sessions if session["workout"] == session_kinds.RACE]
    assert [(session["date"], session["title"]) for session in race] == [
        (runner.race_on.isoformat(), runner.race_name)]


def test_general_blocks_come_before_the_preparation_and_none_when_the_race_is_near():
    far = runner_plan.plan(_runner(), TODAY)
    kinds = [week.trame.kind for week in far.weeks]
    assert kinds[0] == CycleKind.GENERAL and kinds[-1] == CycleKind.PREPARATION
    assert kinds == sorted(kinds, key=lambda kind: kind == CycleKind.PREPARATION)
    near = runner_plan.plan(_runner(race_on=TODAY + dt.timedelta(weeks=8)), TODAY)
    assert {week.trame.kind for week in near.weeks} == {CycleKind.PREPARATION}
    assert near.weeks[-1].week.phase == PlanPhase.TAPER


def test_without_efforts_the_preparation_opens_on_the_test_and_the_paces_wait():
    plan = runner_plan.plan(_runner(), TODAY)
    workouts = [session["workout"] for week in plan.weeks for session in _runs(week)]
    assert session_kinds.TEST in workouts and plan.critical_speed_mps is None
    page = plan_page.render(plan)
    assert "Les allures des séances viendront du test" in page
    assert f"<dt>{text.PACE_THRESHOLD}</dt>" not in page


def test_efforts_render_the_paces_and_no_test_opens_the_preparation():
    plan = runner_plan.plan(_runner(EFFORTS), TODAY)
    workouts = [session["workout"] for week in plan.weeks for session in _runs(week)]
    assert session_kinds.TEST not in workouts
    assert plan.critical_speed_mps == pytest.approx(2400 / (930 - 276), rel=1e-6)
    page = plan_page.render(plan)
    assert f"<dt>{text.PACE_THRESHOLD}</dt>" in page and "/km" in page


def test_efforts_that_fit_no_critical_speed_are_refused():
    alone = EFFORTS.split("[[efforts]]")[1]
    with pytest.raises(InputError, match="fit no critical speed"):
        runner_plan.plan(_runner("\n[[efforts]]" + alone), TODAY)


def test_a_race_before_the_plan_s_first_week_is_refused():
    with pytest.raises(InputError, match="before the plan's first week"):
        runner_plan.plan(_runner(race_on=TODAY), TODAY)


def test_the_page_is_whole_escaped_and_kept_out_of_search_engines():
    plan = runner_plan.plan(_runner(name="<Alex>"), TODAY)
    page = plan_page.render(plan)
    assert '<meta name="robots" content="noindex, nofollow">' in page
    assert "&lt;Alex&gt;" in page and "<Alex>" not in page
    assert not re.search(r"""(src|href)=["']?(https?:)?//""", page), "nothing fetched"
    assert page.count('<details class="week"') == len(plan.weeks)
    assert text.REST in page and plan.runner.race_name in page


def test_the_command_writes_the_page_at_its_link_and_prints_a_new_one(tmp_path: Path):
    runner = tmp_path / "alex.toml"
    runner.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    command = [*cli_command("plan-page"), str(runner), "--out", str(tmp_path / "plans"),
               "--today", TODAY.isoformat()]
    first = subprocess.run(command, capture_output=True, text=True, check=True)
    link = re.search(r'link = "([a-z0-9]+)"', first.stdout)
    assert link is not None
    assert (tmp_path / "plans" / link.group(1) / "index.html").is_file()
    runner.write_text(runner.read_text(encoding="utf-8").replace(
        "# link = ", "link = ").replace("0123456789abcdef01234567", link.group(1)),
        encoding="utf-8")
    again = subprocess.run(command, capture_output=True, text=True, check=True)
    assert "new link" not in again.stdout
    assert [path.name for path in (tmp_path / "plans").iterdir()] == [link.group(1)]
