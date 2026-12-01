"""A run's execution against its typed prescription: findings, owners, verdict."""

import datetime as dt

import pytest
from test_weekly_plan import session

from redline.analysis import execution, expected_rpe, grade_hr
from redline.evaluation.debrief_bench import synthetic_streams
from redline.model.cycle_templates import Range
from redline.model.vocabulary import DebriefVerdict, FindingKind, FindingOwner, RpeSide, RpeSign
from redline.service import session_detail

#: 6:14/km.
REFERENCE = 374.0


def _judge(prescribed, legs, *, dplus=None, dminus=None, reference=REFERENCE, cost=None,
           reps=(), curve=None, band_of=None, portion_band=None):
    streams = synthetic_streams([list(leg) for leg in legs])
    splits = session_detail.km_splits(streams) or []
    return execution.judge(prescribed, splits, streams, dplus=dplus, dminus=dminus,
                           reference_pace_s=reference, cost=cost, reps=reps, curve=curve,
                           band_of=band_of, portion_band=portion_band)


def _kinds(ruled):
    return [finding.kind for finding in ruled.findings]


FLAT = (1000, 374, 0, 85, 145)


def test_a_flat_hr_above_the_cap_reads_with_the_pace():
    """Faster than the reference easy pace: a choice. At it or slower: the body's answer."""
    capped = session(hr_zone="Z2", hr_cap_bpm=157)
    fast = _judge(capped, [FLAT, (1000, 340, 0, 88, 162), (1000, 340, 0, 88, 163)])
    assert _kinds(fast) == [FindingKind.FLAT_TOO_FAST]
    assert fast.findings[0].owner is FindingOwner.ATHLETE and fast.findings[0].kms == (2, 3)
    assert fast.verdict is DebriefVerdict.EXECUTION_GAP
    slow = _judge(capped, [FLAT, (1000, 400, 0, 85, 163), (1000, 400, 0, 85, 163)])
    assert _kinds(slow) == [FindingKind.FLAT_HR_HIGH]
    assert slow.verdict is DebriefVerdict.CONFORMING
    assert "jamais un reproche" in execution.render(slow)[1]


def test_prescribed_efforts_leave_the_flat_hr_unjudged():
    pyramid = session(structure="efforts")
    pyramid["hr_cap_bpm"] = 157  # carried from a revision written before the rule
    ruled = _judge(pyramid, [FLAT, (1000, 300, 0, 90, 168), FLAT])
    assert ruled.findings == () and ruled.verdict is DebriefVerdict.CONFORMING


def test_the_relief_is_a_route_choice_past_the_measure_noise():
    capped = session(dplus_cap_m=400, dminus_cap_m=400)
    assert _judge(capped, [FLAT], dplus=430, dminus=380).findings == ()
    ruled = _judge(capped, [FLAT], dplus=652, dminus=640)
    assert _kinds(ruled) == [FindingKind.DPLUS_OVER, FindingKind.DMINUS_OVER]
    assert {finding.owner for finding in ruled.findings} == {FindingOwner.ROUTE}
    assert "D+ 652 m pour 400 m au plus (+63 %)" in execution.render(ruled)[1]


def test_a_walked_climb_is_named_without_reproach_when_climbs_were_to_be_run():
    slow = session(climb_intent="run_slow")
    climb = (600, 900, 8, 55, 165)
    ruled = _judge(slow, [FLAT, climb, FLAT])
    assert _kinds(ruled) == [FindingKind.CLIMB_WALKED]
    assert ruled.findings[0].owner is FindingOwner.NOTE
    assert ruled.verdict is DebriefVerdict.CONFORMING
    ran = _judge(slow, [FLAT, (600, 520, 8, 80, 168), FLAT])
    assert ran.findings == ()


def test_power_hike_names_a_steep_grade_run_and_gives_the_share_walked():
    hike = session(climb_intent="power_hike", power_hike_from_pct=10)
    walked = _judge(hike, [FLAT, (500, 1000, 14, 55, 160), FLAT])
    assert _kinds(walked) == [FindingKind.STEEP_WALKED_SHARE]
    assert walked.findings[0].value == pytest.approx(1.0, abs=0.05)
    run = _judge(hike, [FLAT, (500, 600, 14, 82, 172), FLAT])
    assert _kinds(run) == [FindingKind.STEEP_WALKED_SHARE, FindingKind.STEEP_RUN]
    assert run.verdict is DebriefVerdict.EXECUTION_GAP


def test_held_descents_faster_than_the_flat_easy_pace_are_an_execution_gap():
    held = session(descent_intent="held")
    ruled = _judge(held, [FLAT, (1000, 330, -5, 88, 140), FLAT])
    assert _kinds(ruled) == [FindingKind.DESCENT_NOT_HELD]
    assert _judge(held, [FLAT, (1000, 420, -5, 82, 135), FLAT]).findings == ()


def test_without_a_prescription_or_a_reading_nothing_is_ruled():
    assert execution.judge(None, [], None, dplus=None, dminus=None,
                           reference_pace_s=None).verdict is DebriefVerdict.UNDETERMINED
    assert execution.judge(session(), [], None, dplus=None, dminus=None,
                           reference_pace_s=None).verdict is DebriefVerdict.UNDETERMINED


# ------------------------------------------------------------------ the cost


def _expect(expected: float, low: int, high: int) -> expected_rpe.Expectation:
    return expected_rpe.Expectation(expected, low, high, sessions=7, residual=0.3)


def _cost(declared, run=(4.3, 3, 5), prescribed=None, **extra) -> execution.Cost:
    return execution.Cost(declared, _expect(*run),
                          None if prescribed is None else _expect(*prescribed), **extra)


def test_an_rpe_within_its_range_says_nothing():
    ruled = _judge(session(), [FLAT], cost=_cost(5))
    assert ruled.findings == () and ruled.verdict is DebriefVerdict.CONFORMING
    assert execution.render(ruled, _cost(5))[1] == (
        "RPE attendu pour la séance courue : 3-5 (7 séances de calibration)")


def test_an_rpe_out_of_range_without_a_second_sign_is_kept_not_said():
    ruled = _judge(session(), [FLAT], cost=_cost(7))
    assert _kinds(ruled) == [FindingKind.RPE_ABOVE]
    assert ruled.findings[0].signs == () and ruled.verdict is DebriefVerdict.CONFORMING
    assert ruled.findings[0].as_json()["signs"] == []
    assert "sans second indice : n'en parle pas" in execution.render(ruled)[-1]


def test_a_costlier_run_followed_as_prescribed_is_adjusted_without_reproach():
    ruled = _judge(session(), [FLAT], cost=_cost(7, signs=(RpeSign.POOR_NIGHT,)))
    assert ruled.findings[0].signs == (RpeSign.POOR_NIGHT,)
    assert ruled.verdict is DebriefVerdict.CONFORMING
    line = execution.render(ruled)[-1]
    assert "coûté plus que prévu" in line and "mauvaise nuit" in line


def test_a_run_run_above_its_prescription_gets_the_correction_never_the_rpe():
    """A long run prescribed at the easy pace, run as a race: its RPE is normal for what
    was run, the choice of running it so is the gap."""
    ruled = _judge(session(), [FLAT], cost=_cost(6, run=(5.6, 5, 7), prescribed=(4.0, 3, 5)))
    assert _kinds(ruled) == [FindingKind.RUN_ABOVE_PRESCRIPTION]
    assert ruled.findings[0].owner is FindingOwner.ATHLETE
    assert ruled.verdict is DebriefVerdict.EXECUTION_GAP
    assert "jamais le chiffre" in execution.render(ruled)[-1]
    above = _judge(session(), [FLAT], cost=_cost(8, run=(5.6, 5, 7), prescribed=(4.0, 3, 5)))
    assert above.findings[-1].signs == (RpeSign.EXECUTION,)
    assert "la correction porte sur le choix" in execution.render(above)[-1]
    close = _judge(session(), [FLAT], cost=_cost(5, run=(4.6, 4, 6), prescribed=(4.0, 3, 5)))
    assert close.findings == (), "a dose expected within the prescribed range is no gap"


def test_two_sessions_out_of_range_on_the_same_side_make_a_pattern():
    ruled = _judge(session(), [FLAT], cost=_cost(1, previous=RpeSide.BELOW))
    assert _kinds(ruled) == [FindingKind.RPE_BELOW]
    assert ruled.findings[0].signs == (RpeSign.PATTERN,)
    assert "une seule question" in execution.render(ruled)[-1]
    lower = _judge(session(), [FLAT], cost=_cost(1, signs=(RpeSign.HR_AT_PACE,)))
    assert "jamais de hausse de dose" in execution.render(lower)[-1]


def test_a_flat_hr_high_is_a_second_sign():
    capped = session(hr_zone="Z2", hr_cap_bpm=157)
    ruled = _judge(capped, [FLAT, (1000, 400, 0, 85, 163), (1000, 400, 0, 85, 163)],
                   cost=_cost(7))
    assert ruled.findings[-1].signs == (RpeSign.FLAT_HR_HIGH,)


def test_repetitions_faster_than_their_pace_are_an_execution_gap():
    threshold = session(workout="threshold", reps=3, rep_seconds=420, rep_pace_s=275)
    held = [{"time_s": 420, "dist_m": 1530}, {"time_s": 420, "dist_m": 1525},
            {"time_s": 420, "dist_m": 1540}]
    assert _judge(threshold, [FLAT], reps=held).findings == ()
    pushed = [*held[:2], {"time_s": 420, "dist_m": 1650}]
    ruled = _judge(threshold, [FLAT], reps=pushed)
    assert _kinds(ruled) == [FindingKind.REPS_FASTER]
    assert ruled.findings[0].kms == (3,) and ruled.verdict is DebriefVerdict.EXECUTION_GAP
    assert "R3 à 4:15/km pour 4:35/km" in execution.render(ruled)[-1]
    assert _judge(session(workout="threshold"), [FLAT], reps=pushed).findings == (), \
        "without a typed pace, the repetitions are compared within the session only"


#: Bands by domain, s/km slowest first: the goal pace and the first threshold.
BANDS = {"goal_pace": Range(258.0, 252.0), "first_threshold": Range(300.0, 286.0)}


def _band(domain, seconds):
    return BANDS.get(str(domain))


def _fartlek(segment_paces, float_paces):
    """Three minutes at the goal pace, each floated for a minute at the first threshold."""
    return [{"time_s": 60.0, "dist_m": round(60_000 / pace), "label": f"1′ ({n}/3)",
             "domain": "goal_pace", "declared_s": 60,
             **({"recovery": {"time_s": 60.0, "dist_m": round(60_000 / floated),
                              "domain": "first_threshold"}} if floated else {})}
            for n, (pace, floated) in enumerate(zip(segment_paces, float_paces, strict=True),
                                                start=1)]


def test_segments_and_floats_faster_than_their_band_are_an_execution_gap():
    served = session(workout="race-pace", session_type="fartlek-1-1", level=0, size=3,
                     blocks=[{"repeat": 3, "segments": []}])
    held = _fartlek((255, 253, 262), (295, 290, None))
    assert _judge(served, [FLAT], reps=held, band_of=_band).findings == (), \
        "within its band or slower: the cost tells"
    pushed = _fartlek((255, 238, 240), (295, 250, None))
    ruled = _judge(served, [FLAT], reps=pushed, band_of=_band)
    assert _kinds(ruled) == [FindingKind.SEGMENTS_FASTER, FindingKind.FLOATS_FASTER]
    assert ruled.findings[0].kms == (2, 3) and ruled.findings[1].kms == (2,)
    assert ruled.verdict is DebriefVerdict.EXECUTION_GAP
    lines = execution.render(ruled)
    assert "segments plus rapides que leur allure : n° 2, 3 à 3:59/km pour 4:12/km" in lines[1]
    assert "après les segments n° 2, à 4:10/km pour 4:46/km" in lines[2]
    assert _judge(served, [FLAT], reps=pushed).findings == (), "no band, no judgement"
    assert _judge(served, [FLAT], reps=pushed, band_of=lambda domain, seconds: None
                  ).findings == (), "a domain the calibration does not render is not judged"


def test_an_rpe_ruled_again_keeps_the_other_findings_and_reads_them_as_signs():
    kept = [{"kind": "flat_too_fast", "owner": "athlete", "value": 340.0, "reference": 374.0,
             "kms": [2, 3]},
            {"kind": "rpe_below", "owner": "note", "value": 1.0, "reference": 3.0, "kms": [],
             "signs": []}]
    again = execution.rejudged(kept, _cost(7))
    assert again[0] == kept[0]
    assert again[1]["kind"] == "rpe_above" and again[1]["signs"] == ["execution"]
    assert execution.rejudged(kept, _cost(4)) == kept[:1], "within its range: nothing kept"
    assert execution.rejudged(kept, None) == kept[:1]


# ------------------------------------------------------------------ climbs against the athlete

#: The fictional athlete's easy HR: 142 on the flat, 153 at 6 %.
CURVE = grade_hr.Curve(dt.date(2030, 3, 18), 3, (
    grade_hr.Bin(0, 142.0, 6, 3), grade_hr.Bin(6, 153.0, 6, 3)))
LEAD, TAIL = (2000, 374, 0, 85, 145), (1000, 374, 0, 85, 146)


def _climb(pace, hr, *, grade=6, cadence=85, **prescribed):
    return _judge(session(hr_cap_bpm=150, **prescribed),
                  [LEAD, (800, pace, grade, cadence, hr), TAIL], curve=CURVE)


def test_a_climb_reads_its_hr_against_the_athletes_own_at_its_grade():
    """Above the flat cap at the athlete's usual HR for the grade: nothing to say."""
    assert _climb(480, 156).findings == ()
    body = _climb(480, 165)
    assert _kinds(body) == [FindingKind.CLIMB_HR_HIGH] and body.findings[0].kms == (3,)
    assert body.findings[0].value == 165 and body.findings[0].reference == 153
    assert body.verdict is DebriefVerdict.CONFORMING
    assert "jamais un reproche" in execution.render(body)[1]
    pushed = _climb(420, 168)
    assert _kinds(pushed) == [FindingKind.CLIMB_TOO_FAST]
    assert pushed.verdict is DebriefVerdict.EXECUTION_GAP


def test_a_climb_the_curve_cannot_read_is_not_judged():
    assert _climb(520, 175, grade=10).findings == (), "no bin at 10 %: nothing interpolated"
    assert _climb(900, 165, cadence=55).findings == (), "a walked climb has no running HR"
    assert _climb(420, 175, climb_intent="race_effort").findings == ()
    no_curve = _judge(session(hr_cap_bpm=150), [LEAD, (800, 420, 6, 85, 175), TAIL])
    assert no_curve.findings == ()


def test_a_climb_hr_high_is_a_second_sign():
    ruled = _judge(session(hr_cap_bpm=150), [LEAD, (800, 480, 6, 85, 165), TAIL],
                   curve=CURVE, cost=_cost(6, run=(4.3, 3, 5)))
    rpe = ruled.findings[-1]
    assert rpe.kind is FindingKind.RPE_ABOVE and RpeSign.CLIMB_HR_HIGH in rpe.signs


def test_a_long_run_s_portion_faster_than_its_band_is_an_execution_gap():
    finish = session(workout="long", portion_km=3.0, portion_domain="effort_marathon")
    band = Range(305.0, 291.0)
    legs = [FLAT] * 9 + [(1000, 296, 0, 85, 160)] * 3
    assert _judge(finish, legs, portion_band=band).findings == ()
    pushed = [FLAT] * 9 + [(1000, 296, 0, 85, 160), (1000, 270, 0, 85, 165),
                           (1000, 268, 0, 85, 168)]
    ruled = _judge(finish, pushed, portion_band=band)
    assert _kinds(ruled) == [FindingKind.PORTION_FASTER]
    assert ruled.findings[0].kms == (10, 11, 12) and ruled.verdict is DebriefVerdict.EXECUTION_GAP
    rising = {**finish, "portion_rising": True}
    assert _kinds(_judge(rising, pushed, portion_band=band)) == [FindingKind.PORTION_FASTER]
    assert _judge(rising, [*pushed[:-1], (1000, 293, 0, 85, 160)], portion_band=band
                  ).findings == (), "a rising portion is held to its band on its last km"
    assert _judge(finish, pushed).findings == (), "no band, no judgement"
