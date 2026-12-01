"""A run's execution against its typed prescription: findings, each with its owner, and
the verdict the service rules before the coach writes.

The coach writes, he does not decide: what was the athlete's choice (a pace, a route),
what was the body's answer (a high HR at the usual pace) and what is only to be named
(a climb walked on a run whose climbs were to be run) are told apart here, from typed
fields and measures, never from prose.

What the intents ask (`redline.model.prescription`):
- the HR cap never applies on a climb; on the flat, an HR above the cap reads with the
  pace: faster than the reference easy pace is a choice, the same pace or slower is a
  state or sensor sign;
- the climbs of an easy run, where they are run, read their HR against the athlete's own
  easy HR at their grade (`redline.analysis.grade_hr`), with the grade-adjusted pace in
  the same way; a grade the athlete's history does not cover is not judged;
- a run's relief is a route choice, made before leaving, never mixed with the HR;
- `run_slow` names a walked climb; `power_hike` names a steep grade run and gives the
  share walked; `held` descents faster than the flat easy pace are an execution gap;
- repetitions run faster than their typed pace (`rep_pace_s`) are an execution gap: the
  pace is the prescription's, a faster one spends what the session was to keep;
- the segments of a session served in blocks, and its recoveries floated at an effort,
  run faster than the pace band their domain renders that week are an execution gap too;
  slower is the cost's to tell, a jogged recovery is never judged, and a segment without
  a band (no calibration of its reference) is not judged;
- the portion a long run ends on, read on its last flat kilometres, run faster than its
  band is an execution gap; a rising portion is held to its band on its last kilometre.

The cost (`redline.analysis.expected_rpe`): a run whose dose expects an RPE above the
prescribed session's range was run above its prescription, an execution choice that
receives the correction, never the RPE. A declared RPE outside the range of the dose run
is spoken of only with a second, independent sign on the same session (`RpeSign`): the
execution, a flat HR high at the usual pace, an HR high at pace, a poor night, or the
previous session of the kind on the same side. Without one it is kept and not said.

Not judged here: the effort's regularity of `race_effort` climbs. Walking reads the
cadence stream; without it, no walking is claimed.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from redline.analysis import climbs, easy_load, grade_hr
from redline.analysis.expected_rpe import Expectation
from redline.coach.fr import debrief as text
from redline.model import prescription, rulebook, terrain
from redline.model.cycle_templates import Range
from redline.model.notebook_views import KmSplit
from redline.model.streams import GAP_S, MOVING_MPS, WALK_CADENCE_PER_LEG, WALKED_SHARE
from redline.model.vocabulary import (
    ClimbIntent,
    DebriefVerdict,
    DescentIntent,
    FindingKind,
    FindingOwner,
    PaceDomain,
    RpeSide,
    RpeSign,
)

#: Gain and loss measured by a watch drift: a relief within this share above its cap is
#: within the measure's noise.
RELIEF_NOISE_PCT = 10
#: A pace from GPS and kilometre splits drifts by a few percent: a flat pace within this
#: share faster than the reference is the same pace.
PACE_NOISE_PCT = 3

OWNERS = {
    FindingKind.FLAT_TOO_FAST: FindingOwner.ATHLETE,
    FindingKind.STEEP_RUN: FindingOwner.ATHLETE,
    FindingKind.DESCENT_NOT_HELD: FindingOwner.ATHLETE,
    FindingKind.DPLUS_OVER: FindingOwner.ROUTE,
    FindingKind.DMINUS_OVER: FindingOwner.ROUTE,
    FindingKind.FLAT_HR_HIGH: FindingOwner.BODY,
    FindingKind.CLIMB_TOO_FAST: FindingOwner.ATHLETE,
    FindingKind.CLIMB_HR_HIGH: FindingOwner.BODY,
    FindingKind.CLIMB_WALKED: FindingOwner.NOTE,
    FindingKind.STEEP_WALKED_SHARE: FindingOwner.NOTE,
    FindingKind.REPS_FASTER: FindingOwner.ATHLETE,
    FindingKind.SEGMENTS_FASTER: FindingOwner.ATHLETE,
    FindingKind.FLOATS_FASTER: FindingOwner.ATHLETE,
    FindingKind.PORTION_FASTER: FindingOwner.ATHLETE,
    FindingKind.RUN_ABOVE_PRESCRIPTION: FindingOwner.ATHLETE,
    FindingKind.RPE_ABOVE: FindingOwner.BODY,
    FindingKind.RPE_BELOW: FindingOwner.NOTE,
}
#: The climb intents whose climbs are run easy: their HR is the athlete's easy HR at the
#: grade.
EASY_CLIMBS = (ClimbIntent.EASY, ClimbIntent.RUN_SLOW, ClimbIntent.POWER_HIKE)
RPE_FINDINGS = {RpeSide.ABOVE: FindingKind.RPE_ABOVE, RpeSide.BELOW: FindingKind.RPE_BELOW}


@dataclass(frozen=True)
class Finding:
    """`value` is what was done and `reference` what it is held against: s/km for the
    paces, the climbs' HR against the athlete's easy HR at their grade, metres for the
    relief, the walked share against the grade threshold, the
    walked climbs against the climbs found, the RPE expected of the dose run against the
    top of the prescribed range, a declared RPE against the bound of its range. `kms`
    names the kilometres concerned; `signs`, on an RPE out of range, the independent
    signs that let the coach speak of it (none: kept, not said)."""

    kind: FindingKind
    value: float
    reference: float
    kms: tuple[int, ...] = ()
    signs: tuple[RpeSign, ...] = ()

    @property
    def owner(self) -> FindingOwner:
        return OWNERS[self.kind]

    def as_json(self) -> dict:
        out = {"kind": str(self.kind), "owner": str(self.owner), "value": self.value,
               "reference": self.reference, "kms": list(self.kms)}
        if self.kind in RPE_FINDINGS.values():
            out["signs"] = [str(sign) for sign in self.signs]
        return out

    @classmethod
    def from_json(cls, data: dict) -> Finding:
        """A finding as `as_json` kept it with the verdict."""
        return cls(FindingKind(data["kind"]), float(data["value"]), float(data["reference"]),
                   tuple(data.get("kms") or ()),
                   tuple(RpeSign(sign) for sign in data.get("signs") or ()))


@dataclass(frozen=True)
class Cost:
    """What the run should have cost, as run and as prescribed, what the athlete
    declared, and the signs read off the run: the HR at pace, the night before."""

    declared: float | None
    run: Expectation | None
    prescribed: Expectation | None = None
    #: Where the previous session of the kind fell against its own range.
    previous: RpeSide = RpeSide.UNKNOWN
    signs: tuple[RpeSign, ...] = ()


@dataclass(frozen=True)
class Execution:
    verdict: DebriefVerdict
    findings: tuple[Finding, ...]

    def as_json(self) -> dict:
        return {"verdict": str(self.verdict),
                "findings": [finding.as_json() for finding in self.findings]}


@dataclass(frozen=True)
class Stretch:
    """A climb or a steep grade as run: its first kilometre, moving and walked time."""

    km: int
    moving_s: float
    walked_s: float

    @property
    def walked(self) -> bool:
        return self.moving_s > 0 and self.walked_s / self.moving_s >= WALKED_SHARE


def _stretch(streams: dict, start_m: float, end_m: float) -> Stretch | None:
    """Moving and walked time between two distances; None without a cadence stream."""
    time, distance, cadence = streams.get("t"), streams.get("d"), streams.get("cad")
    if not time or not distance or not cadence:
        return None
    speed = streams.get("v")
    moving = walked = 0.0
    for k in range(1, len(time)):
        here = distance[k]
        if here is None or not start_m < here <= end_m:
            continue
        step = time[k] - time[k - 1]
        if step > GAP_S or (speed is not None and (speed[k] or 0) < MOVING_MPS):
            continue
        moving += step
        if cadence[k] is not None and cadence[k] < WALK_CADENCE_PER_LEG:
            walked += step
    return Stretch(int(start_m // 1000) + 1, moving, walked)


def _climbs(streams: dict | None) -> list[climbs.Climb]:
    if not streams or not streams.get("d") or not streams.get("alt"):
        return []
    pairs = [(d, z) for d, z in zip(streams["d"], streams["alt"], strict=False)
             if d is not None and z is not None]
    if len(pairs) < 2:
        return []
    distance, elevation = (np.array(values, dtype=float) for values in zip(*pairs, strict=True))
    return climbs.detect(distance, elevation)


def _pace(rows: Sequence[KmSplit]) -> float:
    metres = sum(row["dist_m"] for row in rows)
    return sum(row["moving_s"] for row in rows) * 1000 / metres


def _terrain(row: KmSplit) -> terrain.Terrain:
    return terrain.of(row["dist_m"], row["dplus"], row["dminus"])


def _flat(session: dict, splits: Sequence[KmSplit], reference_pace_s: float | None,
          hr_trusted: bool) -> list[Finding]:
    """The flat HR above the cap, read with the pace against the reference easy pace."""
    cap, margin = session.get("hr_cap_bpm"), rulebook.current().parameters.split_hr_margin_bpm
    if (cap is None or margin is None or reference_pace_s is None or not hr_trusted
            or prescription.has_efforts(session)):
        return []
    above = [row for row in splits if _terrain(row) is terrain.Terrain.FLAT
             and row["hr"] is not None and row["hr"] > cap + margin]
    if not above:
        return []
    pace, kms = _pace(above), tuple(row["n"] for row in above)
    faster = pace < reference_pace_s * (1 - PACE_NOISE_PCT / 100)
    kind = FindingKind.FLAT_TOO_FAST if faster else FindingKind.FLAT_HR_HIGH
    return [Finding(kind, round(pace), round(reference_pace_s), kms)]


def _climb_hr(session: dict, streams: dict | None, curve: grade_hr.Curve | None,
              reference_pace_s: float | None, hr_trusted: bool) -> list[Finding]:
    """The climbs of an easy run whose HR exceeds the athlete's easy HR at their grade,
    read with their grade-adjusted pace. Only the stretches that climb, run, with an HR
    and on a grade the curve covers, are read: the climb found by the relief starts and
    ends on the flat."""
    margin = rulebook.current().parameters.climb_hr_margin_bpm
    if (curve is None or margin is None or reference_pace_s is None or not hr_trusted
            or not streams or session.get("hr_cap_bpm") is None
            or prescription.has_efforts(session)
            or prescription.climb_intent(session) not in EASY_CLIMBS):
        return []
    shape = easy_load.profile(streams)
    if shape is None:
        return []
    high: list[tuple[int, list[tuple[easy_load.Stretch, float]]]] = []
    for climb in _climbs(streams):
        read = [(stretch, expected) for stretch in shape.stretches
                if climb.start_m <= (stretch.start_m + stretch.end_m) / 2 <= climb.end_m
                and grade_hr.climbing(stretch.grade_pct)
                and stretch.hr is not None and not stretch.walked
                and (expected := curve.hr_at(stretch.grade_pct)) is not None]
        if read and _mean(read, lambda stretch, expected: (stretch.hr or 0) - expected) > margin:
            high.append((int(climb.start_m // 1000) + 1, read))
    if not high:
        return []
    read = [pair for _, pairs in high for pair in pairs]
    pace = 1000 / _mean(read, lambda stretch, _: stretch.flat_mps)
    faster = pace < reference_pace_s * (1 - PACE_NOISE_PCT / 100)
    return [Finding(FindingKind.CLIMB_TOO_FAST if faster else FindingKind.CLIMB_HR_HIGH,
                    round(_mean(read, lambda stretch, _: stretch.hr or 0)),
                    round(_mean(read, lambda _, expected: expected)),
                    tuple(dict.fromkeys(km for km, _ in high)))]


def _mean(read: Sequence[tuple[easy_load.Stretch, float]],
          value: Callable[[easy_load.Stretch, float], float]) -> float:
    """A value over stretches, weighted by their moving time."""
    moving = sum(stretch.moving_s for stretch, _ in read)
    return sum(value(stretch, expected) * stretch.moving_s for stretch, expected in read) / moving


def _relief(session: dict, dplus: float | None, dminus: float | None) -> list[Finding]:
    out = []
    for kind, done, cap in ((FindingKind.DPLUS_OVER, dplus, session.get("dplus_cap_m")),
                            (FindingKind.DMINUS_OVER, dminus, session.get("dminus_cap_m"))):
        if done is not None and cap is not None and done > cap * (1 + RELIEF_NOISE_PCT / 100):
            out.append(Finding(kind, float(done), float(cap)))
    return out


def _climb_intent(session: dict, streams: dict | None) -> list[Finding]:
    intent = prescription.climb_intent(session)
    if intent not in (ClimbIntent.RUN_SLOW, ClimbIntent.POWER_HIKE) or not streams:
        return []
    found = _climbs(streams)
    if intent is ClimbIntent.RUN_SLOW:
        walked = [stretch.km for climb in found
                  for stretch in [_stretch(streams, climb.start_m, climb.end_m)]
                  if stretch is not None and stretch.walked]
        return ([Finding(FindingKind.CLIMB_WALKED, float(len(walked)), float(len(found)),
                         tuple(dict.fromkeys(walked)))] if walked else [])
    threshold = float(session["power_hike_from_pct"])
    steep = [stretch for climb in found for section in climb.sections
             if section.grade_pct >= threshold
             for stretch in [_stretch(streams, section.start_m, section.end_m)]
             if stretch is not None and stretch.moving_s > 0]
    if not steep:
        return []
    share = sum(stretch.walked_s for stretch in steep) / sum(stretch.moving_s for stretch in steep)
    out = [Finding(FindingKind.STEEP_WALKED_SHARE, round(share, 2), threshold)]
    run = tuple(dict.fromkeys(stretch.km for stretch in steep if not stretch.walked))
    if run:
        out.append(Finding(FindingKind.STEEP_RUN, float(len(run)), threshold, run))
    return out


def _descents(session: dict, splits: Sequence[KmSplit],
              reference_pace_s: float | None) -> list[Finding]:
    if prescription.descent_intent(session) is not DescentIntent.HELD or reference_pace_s is None:
        return []
    fast = [row for row in splits if _terrain(row) is terrain.Terrain.DESCENT
            and row["pace_s"] < reference_pace_s]
    if not fast:
        return []
    return [Finding(FindingKind.DESCENT_NOT_HELD, round(_pace(fast)), round(reference_pace_s),
                    tuple(row["n"] for row in fast))]


def _reps(session: dict, reps: Sequence[dict]) -> list[Finding]:
    """The repetitions (`redline.model.debrief.workout_reps`) faster than their pace."""
    pace = session.get("rep_pace_s")
    if pace is None or not reps:
        return []
    fast = [(number, rep) for number, rep in enumerate(reps, start=1)
            if rep["dist_m"] > 0
            and rep["time_s"] * 1000 / rep["dist_m"] < pace * (1 - PACE_NOISE_PCT / 100)]
    if not fast:
        return []
    metres = sum(rep["dist_m"] for _, rep in fast)
    seconds = sum(rep["time_s"] for _, rep in fast)
    return [Finding(FindingKind.REPS_FASTER, round(seconds * 1000 / metres), float(pace),
                    tuple(number for number, _ in fast))]


#: The pace band a segment's domain renders in the run's week, from its declared seconds:
#: s/km, either end first; None without one.
BandOf = Callable[[PaceDomain, "int | None"], "Range | None"]


def _faster(kind: FindingKind, stretches: Sequence[tuple[int, dict, Range]]) -> list[Finding]:
    """The stretches run faster than the fast end of their band beyond the GPS noise."""
    fast = [(number, stretch, min(band.low, band.high)) for number, stretch, band in stretches
            if stretch["dist_m"] > 0 and stretch["time_s"] * 1000 / stretch["dist_m"]
            < min(band.low, band.high) * (1 - PACE_NOISE_PCT / 100)]
    if not fast:
        return []
    metres = sum(stretch["dist_m"] for _, stretch, _ in fast)
    seconds = sum(stretch["time_s"] for _, stretch, _ in fast)
    reference = sum(end * stretch["dist_m"] for _, stretch, end in fast) / metres
    return [Finding(kind, round(seconds * 1000 / metres), round(reference),
                    tuple(number for number, _, _ in fast))]


def _segments(session: dict, reps: Sequence[dict], band_of: BandOf | None) -> list[Finding]:
    """The segments of a session served in blocks (`redline.model.debrief.declared_reps`),
    and its floated recoveries, faster than the band their domain renders."""
    if band_of is None or not session.get("blocks"):
        return []
    segments, floats = [], []
    for number, rep in enumerate(reps, start=1):
        band = band_of(PaceDomain(rep["domain"]), rep.get("declared_s")) \
            if rep.get("domain") else None
        if band is not None:
            segments.append((number, rep, band))
        recovery = rep.get("recovery") or {}
        floated = band_of(PaceDomain(recovery["domain"]), None) \
            if recovery.get("domain") else None
        if floated is not None:
            floats.append((number, recovery, floated))
    return [*_faster(FindingKind.SEGMENTS_FASTER, segments),
            *_faster(FindingKind.FLOATS_FASTER, floats)]


def _portion(session: dict, splits: Sequence[KmSplit], band: Range | None) -> list[Finding]:
    """The portion a long run ends on, read on its last kilometres on the flat (its last
    one alone for a rising portion), faster than the fast end of its band."""
    km = session.get("portion_km")
    if band is None or km is None or not splits:
        return []
    count = 1 if session.get("portion_rising") else max(math.ceil(float(km)), 1)
    last = [row for row in splits[-count:] if _terrain(row) is terrain.Terrain.FLAT
            and row["dist_m"] > 0]
    if not last:
        return []
    fast_end = min(band.low, band.high)
    pace = _pace(last)
    if pace >= fast_end * (1 - PACE_NOISE_PCT / 100):
        return []
    return [Finding(FindingKind.PORTION_FASTER, round(pace), round(fast_end),
                    tuple(row["n"] for row in last))]


def _above_prescription(cost: Cost | None) -> list[Finding]:
    if cost is None or cost.run is None or cost.prescribed is None:
        return []
    if round(cost.run.expected) <= cost.prescribed.high:
        return []
    return [Finding(FindingKind.RUN_ABOVE_PRESCRIPTION, round(cost.run.expected, 1),
                    float(cost.prescribed.high))]


def rpe_findings(cost: Cost | None, findings: Sequence[Finding]) -> list[Finding]:
    """A declared RPE out of the range of the dose run, with the signs that let the
    coach speak of it; `findings` are the run's others, which may be a sign."""
    if cost is None or cost.run is None:
        return []
    side = cost.run.side(cost.declared)
    if side not in RPE_FINDINGS or cost.declared is None:
        return []
    signs = list(cost.signs)
    if any(finding.owner is FindingOwner.ATHLETE for finding in findings):
        signs.insert(0, RpeSign.EXECUTION)
    if any(finding.kind is FindingKind.FLAT_HR_HIGH for finding in findings):
        signs.append(RpeSign.FLAT_HR_HIGH)
    if any(finding.kind is FindingKind.CLIMB_HR_HIGH for finding in findings):
        signs.append(RpeSign.CLIMB_HR_HIGH)
    if cost.previous is side:
        signs.append(RpeSign.PATTERN)
    bound = cost.run.high if side is RpeSide.ABOVE else cost.run.low
    return [Finding(RPE_FINDINGS[side], float(cost.declared), float(bound),
                    signs=tuple(dict.fromkeys(signs)))]


def judge(session: dict | None, splits: Sequence[KmSplit], streams: dict | None, *,
          dplus: float | None, dminus: float | None, reference_pace_s: float | None,
          hr_trusted: bool = True, cost: Cost | None = None,
          reps: Sequence[dict] = (), curve: grade_hr.Curve | None = None,
          band_of: BandOf | None = None, portion_band: Range | None = None) -> Execution:
    """The findings of a run against its prescription and the verdict they make; `reps`
    are the repetitions read from its laps, `curve` the athlete's easy HR by grade on
    the day, `band_of` the pace band of a segment's domain in the run's week,
    `portion_band` the band of the portion its week ends its long run on."""
    if session is None:
        return Execution(DebriefVerdict.UNDETERMINED, ())
    findings = [*_relief(session, dplus, dminus),
                *_flat(session, splits, reference_pace_s, hr_trusted),
                *_climb_hr(session, streams, curve, reference_pace_s, hr_trusted),
                *_climb_intent(session, streams),
                *_descents(session, splits, reference_pace_s),
                *_reps(session, reps),
                *_segments(session, reps, band_of),
                *_portion(session, splits, portion_band),
                *_above_prescription(cost)]
    findings += rpe_findings(cost, findings)
    if any(finding.owner in (FindingOwner.ATHLETE, FindingOwner.ROUTE) for finding in findings):
        verdict = DebriefVerdict.EXECUTION_GAP
    elif splits or findings:
        verdict = DebriefVerdict.CONFORMING
    else:
        verdict = DebriefVerdict.UNDETERMINED
    return Execution(verdict, tuple(findings))


def rejudged(kept: Sequence[dict], cost: Cost | None) -> list[dict]:
    """The findings kept with a verdict, their RPE read again: an RPE declared after the
    debrief is ruled on the same findings, the others untouched."""
    others = [Finding.from_json(item) for item in kept
              if FindingKind(item["kind"]) not in RPE_FINDINGS.values()]
    return [finding.as_json() for finding in (*others, *rpe_findings(cost, others))]


def _render_rpe(finding: Finding) -> str:
    signs = set(finding.signs)
    above = finding.kind is FindingKind.RPE_ABOVE
    if not signs:
        template = text.RPE_SILENT
    elif above and RpeSign.EXECUTION in signs:
        template = text.RPE_ABOVE_EXECUTION
    elif signs == {RpeSign.PATTERN}:
        template = text.RPE_PATTERN
    else:
        template = text.RPE_ABOVE_COSTLIER if above else text.RPE_BELOW_SPOKEN
    return template.format(
        rpe=text.number(finding.value), bound=text.number(finding.reference),
        side=text.RPE_SIDES[finding.kind],
        signs=", ".join(text.RPE_SIGNS[sign] for sign in finding.signs))


def render(execution: Execution, cost: Cost | None = None) -> list[str]:
    """The verdict, the expected RPE and the findings as the coach reads them, each
    finding saying whose it is."""
    lines = [text.VERDICT.format(verdict=text.VERDICTS[execution.verdict])]
    if cost is not None and cost.run is not None:
        lines.append(text.EXPECTED_RUN.format(
            low=cost.run.low, high=cost.run.high, count=cost.run.sessions)
            + ("" if not cost.run.adjustments else text.EXPECTED_ADJUSTED.format(
                parts=", ".join(text.ADJUSTMENT.format(condition=text.CONDITIONS[condition],
                                                       value=text.signed(value))
                                for condition, value in cost.run.adjustments)))
            + ("" if cost.prescribed is None else text.EXPECTED_PRESCRIBED.format(
                low=cost.prescribed.low, high=cost.prescribed.high)))
    for finding in execution.findings:
        if finding.kind in RPE_FINDINGS.values():
            lines.append(_render_rpe(finding))
            continue
        lines.append(text.FINDINGS[finding.kind].format(
            value=text.number(finding.value), reference=text.number(finding.reference),
            pace=text.pace(finding.value), reference_pace=text.pace(finding.reference),
            kms=text.kilometres(finding.kms) if finding.kms else "",
            reps=", ".join(f"R{number}" for number in finding.kms),
            numbers=", ".join(str(number) for number in finding.kms),
            share=round(finding.value * 100), signed=text.signed(
                round((finding.value - finding.reference) / finding.reference * 100))
            if finding.reference else ""))
    return lines
