"""Fictional athletes the simulator lives: nobody real, every date in 2031.

A profile declares what the athlete brings (history, runs a week, days off, races, the
coach's candidate policy) and how they execute (compliance, missed sessions, illness,
pain, RPE bias). Everything is seeded: the same profile always lives the same year.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import StrEnum

#: Every profile starts on this Monday (2031-W02).
START = dt.date(2031, 1, 6)
#: The weeks a campaign lives.
YEAR_WEEKS = 52


@dataclass(frozen=True)
class Race:
    key: str
    #: Offset in weeks from START; the race is on `weekday` of that week.
    week: int
    distance_km: float
    terrain: str = "road"
    dplus_m: int = 0
    priority: str = "a"
    firsts: tuple[str, ...] = ()
    #: ISO weekday of the race (7 = Sunday).
    weekday: int = 7

    @property
    def on(self) -> dt.date:
        return START + dt.timedelta(weeks=self.week, days=self.weekday - 1)


class EventKind(StrEnum):
    DROP_RACE = "drop_race"
    ADD_RACE = "add_race"
    BREAK = "break"


@dataclass(frozen=True)
class Event:
    """Something that happens on a day: a race cancelled, a race added, a break declared."""

    #: Offset in days from START; negative before it.
    day: int
    kind: EventKind
    race: Race | None = None
    days: int = 0


@dataclass(frozen=True)
class Execution:
    """How the athlete runs what is planned. No performance model: the engine is tested."""

    #: Share of a planned distance actually run, on average.
    compliance: float = 1.0
    #: Spread of that share, uniform on both sides.
    compliance_spread: float = 0.0
    #: Probability that a planned session is skipped.
    miss: float = 0.0
    #: Illness episodes: (first day offset, days); nothing run, nothing declared.
    illness: tuple[tuple[int, int], ...] = ()
    #: Pain episodes: (first day offset, morning traces day after day); a run on a day of
    #: an episode carries the same value as its morning.
    pain: tuple[tuple[int, tuple[float, ...]], ...] = ()
    #: Added to the RPE of every run.
    rpe_bias: float = 0.0


@dataclass(frozen=True)
class Profile:
    slug: str
    seed: int
    runs_per_week: int | None
    #: ISO weekdays the athlete never runs.
    days_off: tuple[int, ...] = ()
    #: Weekly volume of the history before START, and its long run.
    history_km: float = 40.0
    history_long_km: float = 14.0
    history_weeks: int = 26
    #: The last weeks before START without any run.
    history_gap_weeks: int = 0
    races: tuple[Race, ...] = ()
    events: tuple[Event, ...] = ()
    #: The candidate the coach proposes: cautious, balanced or specific.
    policy: str = "balanced"
    execution: Execution = field(default_factory=Execution)
    #: Week offsets whose Sunday review does not run: the planner drafts them on Monday.
    review_missed: tuple[int, ...] = ()
    #: Critical speed (m/s) and D' (m) the test efforts are drawn from.
    cs_mps: float = 3.6
    dprime_m: float = 200.0


PROFILES: tuple[Profile, ...] = (
    Profile("beginner-3", 101, runs_per_week=3, days_off=(1, 3, 5, 6),
            history_km=15, history_long_km=7,
            races=(Race("ten-spring", 20, 10.0),),
            execution=Execution(compliance=0.95, compliance_spread=0.1, miss=0.08),
            cs_mps=3.0),
    Profile("ten-5", 102, runs_per_week=5, days_off=(5,),
            history_km=45, history_long_km=14,
            races=(Race("ten-spring", 16, 10.0),),
            events=(Event(17 * 7, EventKind.ADD_RACE, race=Race("ten-autumn", 42, 10.0)),),
            execution=Execution(compliance=1.0, compliance_spread=0.05, miss=0.03,
                                illness=((200, 5),)),
            cs_mps=4.1),
    Profile("half-4", 103, runs_per_week=4, days_off=(1, 5),
            history_km=38, history_long_km=14,
            races=(Race("half-spring", 18, 21.1),),
            execution=Execution(compliance=1.0, miss=0.05, rpe_bias=1.5,
                                pain=((60, (3, 3, 3, 2, 2, 1)),)),
            cs_mps=3.7),
    Profile("marathon-6", 104, runs_per_week=6, days_off=(1,),
            history_km=70, history_long_km=24,
            races=(Race("marathon-spring", 24, 42.2),),
            policy="cautious",
            execution=Execution(compliance=0.97, compliance_spread=0.05, miss=0.04,
                                illness=((100, 5),)),
            cs_mps=4.2),
    Profile("trail-5", 105, runs_per_week=5, days_off=(5,),
            history_km=50, history_long_km=18,
            races=(Race("trail-summer", 22, 35.0, terrain="trail", dplus_m=1800,
                        firsts=("descent", "terrain")),),
            execution=Execution(compliance=1.0, miss=0.04),
            cs_mps=3.6),
    Profile("ultra-6", 106, runs_per_week=6, days_off=(1,),
            history_km=75, history_long_km=28,
            races=(Race("ultra-summer", 30, 80.0, terrain="trail", dplus_m=3500,
                        firsts=("night", "descent")),),
            execution=Execution(compliance=0.95, compliance_spread=0.08, miss=0.05),
            cs_mps=3.7),
    Profile("injury-return", 107, runs_per_week=4, days_off=(1, 5),
            history_km=50, history_long_km=16,
            races=(Race("half-autumn", 30, 21.1),),
            events=(Event(-42, EventKind.BREAK, days=41),),
            execution=Execution(compliance=0.9, compliance_spread=0.1, miss=0.05),
            cs_mps=3.8),
    Profile("no-recent-data", 108, runs_per_week=4, days_off=(1, 5),
            history_km=35, history_long_km=12, history_gap_weeks=10,
            races=(Race("ten-spring", 20, 10.0),),
            execution=Execution(compliance=1.0, miss=0.05),
            cs_mps=3.6),
    Profile("b-race", 109, runs_per_week=5, days_off=(5,),
            history_km=50, history_long_km=16,
            races=(Race("ten-b", 18, 10.0, priority="b"), Race("half-a", 24, 21.1)),
            execution=Execution(compliance=1.0, miss=0.03),
            review_missed=(10,),
            cs_mps=4.0),
    Profile("goal-change", 110, runs_per_week=5, days_off=(5,),
            history_km=55, history_long_km=18,
            races=(Race("marathon-autumn", 38, 42.2),),
            events=(Event(70, EventKind.DROP_RACE, race=Race("marathon-autumn", 38, 42.2)),
                    Event(70, EventKind.ADD_RACE, race=Race("half-summer", 24, 21.1))),
            execution=Execution(compliance=1.0, miss=0.03),
            cs_mps=4.0),
)


def by_slug(slug: str) -> Profile:
    return next(profile for profile in PROFILES if profile.slug == slug)
