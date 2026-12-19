"""A plan for a runner the instance does not follow: the answers, the plan, the page as
written, the questions and the routes an invitation reaches."""

from __future__ import annotations

import copy
import datetime as dt
import re
from html import escape

import pytest
from flask import Flask

from redline.analysis import runner_plan
from redline.coach.fr import plan_page as text
from redline.model import iso_week, session_kinds
from redline.model.schema import SchemaError
from redline.model.vocabulary import CycleKind, EffortsGap, PlanPhase, PlanRefusal
from redline.service import plan_page, plan_pages, runner_form

TODAY = dt.date(2030, 12, 18)
LINK = "0123456789abcdef01234567"
ANSWERS = {
    "name": "Alex",
    "race": {"date": "2031-04-13", "distance_km": 21.1, "terrain": "road",
             "goal_time": "1:50:00", "name": "Semi de printemps"},
    "running": {"weekly_km": 28.0, "longest_km": 11.0, "held_km": 32.0, "easy_pace": "6:10",
                "runs_per_week": 4, "days": [2, 4, 6, 7], "long_run_days": [7]},
}
EFFORTS = [{"date": "2030-12-10", "distance_m": 1200, "time": "4:36"},
           {"date": "2030-12-10", "distance_m": 3600, "time": "15:30"}]


def _answers(**changes) -> dict:
    found = copy.deepcopy(ANSWERS)
    for key, value in changes.items():
        part, _, name = key.partition("__")
        if name:
            found[part][name] = value
        else:
            found[part] = value
    return found


def _plan(answers: dict | None = None, today: dt.date = TODAY) -> runner_plan.Plan:
    return runner_plan.plan(runner_plan.runner(answers or ANSWERS), today)


def _runs(week: runner_plan.PlanWeek) -> list[dict]:
    return [session for session in week.sessions if session["kind"] == "run"]


# ------------------------------------------------------------------ the answers and the plan


def test_the_answers_declare_a_runner_and_refuse_with_every_problem_named():
    runner = runner_plan.runner(ANSWERS)
    assert (runner.race_on, runner.goal_time_s, runner.easy_pace_s) == (
        dt.date(2031, 4, 13), 6600, 370)
    assert runner.days == (2, 4, 6, 7) and runner.long_run_days == (7,)
    with pytest.raises(SchemaError) as refused:
        runner_plan.runner(_answers(running__days=[8], running__easy_pace="fast", shoes=2))
    assert all(word in str(refused.value) for word in ("shoes", "easy_pace", "day"))


def test_the_plan_runs_from_next_week_to_the_race_on_its_open_days():
    runner = runner_plan.runner(ANSWERS)
    plan = _plan()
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
    kinds = [week.trame.kind for week in _plan().weeks]
    assert kinds[0] == CycleKind.GENERAL and kinds[-1] == CycleKind.PREPARATION
    assert kinds == sorted(kinds, key=lambda kind: kind == CycleKind.PREPARATION)
    near = _plan(_answers(race__date=(TODAY + dt.timedelta(weeks=8)).isoformat()))
    assert {week.trame.kind for week in near.weeks} == {CycleKind.PREPARATION}
    assert near.weeks[-1].week.phase == PlanPhase.TAPER


def test_no_plan_asks_for_a_test_and_the_paces_come_from_the_goal_or_the_efforts():
    without = _plan()
    workouts = [session["workout"] for week in without.weeks for session in _runs(week)]
    assert session_kinds.TEST not in workouts and without.critical_speed_mps is None
    written = plan_page.page(without)
    names = [name for name, _ in written["paces"]]
    assert text.PACE_THRESHOLD not in names and text.PACE_GOAL in names
    assert dict(written["paces"])[text.PACE_GOAL] == text.PACE_ONE.format(pace="5:13")
    assert written["paces_note"] == text.PACES_WORDS
    calibrated = _plan(_answers(efforts=EFFORTS))
    workouts = [session["workout"] for week in calibrated.weeks for session in _runs(week)]
    assert session_kinds.TEST not in workouts
    assert calibrated.critical_speed_mps == pytest.approx(2400 / (930 - 276), rel=1e-6)
    assert text.PACE_THRESHOLD in [name for name, _ in plan_page.page(calibrated)["paces"]]


@pytest.mark.parametrize(("changes", "reason"), [
    ({"efforts": EFFORTS[:1]}, PlanRefusal.EFFORTS_UNFIT),
    ({"race__date": TODAY.isoformat()}, PlanRefusal.RACE_TOO_SOON),
    ({"race__distance_km": 400.0}, PlanRefusal.NO_TEMPLATE),
])
def test_answers_that_give_no_plan_are_refused_with_their_reason(changes, reason):
    with pytest.raises(runner_plan.Refusal) as refused:
        _plan(_answers(**changes))
    assert refused.value.reason == reason
    if reason == PlanRefusal.EFFORTS_UNFIT:
        assert refused.value.gap == EffortsGap.COUNT
        assert runner_form.refused(refused.value) == {"efforts": text.EFFORTS_GAPS["count"]}
    else:
        assert text.REFUSALS[reason] in runner_form.refused(refused.value).values()


def test_efforts_run_all_out_only_in_name_are_refused_with_the_reason(client):
    web, store = client
    form = {**FORM, "effort1_distance_m": ["780"], "effort1_time": ["4:00"],
            "effort1_date": ["2030-12-12"], "effort2_distance_m": ["2000"],
            "effort2_time": ["10:00"], "effort2_date": ["2030-12-12"]}
    response = web.post(f"/plans/{LINK}/answers", data=form)
    assert response.status_code == 400 and store.rows[LINK]["page"] is None
    page = response.get_data(as_text=True)
    assert escape(text.EFFORTS_GAPS["short_not_faster"]) in page


# ------------------------------------------------------------------ the page as written


def test_a_plan_written_again_keeps_the_weeks_gone_as_they_were():
    first = plan_page.page(_plan())
    later = TODAY + dt.timedelta(weeks=3)
    again = plan_page.page(_plan(_answers(running__weekly_km=40.0), later))
    merged = plan_page.merged(first, again)
    labels = [week["label"] for week in merged["weeks"]]
    assert labels == sorted(set(labels)) and labels[0] == first["weeks"][0]["label"]
    gone = [week for week in merged["weeks"] if week["label"] < again["weeks"][0]["label"]]
    assert gone == [week for week in first["weeks"] if week["label"] < again["weeks"][0]["label"]]
    assert len(gone) == 3
    assert merged["weeks"][len(gone):] == again["weeks"]


def test_the_page_is_whole_escaped_and_kept_out_of_search_engines():
    written = plan_page.page(_plan(_answers(name="<Alex>")))
    page = plan_page.render(written, "/plans/x/answers")
    assert '<meta name="robots" content="noindex, nofollow">' in page
    assert "&lt;Alex&gt;" in page and "<Alex>" not in page
    assert not re.search(r"""(src|href)=["']?(https?:)?//""", page), "nothing fetched"
    assert page.count('<details class="week"') == len(written["weeks"])
    assert text.REST in page and ANSWERS["race"]["name"] in page and text.EDIT in page


# ------------------------------------------------------------------ the questions


FORM = {"name": ["Alex"], "race_date": ["2031-04-13"], "distance_km": ["21,1"],
        "terrain": ["road"], "goal_time": ["1:50:00"], "race_name": ["Semi de printemps"],
        "weekly_km": ["28"], "longest_km": ["11"], "held_km": ["32"], "easy_pace": ["6:10"],
        "runs_per_week": ["4"], "days": ["2", "4", "6", "7"], "long_run_days": ["7"]}


def test_the_form_gives_the_answers_and_gives_them_back():
    answers, errors, _ = runner_form.read(FORM)
    assert errors == {} and answers == ANSWERS
    shown = runner_form.values(answers)
    assert runner_form.read({key: value if isinstance(value, list) else [value]
                             for key, value in shown.items()
                             if not isinstance(value, list)}
                            | {"days": [str(day) for day in shown["days"]],
                               "long_run_days": ["7"]})[0] == ANSWERS


def test_the_form_names_each_field_to_fix_in_the_runner_s_words():
    form = {**FORM, "distance_km": ["loin"], "easy_pace": ["6.10"], "days": [],
            "effort1_distance_m": ["1200"], "race_date": [""]}
    answers, errors, values = runner_form.read(form)
    assert answers is None and values["distance_km"] == "loin"
    assert errors == {"distance_km": text.NUMBER.format(low="1", high="400"),
                      "easy_pace": text.CLOCK_FORMAT.format(format="M:SS"),
                      "days": text.DAYS_NEEDED, "efforts": text.EFFORT_PARTIAL,
                      "race_date": text.REQUIRED}
    page = runner_form.render(values, errors, written=False, plan_href="/plans/x/")
    assert text.FORM_ERRORS in page and text.DAYS_NEEDED in page


def test_one_effort_alone_is_refused():
    form = {**FORM, "effort1_distance_m": ["1200"], "effort1_time": ["4:36"],
            "effort1_date": ["2030-12-10"]}
    assert runner_form.read(form)[1] == {"efforts": text.EFFORTS_PAIR}


# ------------------------------------------------------------------ the routes


class _Store:
    def __init__(self):
        self.rows = {LINK: {"answers": None, "page": None, "written_on": None}}

    def runner_plan(self, link):
        return self.rows.get(link)

    def write_runner_plan(self, link, answers, page, written_on):
        self.rows[link] = {"answers": answers, "page": page, "written_on": written_on}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(plan_pages.clock, "today", lambda: TODAY)
    store = _Store()
    app = Flask(__name__)
    plan_pages.register(app, store, "https://coach.example.com")  # type: ignore[arg-type]
    return app.test_client(), store


def test_an_unknown_link_answers_404_and_a_new_one_opens_on_the_questions(client):
    web, _ = client
    assert web.get("/plans/ffffffffffffffffffffffff/").status_code == 404
    assert web.get("/plans/not-a-link/").status_code == 404
    opened = web.get(f"/plans/{LINK}/")
    assert opened.status_code == 303 and opened.location.endswith(f"/plans/{LINK}/answers")
    form = web.get(f"/plans/{LINK}/answers")
    assert form.status_code == 200 and text.SUBMIT in form.get_data(as_text=True)
    assert "script-src 'sha256-" in form.headers["Content-Security-Policy"]
    assert form.headers["X-Robots-Tag"] == "noindex, nofollow"


def test_answers_write_the_plan_and_answers_again_rewrite_it_from_next_week(client, monkeypatch):
    web, store = client
    refused = web.post(f"/plans/{LINK}/answers", data={**FORM, "days": []})
    assert refused.status_code == 400 and text.DAYS_NEEDED in refused.get_data(as_text=True)
    written = web.post(f"/plans/{LINK}/answers", data=FORM)
    assert written.status_code == 303 and store.rows[LINK]["answers"] == ANSWERS
    page = web.get(f"/plans/{LINK}/")
    assert page.status_code == 200 and ANSWERS["race"]["name"] in page.get_data(as_text=True)
    first = store.rows[LINK]["page"]["weeks"]
    monkeypatch.setattr(plan_pages.clock, "today", lambda: TODAY + dt.timedelta(weeks=2))
    web.post(f"/plans/{LINK}/answers", data={**FORM, "weekly_km": ["35"]})
    weeks = store.rows[LINK]["page"]["weeks"]
    assert weeks[:2] == first[:2] and weeks[0]["label"] == first[0]["label"]
    assert store.rows[LINK]["answers"]["running"]["weekly_km"] == 35.0
    again = web.get(f"/plans/{LINK}/answers").get_data(as_text=True)
    assert 'value="35"' in again and text.SUBMIT_AGAIN in again


@pytest.mark.parametrize(("headers", "status"), [
    ({"Origin": "https://coach.example.com"}, 303),
    ({"Origin": "null", "Sec-Fetch-Site": "same-origin"}, 303),
    ({}, 303),
    ({"Origin": "https://elsewhere.example"}, 403),
    ({"Origin": "null", "Sec-Fetch-Site": "cross-site"}, 403),
    ({"Origin": "null"}, 403),
])
def test_a_post_is_taken_from_the_service_s_own_pages_only(client, headers, status):
    web, store = client
    response = web.post(f"/plans/{LINK}/answers", data=FORM, headers=headers)
    assert response.status_code == status
    assert (store.rows[LINK]["page"] is None) == (status == 403)


def test_the_pages_send_their_link_to_no_other_site(client):
    web, _ = client
    response = web.get(f"/plans/{LINK}/answers")
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert '<meta name="referrer" content="same-origin">' in response.get_data(as_text=True)


def test_the_pages_wear_the_app_s_palette_and_figures_and_no_dot_separator():
    page = plan_page.render(plan_page.page(_plan(_answers(efforts=EFFORTS))), "/answers")
    form = runner_form.render(runner_form.values(ANSWERS), {}, written=True, plan_href="/")
    tokens = plan_page.TOKENS.read_text(encoding="utf-8")
    for html in (page, form):
        assert tokens in html and '@font-face { font-family: "Barlow Condensed"' in html
        assert "·" not in html.replace(tokens, "")
    assert "font-src data:" in plan_page.CSP


def test_a_key_session_says_its_warm_up_and_cool_down():
    written = plan_page.page(_plan())
    keys = [session for week in written["weeks"] for day in week["days"]
            for session in day["sessions"] if session["quality"]]
    assert keys
    for session in keys:
        assert session["details"][1] == text.WARM_UP.format(km="2")
        assert session["details"][-1] == text.COOL_DOWN.format(km="2")


def test_strength_comes_from_the_engine_s_generic_program_never_the_instance_s():
    plan = _plan()
    assert plan.program.serve is not None and "runner" in plan.program.sessions
    strength = [(week, session) for week in plan.weeks for session in week.sessions
                if session["kind"] == session_kinds.STRENGTH]
    assert strength
    first = strength[0][1]
    assert first["strength"].get("half_dose") and "pogo-jumps" in first["strength"]["drop"]
    assert all(dt.date.fromisoformat(session["date"]) < plan.runner.race_on
               for _, session in strength)
    days_with_runs = {session["date"] for week in plan.weeks for session in week.sessions
                      if session["kind"] == "run"}
    assert {session["date"] for _, session in strength} <= days_with_runs
    page = plan_page.render(plan_page.page(plan), "/answers")
    assert 'class="title strength"' in page and "Fente bulgare" in page


def test_a_page_written_before_strength_still_reads():
    written = plan_page.page(_plan())
    for week in written["weeks"]:
        for day in week["days"]:
            day["sessions"] = [{key: value for key, value in session.items()
                                if key not in ("strength", "exercises")}
                               for session in day["sessions"]]
    assert "<details" in plan_page.render(written, "/answers")
