"""A week as its live sessions shape it (`redline.model.week_shape`), and the quality
sessions the days it runs leave room for (`cycle_gate.frequency_errors`)."""

from __future__ import annotations

from redline.model import cycle_gate, week_shape
from redline.model.cycle_templates import WeekRule

RULE = WeekRule()


def _run(id_, workout, date, km=8.0, **fields):
    return {"id": id_, "kind": "run", "workout": workout, "status": "planned",
            "date": date, "distance_target_km": km, **fields}


def _week(*sessions):
    return {"revision": 2, "sessions": list(sessions)}


#: Two quality sessions on five days of running: what five runs leave room for.
FIVE = (_run("q-1", "mixed", "2030-12-03"), _run("e-1", "easy", "2030-12-04"),
        _run("q-2", "threshold", "2030-12-05"), _run("e-2", "strides", "2030-12-06"),
        _run("long", "long", "2030-12-08", 16.0, portion_km=3.0))


def test_a_day_counts_once_and_the_race_and_a_cancelled_run_count_for_nothing():
    shape = week_shape.of([
        *FIVE, _run("double", "easy", "2030-12-04", 4.0),
        _run("race", "race", "2030-12-07", 10.0),
        {**_run("gone", "easy", "2030-12-02"), "status": "cancelled"},
        {"id": "s", "kind": "strength", "workout": "strength", "status": "planned",
         "date": "2030-12-02"}])
    assert (shape.run_days, shape.qualities, shape.easy_runs) == (5, 2, 3)
    assert (shape.long_runs, shape.distance_km) == (1, 52.0)
    assert shape.excess(RULE) == 0


def test_a_week_writing_two_qualities_on_four_days_is_refused():
    four = _week(*(session for session in FIVE if session["id"] != "e-1"))
    [problem] = cycle_gate.frequency_errors(RULE, four, None, "W49 revision 1")
    assert "2 quality sessions on 4 days of running, which leave room for 1" in problem


def test_a_cancellation_that_leaves_the_week_above_is_written_an_added_quality_is_not():
    previous = _week(*FIVE)
    cancelled = _week(*({**session, "status": "cancelled"} if session["id"] == "e-1"
                        else session for session in FIVE))
    assert week_shape.of(cancelled["sessions"]).excess(RULE) == 1
    assert cycle_gate.frequency_errors(RULE, cancelled, previous, "W49") == [], \
        "a cancellation adds nothing; the session done or cancelled is never held hostage"
    turned = _week(*({**session, "workout": "threshold"} if session["id"] == "e-2"
                     else session for session in cancelled["sessions"]))
    assert cycle_gate.frequency_errors(RULE, turned, cancelled, "W49"), \
        "an easy run turned quality adds one"
