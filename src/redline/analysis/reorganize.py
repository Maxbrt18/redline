"""Reorganising a week: the placements of its remaining sessions that the athlete's days
allow, ranked. The same week and the same days always give the same variants.

Only dates change, and a session may be dropped when the days run short. What a session
contains belongs to the coach: a reorganisation never touches it.

Every placement is enumerated, then filtered, then ranked. A week holds a handful of
sessions, so the search is exhaustive and the best variant is never missed; each one
filtered out is filtered by a rule that can be named.

Filters (a variant breaking one is never shown):
  - the sessions stay in their week, nothing goes before today, what is settled stays;
  - per day, at most `runs_per_day` runs and `sessions_per_day` sessions;
  - the athlete's days: closed, short (minutes), easy only, a group to run with;
  - never two hard days in a row, a demanding other sport included, nor beside the
    demanding sessions of the week before's last day or the week after's first;
  - where the strength program lets a strength session go (`program.Placement`): its
    gaps by kind, never on the eve of a demanding day, only beside the sessions it may
    share a day with;
  - a session held by a dated precondition does not go before its due date, nor out of
    the days it may fall on (`Item.earliest`, `Item.latest`);
  - with a pain signal, a demanding session may move later, never earlier;
  - a key session is never dropped; an easy run goes before a strength session, and the
    week's last strength session before an earlier one. When no placement keeps every
    key session, a lightened search (`lighten`) drops the fewest: the easier threshold
    first, then the long run, then the others; a week with no placement at all says so by
    having no variant, and a variant with no move and no drop changes nothing.
Preferences (bent, the variant stays, ranked after, and says so):
  - an impact strength routine on the eve or the day of a demanding run;
  - a 3-day load above the plan's own peak by more than the rulebook's margin;
  - the long run off its weekdays, unless the athlete pinned it;
  - a group run left without a session, when it was not required;
  - a session on a day the plan kept for rest.
The shape of the week, when its sessions say what they are to it (`Item.role`), ranks
after the long run's days and the group, before the moves, after the method's week:
  - no run on the eve of the long run when the week rests before it
    (`Rules.rest_before_long`), else no quality there;
  - the reminder neither on the eve of the long run nor the day after the hard session;
  - an easy run between the hard session and the easier threshold;
  - the hard session as far before the long run as the days allow, when the week keeps
    them apart (`Rules.hard_before_long`), the easier threshold as far from the hard one,
    the reminder as far from the long run;
  - the runs spread over the week: the longest gap between two running days, the next
    week's first included, as short as the days allow.
"""

from __future__ import annotations

import datetime as dt
import itertools
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum

from redline.model import iso_week, session_kinds
from redline.model.program import FREE, Placed, Placement, Program
from redline.model.vocabulary import DayKind, GroupPace, SessionPriority, SessionStatus, SlotRole
from redline.model.week_days import Request

#: A session fits a group when it runs this close to the group's duration.
GROUP_FIT = 0.2
#: The load window a reorganisation compares with the plan's.
LOAD_WINDOW_DAYS = 3
SHOWN = 3
_WEIGHT = {SessionPriority.OPTIONAL: 0, SessionPriority.SUPPORT: 1, SessionPriority.KEY: 2}


def _key_cost(item: Item) -> int:
    """What dropping a key session costs a lightened week: the easier threshold least,
    the long run next, the others most."""
    if item.priority is not SessionPriority.KEY:
        return 0
    if item.role is SlotRole.MODERATE:
        return 1
    return 2 if item.long else 3


class Remark(StrEnum):
    """A preference a variant bends, said in one line next to it."""

    IMPACT_NEAR_HARD = "impact_near_hard"
    LOAD_ABOVE_PLAN = "load_above_plan"
    LONG_OFF_DAYS = "long_off_days"
    GROUP_UNCARRIED = "group_uncarried"
    REST_DAY_USED = "rest_day_used"


@dataclass(frozen=True)
class Item:
    """A session of the plan as the search sees it."""

    id: str
    title: str
    workout: str
    home: dt.date
    demanding: bool
    priority: SessionPriority
    minutes: int | None
    load: float
    strength: bool
    impact: bool
    held_until: dt.date | None
    #: What the session is to its week's shape; None: the shape does not read it.
    role: SlotRole | None = None
    #: The last day the session may go; None: any day of the week.
    latest: dt.date | None = None
    #: The first day the session may go; None: any day of the week.
    earliest: dt.date | None = None

    @property
    def long(self) -> bool:
        return self.workout == session_kinds.LONG

    @property
    def easy(self) -> bool:
        kind = session_kinds.BY_SLUG.get(self.workout)
        return bool(kind and kind.easy)


@dataclass(frozen=True)
class Rules:
    runs_per_day: int = 1
    sessions_per_day: int = 2
    load_margin_pct: int | None = None
    long_run_weekdays: tuple[int, ...] = ()
    pain_signal: bool = False
    #: The week rests the day before its long run; else only no quality goes there.
    rest_before_long: bool = False
    #: The hard session goes as far before the long run as the days allow.
    hard_before_long: bool = False
    #: Where a strength session may go, as the strength program declares it.
    placement: Placement = FREE


@dataclass(frozen=True)
class Note:
    remark: Remark
    session: str | None = None
    date: dt.date | None = None
    value: int | None = None


@dataclass(frozen=True)
class Move:
    session: str
    before: dt.date
    after: dt.date


@dataclass(frozen=True)
class Variant:
    moves: tuple[Move, ...]
    dropped: tuple[str, ...]
    notes: tuple[Note, ...]
    #: The session the group carries, and how long the athlete runs around it.
    carried: str | None
    around_min: int | None
    placement: tuple[tuple[str, dt.date], ...]


@dataclass(frozen=True)
class Outcome:
    variants: tuple[Variant, ...]
    #: Valid variants not shown: they change more, or bend more.
    others: int
    #: Demanding sessions a variant would move earlier, refused because of a pain signal.
    held_back: tuple[str, ...]
    #: No variant keeps every key session: each drops the fewest it can.
    lightened: bool = False


def _minutes(session: dict, program: Program | None, pace_s: float | None) -> int | None:
    """How long a session lasts: its cap, its routine's duration, else its distance at
    `pace_s`, an estimate the search places by, never a prescription; None without one."""
    if session.get("duration_cap_min"):
        return int(session["duration_cap_min"])
    spec = session.get("strength") or {}
    if spec.get("duration_min"):
        return int(spec["duration_min"])
    if program and session.get("routine") in program.sessions:
        return program.sessions[session["routine"]].get("duration_min")
    km = session.get("distance_target_km") or session.get("distance_cap_km")
    if pace_s is not None and km and session.get("kind") == "run":
        return round(float(km) * pace_s / 60)
    return None


#: The RPE a planned session is expected to cost, from the athlete's history
#: (`redline.analysis.expected_rpe`), or None without a reference.
Effort = Callable[[dict], float | None]


def items(sessions: list[dict], gates: list[dict], program: Program | None,
          effort: Effort | None = None,
          roles: dict[str, SlotRole] | None = None,
          pace_s: float | None = None) -> list[Item]:
    """The sessions a search works with; a rest day is a day, not a session.

    A run given by its distance alone lasts its distance at `pace_s`, the easy pace. A
    session's load is its minutes times its expected RPE (`effort`); a session without
    one weighs nothing in the comparison of loads rather than an invented figure.
    """
    held: dict[str, dt.date] = {}
    for gate in gates:
        if gate.get("when") == "before":
            for session_id in gate.get("holds") or ():
                due = dt.date.fromisoformat(gate["due"])
                held[session_id] = max(due, held.get(session_id, due))
    out = []
    for session in sessions:
        if session["workout"] == "rest":
            continue
        minutes = _minutes(session, program, pace_s)
        drop = tuple((session.get("strength") or {}).get("drop") or ())
        routine = session.get("routine") if program is not None else None
        note = program.sessions.get(routine) if program is not None and routine else None
        priority = session.get("priority") or (
            SessionPriority.KEY if session["demanding"] else SessionPriority.SUPPORT)
        out.append(Item(
            id=session["id"], title=session["title"], workout=session["workout"],
            home=dt.date.fromisoformat(session["date"]), demanding=session["demanding"],
            priority=SessionPriority(priority), minutes=minutes,
            load=(minutes or 0) * ((effort(session) if effort else None) or 0.0),
            strength=session["kind"] == session_kinds.STRENGTH,
            impact=bool(note and program and routine and program.impact(routine, drop)),
            held_until=held.get(session["id"]), role=(roles or {}).get(session["id"])))
    return out


@dataclass
class _Week:
    dates: tuple[dt.date, ...]
    today: dt.date
    request: Request
    rules: Rules
    fixed: list[Item]
    rest_days: frozenset[dt.date]
    no_earlier: bool
    #: The days just outside the week that hold a demanding session.
    neighbours: frozenset[dt.date] = frozenset()

    def open_days(self) -> list[dt.date]:
        return [date for date in self.dates if date >= self.today]


def _fits_day(item: Item, date: dt.date, week: _Week, pinned: dt.date | None) -> bool:
    if pinned is not None and date != pinned:
        return False
    day = week.request.day(date)
    if day.closed:
        return False
    if item.held_until and date < item.held_until:
        return False
    if item.latest and date > item.latest:
        return False
    if item.earliest and date < item.earliest:
        return False
    if week.no_earlier and item.demanding and date < item.home:
        return False
    if day.kind is DayKind.EASY and item.demanding:
        return False
    return not (day.kind is DayKind.SHORT
                and (item.minutes is None or item.minutes > (day.minutes or 0)))


def _hard_days(placed: dict[str, dt.date], by_id: dict[str, Item], week: _Week) -> list[dt.date]:
    days = {date for item_id, date in placed.items() if by_id[item_id].demanding}
    days |= {item.home for item in week.fixed if item.demanding}
    days |= {date for date, day in week.request.days.items() if day.hard}
    days |= week.neighbours
    return sorted(days)


def neighbours(week: str, before: list[dict], after: list[dict]) -> frozenset[dt.date]:
    """The days next to `week` that hold a demanding session: the last day of the week
    before, from its live sessions `before`, and the first day of the week after, from
    `after`. A long run on Sunday makes Monday the day after a hard day."""
    dates = iso_week.dates(week)
    edges = {(dates[0] - dt.timedelta(days=1)).isoformat(),
             (dates[-1] + dt.timedelta(days=1)).isoformat()}
    return frozenset(dt.date.fromisoformat(session["date"]) for session in [*before, *after]
                     if session.get("demanding") and session.get("date") in edges
                     and session.get("status") != SessionStatus.CANCELLED)


def _consecutive(days: list[dt.date]) -> bool:
    return any((b - a).days == 1 for a, b in itertools.pairwise(days))


def _placement_ok(placed: dict[str, dt.date], by_id: dict[str, Item], week: _Week) -> bool:
    """The strength program's placement, read the way the plan's own check reads it."""
    sessions = [Placed(item_id, date, by_id[item_id].workout, by_id[item_id].demanding)
                for item_id, date in placed.items()]
    sessions += [Placed(item.id, item.home, item.workout, item.demanding) for item in week.fixed]
    hard = [date for date, day in week.request.days.items() if day.hard]
    return not week.rules.placement.breaches(sessions, hard, judged=frozenset(placed))


def _runs(items_: list[Item], week: _Week, pins: dict[str, dt.date]) -> Iterator[dict[str, dt.date]]:
    """Every placement of the runs on the open days, filters applied as it goes."""
    by_id = {item.id: item for item in items_}
    fixed_runs: dict[dt.date, int] = {}
    for item in week.fixed:
        if not item.strength:
            fixed_runs[item.home] = fixed_runs.get(item.home, 0) + 1
    choices = [[date for date in week.open_days() if _fits_day(item, date, week, pins.get(item.id))]
               for item in items_]

    def place(index: int, placed: dict[str, dt.date], count: dict[dt.date, int]):
        if index == len(items_):
            yield dict(placed)
            return
        item = items_[index]
        for date in choices[index]:
            if count.get(date, 0) + fixed_runs.get(date, 0) >= week.rules.runs_per_day:
                continue
            placed[item.id] = date
            if item.demanding and _consecutive(_hard_days(placed, by_id, week)):
                del placed[item.id]
                continue
            count[date] = count.get(date, 0) + 1
            yield from place(index + 1, placed, count)
            count[date] -= 1
            del placed[item.id]

    yield from place(0, {}, {})


def _strength(items_: list[Item], runs: dict[str, dt.date], all_items: dict[str, Item],
              week: _Week, pins: dict[str, dt.date]) -> dict[str, dt.date] | None:
    """The best placement of the strength sessions around these runs, or None."""
    if not items_:
        return {}
    counts: dict[dt.date, int] = {}
    for date in runs.values():
        counts[date] = counts.get(date, 0) + 1
    for item in week.fixed:
        counts[item.home] = counts.get(item.home, 0) + 1
    hard = set(_hard_days(runs, all_items, week))
    choices = [[date for date in week.open_days() if _fits_day(item, date, week, pins.get(item.id))]
               for item in items_]
    best: tuple[tuple, dict[str, dt.date]] | None = None
    for dates in itertools.product(*choices):
        per_day = dict(counts)
        ok = True
        for date in dates:
            per_day[date] = per_day.get(date, 0) + 1
            if per_day[date] > week.rules.sessions_per_day:
                ok = False
        if not ok:
            continue
        placed = {**runs, **{item.id: date for item, date in zip(items_, dates, strict=True)}}
        if not _placement_ok(placed, all_items, week):
            continue
        if not _short_days_ok(placed, all_items, week):
            continue
        near_hard = sum(1 for item, date in zip(items_, dates, strict=True)
                        if item.impact and (date in hard or date + dt.timedelta(days=1) in hard))
        moved = sum(date != item.home for item, date in zip(items_, dates, strict=True))
        alone = sum(date not in runs.values() for date in dates)
        cost = (near_hard, moved, alone, tuple(dates))
        if best is None or cost < best[0]:
            best = (cost, {item.id: date for item, date in zip(items_, dates, strict=True)})
    return best[1] if best else None


def _short_days_ok(placed: dict[str, dt.date], by_id: dict[str, Item], week: _Week) -> bool:
    for date, day in week.request.days.items():
        if day.kind is DayKind.SHORT:
            total = sum(by_id[item_id].minutes or 0 for item_id, at in placed.items() if at == date)
            if total > (day.minutes or 0):
                return False
    return True


def _carries(item: Item, pace: GroupPace | None, group_min: int) -> int | None:
    """How long the athlete runs around the group when `item` goes with it, or None when
    it does not fit: an easy pace carries easy runs, a workout carries any run; the
    session runs as long as the group, or a long run wraps around it."""
    if pace is not GroupPace.WORKOUT and not item.easy:
        return None
    if item.minutes is None:
        return None
    if abs(item.minutes - group_min) <= GROUP_FIT * group_min:
        return 0
    if item.long and item.minutes > group_min:
        return item.minutes - group_min
    return None


def _load_peak(placed: dict[str, dt.date], by_id: dict[str, Item], week: _Week) -> float:
    daily = dict.fromkeys(week.dates, 0.0)
    for item_id, date in placed.items():
        daily[date] += by_id[item_id].load
    for item in week.fixed:
        daily[item.home] = daily.get(item.home, 0.0) + item.load
    loads = [daily[date] for date in week.dates]
    return max(sum(loads[start:start + LOAD_WINDOW_DAYS])
               for start in range(len(loads) - LOAD_WINDOW_DAYS + 1))


def _days(later: dt.date, earlier: dt.date) -> int:
    """The days from `earlier` to the next `later` of its weekday, within a week."""
    return (later - earlier).days % 7 or 7


def _shape(placed: dict[str, dt.date], by_id: dict[str, Item], week: _Week) -> tuple:
    """How far the placement stands from the method's week, a rank: the rules it bends,
    then the distances it shortens; nothing when no session says its role."""
    roles = {by_id[item_id].role: date for item_id, date in placed.items()
             if by_id[item_id].role is not None}
    if not roles:
        return ()
    runs = {item_id: date for item_id, date in placed.items() if not by_id[item_id].strength}
    long_day = next((date for item_id, date in runs.items() if by_id[item_id].long), None)
    hard, moderate = roles.get(SlotRole.HARD), roles.get(SlotRole.MODERATE)
    reminder = roles.get(SlotRole.REMINDER)
    bent = 0
    if long_day is not None:
        eve = long_day - dt.timedelta(days=1)
        on_eve = [item_id for item_id, date in runs.items() if date == eve]
        bent += any(week.rules.rest_before_long or by_id[item_id].role
                    in (SlotRole.HARD, SlotRole.MODERATE) for item_id in on_eve)
        bent += reminder == eve
    if hard is not None:
        bent += reminder == hard + dt.timedelta(days=1)
    if hard is not None and moderate is not None:
        between = sorted((hard, moderate))
        bent += not any(between[0] < date < between[1] and not by_id[item_id].demanding
                        for item_id, date in runs.items())
    far = (-_days(long_day, hard) if long_day and hard and week.rules.hard_before_long else 0,
           -abs((moderate - hard).days) if hard and moderate else 0,
           -_days(long_day, reminder) if long_day and reminder else 0)
    days = sorted(set(runs.values()))
    gap = max(((b - a).days for a, b in itertools.pairwise([*days, days[0] + dt.timedelta(7)])),
              default=0) if days else 0
    return (bent, *far, gap)


def _assess(placed: dict[str, dt.date], dropped: tuple[Item, ...], by_id: dict[str, Item],
            week: _Week, pins: dict[str, dt.date], plan_peak: float) -> tuple[tuple, Variant] | None:
    notes: list[Note] = []
    carried, around = None, None
    for date, day in sorted(week.request.days.items()):
        if day.kind is not DayKind.WITH_OTHERS:
            continue
        options = sorted(((fit, item_id) for item_id, at in placed.items() if at == date
                          for fit in [_carries(by_id[item_id], day.pace, day.minutes or 0)]
                          if fit is not None and not by_id[item_id].strength))
        if options:
            around, carried = options[0][0] or None, options[0][1]
        elif day.required:
            return None
        else:
            notes.append(Note(Remark.GROUP_UNCARRIED, date=date))
    hard = set(_hard_days(placed, by_id, week))
    for item_id, date in placed.items():
        item = by_id[item_id]
        if item.impact and (date in hard or date + dt.timedelta(days=1) in hard):
            notes.append(Note(Remark.IMPACT_NEAR_HARD, session=item_id, date=date))
        if (item.long and week.rules.long_run_weekdays and item_id not in pins
                and date.isoweekday() not in week.rules.long_run_weekdays):
            notes.append(Note(Remark.LONG_OFF_DAYS, session=item_id, date=date))
        if date in week.rest_days and date != item.home:
            notes.append(Note(Remark.REST_DAY_USED, session=item_id, date=date))
    if week.rules.load_margin_pct is not None and plan_peak > 0:
        peak = _load_peak(placed, by_id, week)
        excess = round(100 * (peak / plan_peak - 1))
        if excess > week.rules.load_margin_pct:
            notes.append(Note(Remark.LOAD_ABOVE_PLAN, value=excess))
    long_off = sum(note.remark is Remark.LONG_OFF_DAYS for note in notes)
    uncarried = sum(note.remark is Remark.GROUP_UNCARRIED for note in notes)
    bent = len(notes) - long_off - uncarried
    key_moved = sum(date != by_id[i].home for i, date in placed.items()
                    if by_id[i].priority is SessionPriority.KEY)
    key_on_more = sum(week.request.day(date).kind is DayKind.MORE for i, date in placed.items()
                      if by_id[i].priority is SessionPriority.KEY)
    moves = tuple(Move(i, by_id[i].home, date) for i, date in sorted(placed.items(), key=lambda p: (p[1], p[0]))
                  if date != by_id[i].home)
    # An easy run goes before a strength session, and the week's last strength session
    # before an earlier one.
    rank = (len(dropped), sum(item.strength for item in dropped),
            tuple(sorted(-item.home.toordinal() for item in dropped if item.strength)),
            tuple(sorted((_WEIGHT[item.priority] for item in dropped), reverse=True)),
            tuple(sorted((_key_cost(item) for item in dropped), reverse=True)),
            sum(item.load for item in dropped), long_off, uncarried,
            _shape(placed, by_id, week), key_moved, bent, -key_on_more, len(moves),
            tuple(sorted((date, i) for i, date in placed.items())))
    return rank, Variant(moves=moves, dropped=tuple(item.id for item in dropped),
                         notes=tuple(notes), carried=carried, around_min=around,
                         placement=tuple(sorted(placed.items())))


def _signature(variant: Variant, by_id: dict[str, Item]) -> tuple:
    """Two variants that put the same kinds of session on the same days are one."""
    return tuple(sorted((date, by_id[i].workout, by_id[i].title) for i, date in variant.placement))


def _search(items_: list[Item], week: _Week, pins: dict[str, dt.date],
            keys: bool = False) -> list[tuple[tuple, Variant]]:
    """The valid variants that drop the fewest sessions; `keys`: a key session may go."""
    by_id = {item.id: item for item in items_}
    plan_peak = _load_peak({item.id: item.home for item in items_}, by_id, week)
    runs = [item for item in items_ if not item.strength]
    strength = [item for item in items_ if item.strength]
    droppable = sorted((item for item in items_
                        if (keys or item.priority is not SessionPriority.KEY)
                        and item.id not in pins),
                       key=lambda item: (_key_cost(item), item.strength,
                                         _WEIGHT[item.priority], item.load, item.id))
    for count in range(len(droppable) + 1):
        found: list[tuple[tuple, Variant]] = []
        for dropped in itertools.combinations(droppable, count):
            kept = [item for item in runs if item not in dropped]
            for placed_runs in _runs(kept, week, pins):
                placed_strength = _strength([item for item in strength if item not in dropped],
                                            placed_runs, by_id, week, pins)
                if placed_strength is None:
                    continue
                assessed = _assess({**placed_runs, **placed_strength}, dropped, by_id,
                                   week, pins, plan_peak)
                if assessed:
                    found.append(assessed)
        if found:
            return found
    return []


def reorganise(sessions: list[Item], dates: tuple[dt.date, ...], today: dt.date,
               request: Request, rules: Rules, rest_days: frozenset[dt.date] = frozenset(),
               settled: frozenset[str] = frozenset(),
               beside: frozenset[dt.date] = frozenset(), lighten: bool = False) -> Outcome:
    """The variants of the week, best first. `settled` names the sessions that happened
    or were cancelled: they keep their day and count as such; `beside`, the hard days
    just outside the week (`neighbours`); `lighten`: when no variant keeps every key
    session, the variants that drop the fewest (`Outcome.lightened`)."""
    fixed = [item for item in sessions if item.id in settled or item.home < today]
    movable = [item for item in sessions if item not in fixed]
    week = _Week(dates, today, request, rules, fixed, rest_days, rules.pain_signal, beside)
    by_id = {item.id: item for item in sessions}
    found = _search(movable, week, request.pins)
    lightened = lighten and not found
    if lightened:
        found = _search(movable, week, request.pins, keys=True)
    held_back: tuple[str, ...] = ()
    if rules.pain_signal:
        free = _search(movable, _Week(dates, today, request, rules, fixed, rest_days, False,
                                      beside), request.pins)
        if free:
            best = min(free, key=lambda pair: pair[0])[1]
            held_back = tuple(move.session for move in best.moves
                              if by_id[move.session].demanding and move.after < move.before)
    found.sort(key=lambda pair: pair[0])
    shown: list[Variant] = []
    seen: set[tuple] = set()
    distinct = 0
    for _, variant in found:
        signature = _signature(variant, by_id)
        if signature in seen:
            continue
        seen.add(signature)
        distinct += 1
        if len(shown) < SHOWN:
            shown.append(variant)
    return Outcome(variants=tuple(shown), others=distinct - len(shown), held_back=held_back,
                   lightened=lightened and bool(shown))


def as_dict(outcome: Outcome) -> dict:
    """The outcome as the notebook and the service read it."""
    return {
        "variants": [{
            "moves": [{"session": move.session, "from": move.before.isoformat(),
                       "to": move.after.isoformat()} for move in variant.moves],
            "dropped": list(variant.dropped),
            "notes": [{"remark": note.remark.value, "session": note.session,
                       "date": note.date.isoformat() if note.date else None,
                       "value": note.value} for note in variant.notes],
            "carried": variant.carried, "around_min": variant.around_min,
        } for variant in outcome.variants],
        "others": outcome.others,
        "held_back": list(outcome.held_back),
        "lightened": outcome.lightened,
    }
