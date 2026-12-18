"""The general preparation's triggered deloads: a few days without quality and a lighter
week, when a signal the engine can establish fires (rule n2).

The general preparation schedules no deload in its trame: its template declares them
triggered (`Deload`), `days` long, cutting `cut_pct` % of the volume those days carry in
the plan, at least `spacing_days` apart. A day triggers one when:
- its check-in completes `low_desire_checkins` check-ins in a row, within
  `signal_window_days`, that all say low desire;
- a session missed that day brings the sessions missed over the `signal_window_days` up to
  it to `missed_sessions_signal`;
- a zone's morning trace that day stands above its base.

A deload starts on a triggering day, `spacing_days` at least after the previous one ended.
It lasts its shortest length, and each day a trigger still holds carries it to the next
day, up to its longest. Persistent pain and poor sleep belong to rules n3 and n4, which
hold quality longer (`redline.analysis.pain_rules`).

`deloads` reads arguments only, so the same facts give the same deloads; `current` reads
them from the store for the general block in force, and `holds` and `ceilings` turn them
into what a revision is held to (`weekly_plan.pain_rule_errors`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from redline.model import iso_week, rulebook, session_kinds
from redline.model.cycle_templates import Deload as DeloadTemplate
from redline.model.cycles import CycleVersion, ends_on
from redline.model.pain_scales import MorningTraceScale
from redline.model.vocabulary import CycleKind, Desire, GeneralLevel, SessionStatus
from redline.model.weekly_plan import QualityHold, VolumeCeiling

from .ledger import Row

RULE = "n2"
WEEK_DAYS = 7


@dataclass(frozen=True)
class Signals:
    """What a day's triggers are read from."""

    #: Each check-in's day and desire, oldest first.
    desires: tuple[tuple[dt.date, str | None], ...]
    #: The day of each session missed.
    missed: tuple[dt.date, ...]
    #: Each zone's morning readings, by day.
    mornings: Mapping[str, Mapping[dt.date, float]]
    trace: MorningTraceScale
    desire_checkins: int
    window_days: int
    missed_signal: int


@dataclass(frozen=True)
class Deload:
    start: dt.date
    end: dt.date
    #: The evidence a revision cites when the deload holds it.
    fact: str


def triggers(day: dt.date, signals: Signals) -> tuple[str, ...]:
    """What triggers a deload on `day`, as evidence entries; empty when nothing does."""
    found = []
    window = day - dt.timedelta(days=signals.window_days - 1)
    latest = [(checked, desire) for checked, desire in signals.desires
              if window <= checked <= day][-signals.desire_checkins:]
    if (len(latest) == signals.desire_checkins and latest[-1][0] == day
            and all(desire == Desire.LOW for _, desire in latest)):
        found.append(f"low desire on the last {signals.desire_checkins} check-ins")
    missed = [missed for missed in signals.missed if window <= missed <= day]
    if day in missed and len(missed) >= signals.missed_signal:
        found.append(f"{len(missed)} sessions missed in {signals.window_days} days")
    found += [f"wake-trace {zone} {readings[day]:g} above its base"
              for zone, readings in sorted(signals.mornings.items())
              if day in readings and signals.trace.above_base(readings[day])]
    return tuple(found)


def deloads(first: dt.date, today: dt.date, template: DeloadTemplate,
            signals: Signals) -> list[Deload]:
    """The deloads from `first` to `today`, the one in progress carried as far as today's
    triggers take it."""
    assert template.days is not None and template.spacing_days is not None
    shortest, longest = int(template.days.low), int(template.days.high)
    found: list[Deload] = []
    day = first
    while day <= today:
        fired = triggers(day, signals)
        spaced = not found or (day - found[-1].end).days >= template.spacing_days
        if not fired or not spaced:
            day += dt.timedelta(days=1)
            continue
        last = day + dt.timedelta(days=longest - 1)
        end = day + dt.timedelta(days=shortest - 1)
        held = day
        while held < min(last, today) and triggers(held + dt.timedelta(days=1), signals):
            held += dt.timedelta(days=1)
        end = min(last, max(end, held + dt.timedelta(days=1)))
        found.append(Deload(day, end, f"observation: {', '.join(fired)} on {day.isoformat()} "
                                      f"(rule {RULE})"))
        day = end + dt.timedelta(days=1)
    return found


def holds(found: Iterable[Deload]) -> list[QualityHold]:
    """The windows in which the deloads remove quality."""
    return [QualityHold(RULE, deload.start, deload.end, deload.fact) for deload in found]


def _km(session: Mapping[str, Any]) -> float:
    return float(session.get("distance_target_km") or session.get("distance_cap_km") or 0)


def ceilings(found: Iterable[Deload], week: str, week_km: float, cut_pct: int,
             planned: Sequence[Mapping[str, Any]] = ()) -> list[VolumeCeiling]:
    """The week's volume, cut by `cut_pct` % of what its deload days carry: the share of
    the week's planned kilometres those days hold (`planned`, the week's live sessions),
    so days the plan already left free cut nothing; a week planned without a run, by its
    share of the days."""
    monday = iso_week.monday(week)
    days = {monday + dt.timedelta(days=offset) for offset in range(WEEK_DAYS)}
    runs = [session for session in planned
            if session.get("status") != SessionStatus.CANCELLED
            and session.get("workout") in session_kinds.RUN
            and session.get("workout") != session_kinds.RACE]
    total = sum(_km(session) for session in runs)
    result = []
    for deload in found:
        covered = {day for day in days if deload.start <= day <= deload.end}
        if not covered:
            continue
        share = (sum(_km(session) for session in runs
                     if dt.date.fromisoformat(session["date"]) in covered) / total
                 if total else len(covered) / WEEK_DAYS)
        if share:
            result.append(VolumeCeiling(RULE, week, round(week_km * (1 - cut_pct / 100 * share),
                                                          1), week_km, deload.fact))
    return result


def signals(rows: Sequence[Row], daily: Sequence[Mapping[str, Any]],
            missed: Sequence[dt.date], zones: Sequence[str]) -> Signals:
    """The signals the triggers read, from the ledger, the check-ins and the sessions
    missed."""
    book = rulebook.current()
    parameters = book.parameters
    mornings = {zone: {row.date: value for row in rows
                       if row.type == session_kinds.WAKE_TRACE
                       and (value := row.pain_at(zone)) is not None} for zone in zones}
    return Signals(tuple((row["checked_on"], row.get("desire")) for row in daily),
                   tuple(missed), mornings, book.scales.morning_trace,
                   parameters.low_desire_checkins, parameters.signal_window_days,
                   parameters.missed_sessions_signal)


def current(store: Any, rows: Sequence[Row], zones: Sequence[str],
            today: dt.date) -> tuple[list[Deload], CycleVersion | None, int]:
    """The deloads of the general block in force, the version, and the cut they make;
    nothing outside a general block."""
    from redline.model import cycle_templates, paths

    version = store.active_cycle()
    if version is None or version.kind != CycleKind.GENERAL:
        return [], None, 0
    level = version.level or cycle_templates.load(paths.vault_root()).default_level
    template = cycle_templates.load(paths.vault_root()).general_at(GeneralLevel(level))
    if template is None or template.deload.days is None or template.deload.cut_pct is None:
        return [], None, 0
    first = iso_week.monday(version.trame.weeks[0].label)
    found = deloads(first, min(today, ends_on(version.trame)), template.deload,
                    signals(rows, store.daily_rows(), store.missed_session_dates(), zones))
    return found, version, template.deload.cut_pct
