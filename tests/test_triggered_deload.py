"""The general block's triggered deloads: a signal the engine can establish starts a few
days without quality and a lighter week (rule n2)."""

from __future__ import annotations

import datetime as dt
import types

from redline.analysis import triggered_deload
from redline.analysis.triggered_deload import Deload, Signals
from redline.model import rulebook, weekly_plan
from redline.model.cycle_templates import Deload as Template
from redline.model.cycle_templates import Range
from redline.model.vocabulary import CycleKind, DeloadMode

#: A Monday.
MONDAY = dt.date(2030, 3, 4)
TEMPLATE = Template(DeloadMode.TRIGGERED, days=Range(2, 4), cut_pct=25, spacing_days=7)


def _day(offset: int) -> dt.date:
    return MONDAY + dt.timedelta(days=offset)


def _signals(*, desires=(), missed=(), above=()) -> Signals:
    trace = rulebook.current().scales.morning_trace
    high = trace.base.value + 1
    return Signals(tuple(desires), tuple(missed),
                   {"knee": {_day(offset): high for offset in above}}, trace, 3, 21, 2)


def _spans(found: list[Deload]) -> list[tuple[int, int]]:
    return [((deload.start - MONDAY).days, (deload.end - MONDAY).days) for deload in found]


def test_a_morning_above_its_base_starts_a_deload_of_two_days():
    [deload] = triggered_deload.deloads(MONDAY, _day(13), TEMPLATE, _signals(above=(2,)))
    assert _spans([deload]) == [(2, 3)]
    assert "wake-trace knee" in deload.fact and "(rule n2)" in deload.fact


def test_each_day_a_trigger_holds_carries_the_deload_up_to_its_longest():
    assert _spans(triggered_deload.deloads(MONDAY, _day(13), TEMPLATE,
                                           _signals(above=(2, 3)))) == [(2, 4)]
    assert _spans(triggered_deload.deloads(MONDAY, _day(13), TEMPLATE,
                                           _signals(above=(2, 3, 4, 5, 6)))) == [(2, 5)], \
        "four days at most"


def test_a_deload_in_progress_is_carried_as_far_as_today_tells():
    assert _spans(triggered_deload.deloads(MONDAY, _day(2), TEMPLATE,
                                           _signals(above=(2, 3, 4)))) == [(2, 3)]


def test_the_check_in_that_completes_a_run_of_low_desire_triggers_one():
    low = [(_day(offset), "low") for offset in (0, 1, 2, 3)]
    assert _spans(triggered_deload.deloads(MONDAY, _day(13), TEMPLATE,
                                           _signals(desires=low))) == [(2, 4)], \
        "the third low check-in starts it, the fourth carries it; no check-in, no new one"
    mixed = [(_day(0), "low"), (_day(1), "normal"), (_day(2), "low")]
    assert triggered_deload.deloads(MONDAY, _day(13), TEMPLATE, _signals(desires=mixed)) == []


def test_the_missed_session_that_reaches_the_signal_triggers_one_on_its_day():
    found = triggered_deload.deloads(MONDAY, _day(20), TEMPLATE,
                                     _signals(missed=(_day(1), _day(9))))
    assert _spans(found) == [(9, 10)], "the second miss, never the days after it"
    assert triggered_deload.deloads(MONDAY, _day(20), TEMPLATE,
                                    _signals(missed=(_day(1),))) == []


def test_a_new_deload_waits_its_spacing_after_the_previous_one():
    found = triggered_deload.deloads(MONDAY, _day(20), TEMPLATE,
                                     _signals(above=(2, 6, 10, 11)))
    assert _spans(found) == [(2, 3), (10, 12)], "6 is too close to 3; 10 is seven days on"


def test_a_deload_removes_quality_and_cuts_a_quarter_of_its_days_from_its_weeks():
    [deload] = triggered_deload.deloads(MONDAY, _day(13), TEMPLATE, _signals(above=(6, 7)))
    [hold] = triggered_deload.holds([deload])
    assert (hold.rule, hold.start, hold.end) == ("n2", _day(6), _day(8))
    [first] = triggered_deload.ceilings([deload], "2030-W10", 40.0, 25)
    [second] = triggered_deload.ceilings([deload], "2030-W11", 42.0, 25)
    assert (first.ceiling_km, second.ceiling_km) == (round(40 * (1 - 0.25 / 7), 1),
                                                     round(42 * (1 - 0.25 * 2 / 7), 1))
    revision = {"computed_at": f"{_day(5).isoformat()}T08:00:00", "volume_target_km": 40.0,
                "sessions": [{"id": "q", "date": _day(7).isoformat(), "workout": "threshold",
                              "status": "planned"}]}
    problems = weekly_plan.pain_rule_errors(revision, [hold], [second])
    assert any("hold of rule n2" in problem for problem in problems)


def test_no_deload_is_triggered_outside_a_general_block():
    store = types.SimpleNamespace(active_cycle=lambda: types.SimpleNamespace(
        kind=CycleKind.PREPARATION))
    assert triggered_deload.current(store, [], ["knee"], MONDAY) == ([], None, 0)


def test_a_deload_cuts_the_share_of_the_week_s_kilometres_its_days_hold():
    [deload] = triggered_deload.deloads(MONDAY, _day(13), TEMPLATE, _signals(above=(5, 6)))
    assert deload.start == _day(5) and deload.end >= _day(6)

    def run(offset, km, workout="easy"):
        return {"id": f"r{offset}", "date": _day(offset).isoformat(), "workout": workout,
                "distance_target_km": km, "status": "planned"}
    week = [run(1, 8), run(3, 10, "threshold"), run(4, 8), run(6, 14, "long")]
    [sunday] = triggered_deload.ceilings([deload], "2030-W10", 40.0, 25, week)
    assert sunday.ceiling_km == round(40 * (1 - 0.25 * 14 / 40), 1), "the long run's share"
    free = [run(1, 8), run(3, 10, "threshold"), run(4, 8), run(0, 14, "long")]
    assert triggered_deload.ceilings([deload], "2030-W10", 40.0, 25, free) == [], \
        "days the plan already leaves free cut nothing"
