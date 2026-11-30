"""The week the athlete declares: how many runs a week, and the days the long run goes on.

Both are the athlete's choices, set in the notebook, and held from a day on: the values in
force on a day are those of the latest change made on or before it. An undeclared value
falls back on what the week already gives: the days the habits leave open to a run, the
rulebook's long-run weekdays. The plan never sets them.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from .schema import Schema, field

#: The days of a week.
WEEK_DAYS = 7

SCHEMA = Schema("week settings", [
    field("runs_per_week", int, required=False, minimum=1, maximum=WEEK_DAYS,
          note="the runs a week the athlete holds; null: the days the habits leave open"),
    field("long_run_weekdays", list, required=False, minimum=1, maximum=WEEK_DAYS,
          item=field("weekday", int, minimum=1, maximum=WEEK_DAYS),
          note="ISO weekdays the long run goes on; null: the rulebook's"),
])


@dataclass(frozen=True)
class WeekSettings:
    #: None: not declared.
    runs_per_week: int | None = None
    #: ISO weekdays, rising; empty: not declared.
    long_run_weekdays: tuple[int, ...] = ()


def parse(payload: object) -> WeekSettings:
    """The settings a request declares, read once at the boundary."""
    clean = SCHEMA.validate(payload, "week settings")
    return WeekSettings(clean.get("runs_per_week"),
                        tuple(sorted(set(clean.get("long_run_weekdays") or ()))))


def in_force(rows: Sequence[dict], on: dt.date) -> WeekSettings:
    """The settings of the latest change on or before `on`; none declared before it."""
    held = [row for row in rows if row["starts_on"] <= on]
    if not held:
        return WeekSettings()
    row = max(held, key=lambda item: item["starts_on"])
    return WeekSettings(row.get("runs_per_week"), tuple(row.get("long_run_weekdays") or ()))


def long_run_weekdays(declared: WeekSettings, default: tuple[int, ...]) -> tuple[int, ...]:
    """The weekdays the long run goes on: the declared ones, else `default`."""
    return declared.long_run_weekdays or default


def runs(declared: WeekSettings, days_open: int) -> int:
    """The runs a week the plan is shaped on: the declared ones, else the open days."""
    return declared.runs_per_week if declared.runs_per_week is not None else days_open
