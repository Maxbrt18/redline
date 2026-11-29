"""The engine's session types hold together in load: at each level, the WER load of a
type (`redline.analysis.rep_dose`) stays near the median of its intent's types, for a
reference athlete, so that one level means one cost from one type to the next.

The reference athlete is a VDOT, without a critical speed: every limit time comes from
Daniels' curve. Its efforts are Daniels' race speeds; the first threshold is marathon
effort slowed by 15 s/km and steady 75 % of the speed at VO2max, conventions of the
catalogue's method; a by_duration segment takes the effort of the method's anchors, 10 min
marathon, 3 min half, 1 min 5 km, shorter 3 km, as steps.

Two kinds of type are outside what the WER reads, and the check leaves them out by
name:
- a segment below Daniels' floor (80 % of the VDOT: first threshold, steady) adds no
  load, so a first-threshold type would be judged on its density alone;
- a float recovery reads as a recovery on the laps, so an alternation run without
  stopping would weigh its fast half only.
A speed contact costs the nervous system, not the limit time, and is left out too, as are
hills, whose cost is the grade's. A goal pace is the race speed of the reference distance
the type serves: 10 km, the half or the marathon.

Below the critical speed, a repetition more adds a recovery too, and the logarithm that
reads the density outweighs the share of limit time it adds: the WER of a threshold type
barely moves with its size, and may fall. So the check bears on the spread of an intent
at each level; a type's progression is `size_at`'s, which never falls.
"""

from __future__ import annotations

import statistics
from dataclasses import replace

import pytest

from redline.analysis import race_estimate, rep_dose
from redline.model import session_types
from redline.model.session_types import SessionType
from redline.model.vocabulary import PaceDomain, RecoveryKind, SessionIntent

VDOT = 50.0
WEEKLY_KM = 60.0
#: The farthest a type's load may sit from its intent's median, as a factor either way.
SPREAD = 2.0
TEN_KM, HALF_KM, MARATHON_KM = 10.0, 21.0975, 42.195
CATALOGUE = session_types.parse(session_types.DEFAULT.read_text(encoding="utf-8"),
                                session_types.DEFAULT)


def race_speed(km):
    return km * 1000 / race_estimate.time_for(VDOT, km)


def vo2max_speed():
    low, high = 2.0, 10.0
    while high - low > 1e-6:
        middle = (low + high) / 2
        low, high = (middle, high) if race_estimate.oxygen_cost(middle * 60) < VDOT \
            else (low, middle)
    return low


SPEEDS = {
    PaceDomain.EFFORT_3K: race_speed(3),
    PaceDomain.EFFORT_5K: race_speed(5),
    PaceDomain.EFFORT_10K: race_speed(10),
    PaceDomain.EFFORT_HALF: race_speed(HALF_KM),
    PaceDomain.EFFORT_MARATHON: race_speed(MARATHON_KM),
    PaceDomain.FIRST_THRESHOLD: 1000 / (1000 / race_speed(MARATHON_KM) + 15),
    PaceDomain.STEADY: 0.75 * vo2max_speed(),
}
#: A recovery jogged over a distance: 65 % of the speed at VO2max, the easy long runs'.
JOG = 0.65 * vo2max_speed()
#: The method's anchors, longest first: from this many seconds on, this effort.
BY_DURATION = ((600, PaceDomain.EFFORT_MARATHON), (180, PaceDomain.EFFORT_HALF),
               (60, PaceDomain.EFFORT_5K), (0, PaceDomain.EFFORT_3K))


def speed(kind: SessionType, domain, seconds):
    if domain == PaceDomain.GOAL_PACE:
        return race_speed(next(km for km in (TEN_KM, HALF_KM, MARATHON_KM)
                               if kind.race_km.low <= km <= kind.race_km.high))
    if domain == PaceDomain.BY_DURATION:
        domain = next(effort for start, effort in BY_DURATION if seconds >= start)
    return SPEEDS[domain]


def reps(kind: SessionType, level):
    """The repetitions of the type at a level as the laps would read them, the last
    recovery being the cool-down's start."""
    size = session_types.size_at(kind, level, CATALOGUE.levels, WEEKLY_KM)
    found = []
    for block in session_types.expand(kind, size):
        for _ in range(block.repeat):
            for segment in block.segments:
                metres_per_s = speed(kind, segment.domain, segment.seconds)
                seconds = segment.seconds or segment.metres / metres_per_s
                rep = {"dist_m": seconds * metres_per_s, "time_s": seconds}
                recovery = segment.recovery
                if recovery is not None:
                    rep["recovery"] = {"time_s": recovery.seconds or recovery.metres / JOG,
                                       "dist_m": 0.0}
                found.append(rep)
    found[-1].pop("recovery", None)
    return found


def load(kind: SessionType, level):
    found = reps(kind, level)
    km = sum(rep["dist_m"] for rep in found) / 1000
    seconds = sum(rep["time_s"] + rep.get("recovery", {}).get("time_s", 0) for rep in found)
    return rep_dose.wer(found, km, seconds, VDOT)


def measurable(kind: SessionType):
    segments = [segment for block in kind.blocks for segment in block.segments]
    return kind.intent not in (SessionIntent.SPEED, SessionIntent.HILLS) and all(
        segment.domain in (PaceDomain.GOAL_PACE, PaceDomain.BY_DURATION)
        or rep_dose.limit_s(SPEEDS[segment.domain], VDOT) is not None
        for segment in segments) and not any(
        segment.recovery is not None and segment.recovery.kind == RecoveryKind.FLOAT
        for segment in segments)


def served(kind: SessionType, level):
    return kind.entry_level is None or level >= kind.entry_level


MEASURED = [kind for kind in CATALOGUE.types if measurable(kind)]


def test_the_types_the_wer_cannot_read_are_named():
    assert sorted(kind.slug for kind in CATALOGUE.types if not measurable(kind)) == sorted([
        "s1-repetitions", "s1-blocks-9-5", "s1-progressive-1000s", "progressive-3000s",
        "descending-30-20-10", "steady-10k-blocks", "multi-pace", "alternation-1k",
        "fartlek-1-1", "alternation-1k-marathon", "strides", "short-hills", "hills-1min",
        "hills-10min", "hills-5min"])


def far_from_median(types, level):
    """The types served at a level whose load sits beyond the spread of their intent's
    median, with their ratio to it."""
    far = {}
    for intent in SessionIntent:
        loads = {kind.slug: load(kind, level) for kind in types
                 if kind.intent == intent and served(kind, level)}
        if loads:
            median = statistics.median(loads.values())
            far |= {slug: round(value / median, 2) for slug, value in loads.items()
                    if not median / SPREAD <= value <= median * SPREAD}
    return far


@pytest.mark.parametrize("level", range(CATALOGUE.levels + 1))
def test_a_type_stays_near_the_median_load_of_its_intent(level):
    assert far_from_median(MEASURED, level) == {}


def test_the_check_refuses_a_type_far_heavier_than_its_intent():
    reps = CATALOGUE.named("threshold-400s")
    [block] = reps.blocks
    harder = replace(reps, slug="threshold-1000s-3k", blocks=(replace(block, segments=(
        replace(block.segments[0], metres=1000, domain=PaceDomain.EFFORT_3K),)),))
    assert set(far_from_median([*MEASURED, harder], 0)) == {"threshold-1000s-3k"}
