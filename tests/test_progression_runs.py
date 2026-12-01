"""The run lineages: declared in the rulebook by intent, their level read from the plan,
proposed."""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest
from conftest import CATALOGUE
from test_progression_strength import PROGRESSION, book_with
from test_weekly_plan import revision, session

from redline.analysis import expected_rpe, ledger, progression_runs
from redline.analysis.progression import StepTally, propose
from redline.model import rulebook, session_types
from redline.model.progression import (
    Bound,
    Dose,
    Move,
    RiseOutcome,
    Signal,
    Veto,
    VetoKind,
    default,
    leveled,
)
from redline.model.vocabulary import OverrideReason

MONDAY = dt.date(2030, 3, 4)
ZONE = "knee"
RUNS = """reserve_min = 1
following_pain_max = 2

[[progression.lineages]]
slug = "threshold-level"
family = "intervals"
intent = "threshold"
"""


def day(offset: int) -> dt.date:
    return MONDAY + dt.timedelta(days=offset)


def threshold(on: dt.date, level: int | None, *, kind: str = "threshold-5min") -> dict:
    """A threshold session served from `kind` at `level`; untyped without a level."""
    typed = {} if level is None else {"session_type": kind, "level": level}
    return session(f"thr-{on.isoformat()}", on.isoformat(), "threshold", reps=5,
                   rep_seconds=300, recovery_seconds=60, **typed)


class Store:
    """Plans by week, kept debrief verdicts by activity, nothing else declared."""

    def __init__(self, plans: dict[str, list[dict]], verdicts: dict[int, list[dict]]):
        self.plans, self.verdicts = plans, verdicts

    def cycle_for_week(self, week):
        return None

    def load_plan(self, week):
        sessions = self.plans.get(week)
        return None if sessions is None else {"week": week,
                                              "revisions": [revision(sessions=sessions)]}

    def debrief_verdict(self, activity_id):
        found = self.verdicts.get(activity_id)
        return None if found is None else {"verdict": "conforming", "findings": found}

    def daily_rows(self):
        return []

    def active_cycle(self):
        return None

    def missed_session_dates(self):
        return []

    def weekly_instrument_rows(self):
        return []


class ReadStore(Store):
    """A store that kept the laps of every capture."""

    def __init__(self, plans, verdicts, *, laps):
        super().__init__(plans, verdicts)
        self.laps = laps

    def strava_intake(self, activity_id):
        return {"distilled": {"id": activity_id, "sport": "Run", "laps": [
            {"moving_s": seconds, "distance_m": metres} for seconds, metres in self.laps]}}


def run(on: dt.date, activity: int, *, rpe=7.0, reserve=1.0, pain=0.5) -> ledger.Row:
    return ledger.Row(on, "threshold", idempotency_key=f"strava:{activity}", km=10, hours=1.0,
                      rpe=rpe, reserve=reserve, pains={ZONE: pain})


def easy(on: dt.date, pain=0.5) -> ledger.Row:
    return ledger.Row(on, "easy", km=8, hours=0.8, pains={ZONE: pain})


def morning(on: dt.date, value=0.0) -> ledger.Row:
    return ledger.Row(on, "wake-trace", pains={ZONE: value})


# ------------------------------------------------------------------ declaration

def test_a_run_lineage_names_its_intent_and_the_catalogue_bounds_its_level():
    declared = book_with(PROGRESSION + RUNS).progression.of("threshold-level")
    assert declared.intent == "threshold" and declared.family == "intervals"
    assert declared.bounds == ()
    assert leveled(declared, 6).bound("level") == Bound(0, 6, 1)
    assert declared.parameter("reserve_min") == 1
    assert declared.parameter("following_pain_max") == 2


@pytest.mark.parametrize(("text", "problem"), [
    (RUNS.replace('intent = "threshold"\n', ""), "a run lineage names the intent"),
    (RUNS.replace("reserve_min = 1\n", ""), "a run lineage needs reserve_min"),
    (RUNS.replace('intent = "threshold"', 'intent = "speed"'), "'speed' unknown"),
    (RUNS + "level = { minimum = 0, maximum = 6, step = 1 }\n", "declare no bound"),
])
def test_a_run_lineage_missing_what_it_needs_is_refused(text, problem):
    with pytest.raises(rulebook.RulebookError, match=problem):
        book_with(PROGRESSION + text)


def test_an_exercise_lineage_names_no_intent():
    entry = ('\n[[progression.lineages]]\nslug = "a"\nfamily = "strength-time"\n'
             'intent = "threshold"\nseconds = { minimum = 15, maximum = 30, step = 5 }\n')
    with pytest.raises(rulebook.RulebookError, match="a run lineage names the intent"):
        book_with(PROGRESSION + entry)


# ------------------------------------------------------------------ exposures

FAMILY = default()["intervals"]


def lineage():
    return leveled(book_with(PROGRESSION + RUNS).progression.of("threshold-level"),
                   CATALOGUE.levels)


def plans_of(store):
    return progression_runs.Plans(store, CATALOGUE)


def test_the_level_is_the_planned_sessions_and_the_readings_the_ledgers():
    plans = plans_of(Store({"2030-W10": [threshold(day(1), 4)]}, {}))
    rows = [morning(day(-5)), run(day(1), 11), morning(day(2)), easy(day(2)), easy(day(3)),
            easy(day(5))]
    store = Store({"2030-W10": [threshold(day(1), 4)]}, {11: [{"owner": "athlete"}]})
    found = progression_runs.exposures(store, rows, lineage(), FAMILY, plans, [ZONE], None)
    assert [exposure.on for exposure in found] == [day(1)]
    assert found[0].prescribed == Dose.of(level=4)
    readings = {reading.signal: reading.value for reading in found[0].readings}
    assert readings[Signal.EXECUTION_GAPS] == 1
    assert readings[Signal.RESERVE_REPS] == 1
    assert readings[Signal.RPE_OVER_RANGE] is None, "no history, no expected range"


def test_a_session_run_as_its_dose_expects_rises_one_level():
    rows = [morning(day(-5)), run(day(1), 11), morning(day(2)), easy(day(2)), easy(day(3)),
            easy(day(5))]
    store = Store({"2030-W10": [threshold(day(1), 4)]}, {11: []})
    history = expected_rpe.History(
        rows, lambda row: None, lambda day: None,
        expected_rpe.Settings(26, 3, 5, 1.0, 1.5, 2.0))
    history.expectation = lambda row: expected_rpe.Expectation(7.0, 6, 8, 5, 0.3)  # type: ignore[method-assign]
    found = progression_runs.exposures(store, rows, lineage(), FAMILY,
                                       plans_of(store), [ZONE], history)
    readings = {reading.signal: reading.value for reading in found[0].readings}
    assert readings[Signal.RPE_OVER_RANGE] == -1
    proposal = propose(FAMILY, lineage(), found, current=None, today=day(7))
    assert proposal.move == Move.UP
    assert proposal.dose == Dose.of(level=5)


def test_a_session_served_in_blocks_is_read_on_its_type_s_rpe_and_on_its_laps_once_read():
    blocks = session_types.payload(session_types.expand(CATALOGUE.named("threshold-400s"), 12))
    served = session(f"thr-{day(1).isoformat()}", day(1).isoformat(), "threshold",
                     session_type="threshold-400s", level=4, size=12, blocks=blocks)
    rows = [morning(day(-5)), run(day(1), 11, rpe=6.0), morning(day(2)), easy(day(2)),
            easy(day(3)), easy(day(5))]
    store = Store({"2030-W10": [served]}, {11: [{"owner": "athlete"}]})
    found = progression_runs.exposures(store, rows, lineage(), FAMILY, plans_of(store),
                                       [ZONE], None)
    assert [exposure.prescribed for exposure in found] == [Dose.of(level=4)]
    readings = {reading.signal: reading.value for reading in found[0].readings}
    assert readings[Signal.RPE_OVER_RANGE] == -0.5, "6 declared against the 6.5 it aims at"
    assert Signal.EXECUTION_GAPS not in readings, "no capture: its laps are not read"
    proposal = propose(FAMILY, lineage(), found, current=None, today=day(7))
    assert proposal.move == Move.UP and proposal.dose == Dose.of(level=5)
    read = ReadStore({"2030-W10": [served]}, {11: [{"owner": "athlete"}]}, laps=[
        (900, 2400), *[(round(400 / 4.5), 400), (60, 150)] * 11, (round(400 / 4.5), 400),
        (600, 1600)])
    found = progression_runs.exposures(read, rows, lineage(), FAMILY, plans_of(read),
                                       [ZONE], None)
    readings = {reading.signal: reading.value for reading in found[0].readings}
    assert readings[Signal.EXECUTION_GAPS] == 1, "its laps read against its blocks"
    assert propose(FAMILY, lineage(), found, current=None, today=day(7)).move == Move.HOLD, \
        "an execution gap once read holds the level"


def test_a_session_without_a_typed_level_is_no_exposure_and_the_plan_gives_the_current_one():
    store = Store({"2030-W10": [threshold(day(1), None)],
                   "2030-W11": [threshold(day(8), 5)]}, {})
    plans = plans_of(store)
    assert progression_runs.exposures(store, [run(day(1), 11)], lineage(), FAMILY, plans,
                                      [ZONE], None) == []
    assert progression_runs.current_dose(FAMILY, lineage(), plans, "2030-W11") == Dose.of(
        level=5)


def test_a_lineage_follows_its_intent_whichever_type_serves_it():
    store = Store({"2030-W10": [threshold(day(1), 3, kind="threshold-3min")],
                   "2030-W11": [threshold(day(8), 2, kind="s1-repetitions")]}, {})
    plans = plans_of(store)
    found = progression_runs.exposures(store, [run(day(1), 11), run(day(8), 12)], lineage(),
                                       FAMILY, plans, [ZONE], None)
    assert [exposure.on for exposure in found] == [day(1)], \
        "a first-threshold type serves another intent"


# ------------------------------------------------------------------ vetoes

def test_a_gate_that_did_not_open_vetoes_a_rise(monkeypatch):
    book = book_with(PROGRESSION + RUNS)
    monkeypatch.setattr(rulebook, "current", lambda: book)
    zones = [ledger.PainZone(ZONE, "Genou")]
    found = progression_runs.vetoes(Store({}, {}), book, [easy(day(-6), pain=3.0)], "2030-W10",
                                    day(0), zones)
    assert [veto.kind for veto in found] == [VetoKind.GATE]
    assert "2030-W09" in found[0].fact


# ------------------------------------------------------------------ the bounded override

CEILING = Dose.of(level=5)


class Written(Store):
    def prediction_rows(self):
        return [{"prediction_key": "w11-seuil", "status": "open"},
                {"prediction_key": "w09-old", "status": "resolved"}]

    def pain_zones(self):
        return []


@pytest.fixture
def ruled(monkeypatch):
    """The lineage's ceiling is level 5; `vetoed` sets the vetoes."""
    from redline.model.progression import Proposal

    state = {"vetoes": ()}
    monkeypatch.setattr(ledger, "parse_ledger", lambda store: [])
    monkeypatch.setattr(progression_runs, "proposals", lambda store, book, today, week: [
        Proposal("threshold-level", "intervals", Move.UP, Move.UP, "tolerated", CEILING,
                 CEILING, CEILING)])
    monkeypatch.setattr(progression_runs, "vetoes", lambda *args: state["vetoes"])

    def check(*sessions, before=(), plans=None):
        store = Written(plans or {}, {})
        return progression_runs.override_errors(
            store, book_with(PROGRESSION + RUNS), "2030-W11", revision(sessions=list(sessions)),
            revision(sessions=list(before)) if before else None, day(7))

    check.state = state
    return check


def written(level, **extra):
    return {**threshold(day(10), level), **extra}


OVERRIDE = {"override_reason": "tolerated_more", "override_prediction": "w11-seuil"}


def test_a_level_at_its_ceiling_declares_no_override(ruled):
    assert ruled(written(5)) == []
    assert ruled(written(4)) == [], "a plan may always prescribe less"
    assert "no override at or under the ceiling" in ruled(written(5, **OVERRIDE))[0]


def test_one_step_above_the_ceiling_is_the_bounded_override(ruled):
    assert ruled(written(6, **OVERRIDE)) == []
    assert "declare override_reason" in ruled(written(6))[0]
    assert "more than one step above" in ruled(written(7, **OVERRIDE))[0]


def test_the_override_needs_an_open_prediction_and_no_veto(ruled):
    late = {**OVERRIDE, "override_prediction": "w09-old"}
    assert "no open prediction w09-old" in ruled(written(6, **late))[0]
    ruled.state["vetoes"] = (Veto(VetoKind.TAPER, "taper_weeks", "race 2030-04-06"),)
    assert "under a veto: taper_weeks race 2030-04-06" in ruled(written(6, **OVERRIDE))[0]


def test_never_two_overrides_in_a_row_on_a_lineage(ruled):
    earlier = {**threshold(day(3), 5), **OVERRIDE}
    found = ruled(written(6, **OVERRIDE), plans={"2030-W10": [earlier]})
    assert len(found) == 1 and "never twice in a row" in found[0]
    plain = threshold(day(3), 5)
    assert ruled(written(6, **OVERRIDE), plans={"2030-W10": [plain]}) == []


def test_a_level_carried_unchanged_is_not_checked_again(ruled):
    assert ruled(written(7), before=[written(7)]) == []
    assert ruled(written(7), before=[written(6)]) != []


# ------------------------------------------------------------------ the tally

HILLS = """
[[progression.lineages]]
slug = "hill-level"
family = "intervals"
intent = "hills"
"""


def hills(on: dt.date, level: int) -> dict:
    return session(f"hil-{on.isoformat()}", on.isoformat(), "hills", reps=8, rep_seconds=60,
                   recovery_seconds=120, session_type="hills-1min", level=level)


class Tallied(Store):
    def __init__(self, plans, verdicts, predictions=()):
        super().__init__(plans, verdicts)
        self.predictions = list(predictions)

    def prediction_rows(self):
        return self.predictions


def answered(on: dt.date, activity: int, kind: str = "threshold") -> list[ledger.Row]:
    """A quality session, its next morning and the easy runs after it, all clean."""
    quality = run(on, activity)
    if kind != "threshold":
        quality = ledger.Row(on, kind, idempotency_key=f"strava:{activity}", km=10,
                             hours=1.0, rpe=7.0, reserve=1.0, pains={ZONE: 0.5})
    return [quality, morning(on + dt.timedelta(days=1)), easy(on + dt.timedelta(days=1)),
            easy(on + dt.timedelta(days=2)), easy(on + dt.timedelta(days=4))]


@pytest.fixture
def reviewed(monkeypatch):
    """The reviews of the declared lineages over `rows`, every RPE within its range."""
    def within(store, rows, config):
        history = expected_rpe.History(rows, lambda row: None, lambda day: None, config)
        history.expectation = lambda row: expected_rpe.Expectation(7.0, 6, 8, 5, 0.3)  # type: ignore[method-assign]
        return history

    monkeypatch.setattr(expected_rpe, "settings",
                        lambda: expected_rpe.Settings(26, 3, 5, 1.0, 1.5, 2.0))
    monkeypatch.setattr(expected_rpe, "history", within)
    monkeypatch.setattr(ledger, "pain_zones", lambda store: [ledger.PainZone(ZONE, "Genou")])

    def review(store, rows, declared=RUNS):
        monkeypatch.setattr(ledger, "parse_ledger", lambda _: rows)
        return progression_runs.reviews(store, book_with(PROGRESSION + declared))

    return review


def test_the_tally_reads_each_rise_and_each_override(reviewed):
    plans = {"2030-W10": [threshold(day(1), 4)], "2030-W11": [threshold(day(8), 5)],
             "2030-W12": [{**threshold(day(15), 6), "override_reason": "athlete_choice",
                           "override_prediction": "w12-seuil"}]}
    store = Tallied(plans, {11: [], 12: [], 13: [{"owner": "athlete"}]},
                    [{"prediction_key": "w12-seuil", "status": "resolved", "outcome": False}])
    rows = [*answered(day(1), 11), *answered(day(8), 12), *answered(day(15), 13)]
    [found] = reviewed(store, rows)
    assert found.tally.tolerated == (day(8),)
    assert found.tally.failed == (day(15),)
    assert found.tally.suggestion is None, "two rises read say nothing of the step"
    [override] = found.overrides
    assert override.on == day(15) and override.prediction == "w12-seuil"
    assert override.followed == RiseOutcome.FAILED and override.borne_out is False


def test_two_lineages_rising_the_same_week_are_unread_for_both(reviewed, monkeypatch):
    book = rulebook.current()
    monkeypatch.setattr(rulebook, "current", lambda: dataclasses.replace(
        book, parameters=dataclasses.replace(book.parameters, quality_sessions_per_week=2)))
    plans = {"2030-W10": [threshold(day(1), 4), hills(day(3), 6)],
             "2030-W11": [threshold(day(8), 5), hills(day(10), 7)]}
    store = Tallied(plans, {11: [], 12: [], 21: [], 22: []})
    rows = [*answered(day(1), 11), *answered(day(3), 21, "hills"),
            *answered(day(8), 12), *answered(day(10), 22, "hills")]
    found = {review.lineage: review.tally for review in reviewed(store, rows, RUNS + HILLS)}
    assert found["threshold-level"].unread == (day(8),)
    assert found["hill-level"].unread == (day(10),)
    assert not found["threshold-level"].tolerated and not found["hill-level"].tolerated


def test_the_tally_reads_as_the_coach_reads_it():
    tally = StepTally((day(8), day(22)), (day(15),), (), ())
    override = progression_runs.Override(day(15), OverrideReason.ATHLETE_CHOICE, "w12-seuil",
                                         RiseOutcome.FAILED, None)
    lines = progression_runs.render_reviews([
        progression_runs.Review("threshold-reps", tally, (override,)),
        progression_runs.Review("hill-reps", StepTally((), (), (), ()), ())])
    assert lines[1] == ("- threshold-reps : tolérées 2 (12/03, 26/03) ; ratées 1 (19/03) · "
                        "trop peu de hausses lues pour juger le cran (3 sur 5)")
    assert lines[2] == ("  dérogation du 19/03 (choix de l'athlète) : ratée, prédiction pas "
                        "encore tranchée")
    assert lines[3] == "- hill-reps : aucune hausse courue"
    assert progression_runs.render_reviews([]) == []
