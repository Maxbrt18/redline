"""The week the athlete declares: read at the boundary, held from a day on, and what holds
where they declare nothing."""

from __future__ import annotations

import datetime as dt

import pytest

from redline.model import week_settings
from redline.model.schema import SchemaError
from redline.model.week_settings import WeekSettings

DAY = dt.date(2030, 3, 4)


def test_a_declaration_is_read_once_its_weekdays_sorted():
    assert week_settings.parse({"runs_per_week": 5, "long_run_weekdays": [7, 6, 7]}) == \
        WeekSettings(5, (6, 7))
    assert week_settings.parse({}) == WeekSettings()


@pytest.mark.parametrize("payload", [
    {"runs_per_week": 0}, {"runs_per_week": 8}, {"long_run_weekdays": []},
    {"long_run_weekdays": [0]}, {"runs": 4},
])
def test_a_declaration_outside_the_week_is_refused(payload):
    with pytest.raises(SchemaError):
        week_settings.parse(payload)


def test_the_settings_in_force_are_the_latest_change_on_or_before_the_day():
    rows = [{"starts_on": DAY, "runs_per_week": 4, "long_run_weekdays": None},
            {"starts_on": DAY + dt.timedelta(days=10), "runs_per_week": 5,
             "long_run_weekdays": [6]}]
    assert week_settings.in_force(rows, DAY - dt.timedelta(days=1)) == WeekSettings()
    assert week_settings.in_force(rows, DAY + dt.timedelta(days=3)) == WeekSettings(4, ())
    assert week_settings.in_force(rows, DAY + dt.timedelta(days=10)) == WeekSettings(5, (6,))


def test_an_undeclared_value_falls_back_on_the_week_it_already_has():
    assert week_settings.runs(WeekSettings(), 6) == 6
    assert week_settings.runs(WeekSettings(4), 6) == 4
    assert week_settings.long_run_weekdays(WeekSettings(), (6, 7)) == (6, 7)
    assert week_settings.long_run_weekdays(WeekSettings(None, (7,)), (6, 7)) == (7,)
