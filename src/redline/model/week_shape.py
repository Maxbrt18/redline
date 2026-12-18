"""What a week's live sessions make of it: the days it runs, its quality sessions, the
easy runs that stand on their own, its long run and its training distance.

The draft and the cycle gate count a week the same way, from the sessions of a revision.
A cancelled session counts for nothing. A day counts once, whatever runs it holds: a
double unlocks no second quality. The race is a demanding day, never a day of training:
it unlocks no quality either, and its distance stays out of the week's training
distance.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from . import session_kinds
from .cycle_templates import WeekRule
from .vocabulary import SessionStatus
from .weekly_plan import is_quality


@dataclass(frozen=True)
class Shape:
    """A week as its live sessions shape it."""

    #: The days holding a live run other than the race.
    run_days: int
    qualities: int
    #: The easy runs that are neither the long run nor a quality, a reminder's included.
    easy_runs: int
    long_runs: int
    #: The training distance the runs target, the race aside.
    distance_km: float

    def qualities_allowed(self, rule: WeekRule) -> int:
        """The quality sessions the days it runs leave room for."""
        return rule.qualities(self.run_days)

    def excess(self, rule: WeekRule) -> int:
        """The quality sessions beyond what the days it runs leave room for."""
        return max(0, self.qualities - self.qualities_allowed(rule))


def _distance(session: dict) -> float:
    return float(session.get("distance_target_km") or session.get("distance_cap_km") or 0)


def of(sessions: Iterable[dict]) -> Shape:
    """The shape of a week from its sessions, as a revision writes them."""
    runs = [session for session in sessions
            if session.get("status") != SessionStatus.CANCELLED
            and session.get("workout") in session_kinds.RUN
            and session.get("workout") != session_kinds.RACE]
    quality = [session for session in runs if is_quality(session)]
    longs = [session for session in runs if session.get("workout") == session_kinds.LONG]
    easy = [session for session in runs
            if session.get("workout") in session_kinds.EASY_RUNS | {session_kinds.STRIDES}
            and session.get("workout") != session_kinds.LONG and session not in quality]
    return Shape(
        run_days=len({session.get("date") for session in runs}),
        qualities=len(quality), easy_runs=len(easy), long_runs=len(longs),
        distance_km=round(sum(_distance(session) for session in runs), 1))
