"""What the engine settles and computes before a review, so the model only judges.

An easy-permit prediction is held or not by the minutes run: the engine writes that
verdict. A prediction bound to a measure settles alone. What is left, the model judges,
the oldest first. The long runs of the week prepared get their prediction from the
rulebook's ceiling, the model only giving its probability; the monthly calibration and
the capability that has not moved are computed, not asked for.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import pytest

from redline.analysis import permit_report, review_frame
from redline.model import permit, rulebook

TODAY = dt.date(2030, 12, 8)


def _prediction(key, due_on, **extra):
    return {"prediction_key": key, "due_on": due_on, "status": "open", "statement": f"{key} tient",
            "domain": "corps", "resolves_kind": None, "resolved_at": None, **extra}


class _Store:
    def __init__(self, predictions=(), plan=None, history=(), intakes=()):
        self.predictions = list(predictions)
        self.plan = plan
        self.history = list(history)
        self.intakes = list(intakes)

    def prediction_rows(self):
        return self.predictions

    def load_plan(self, week):
        return self.plan

    def pain_zones(self):
        return [{"slug": "knee", "label": "Genou", "active": True},
                {"slug": "calf", "label": "Mollet", "active": True}]

    def capability_history(self):
        return self.history

    def strava_intakes(self):
        return self.intakes

    def fuelled_sessions(self):
        return [{"on": dt.date(2030, 12, 7), "session": "w49-long", "target_g_h": 30.0,
                 "carbs_taken_g_h": 30.0, "gut_symptoms": 5.0},
                {"on": dt.date(2030, 11, 30), "session": "w48-long", "target_g_h": 30.0,
                 "carbs_taken_g_h": None, "gut_symptoms": None}]


def test_the_easy_permit_settles_by_the_minutes_run(monkeypatch):
    def line(key, status, actual):
        return permit.EfLine(key, dt.date(2030, 12, 3), 40, 45, actual_minutes=actual,
                             status=status)
    lines = [line("e1", "run", 41), line("e2", "run", None), line("e3", "skipped", None),
             line("e4", "upcoming", None)]
    choices = [{"iso_week": "2030-W49", "session_key": key, "prediction_key": f"easy-permit-{key}"}
               for key in ("e1", "e2", "e3", "e4")]
    monkeypatch.setattr(permit_report, "evaluated", lambda store, today: (lines, None, choices))
    monkeypatch.setattr(permit, "thresholds", lambda: permit.Thresholds(
        weeks=2, min_runs=3, agreement_min=5, withdrawal_days=3))
    store = _Store([_prediction(f"easy-permit-{key}", dt.date(2030, 12, 8))
                    for key in ("e1", "e2", "e3", "e4")])
    shown, commands, settled = review_frame._permit_verdicts(store, TODAY)
    assert commands == [
        ("prediction", "--key", "easy-permit-e1", "--outcome", "true"),
        ("prediction", "--key", "easy-permit-e2", "--outcome", "void", "--reason", "instrument"),
        ("prediction", "--key", "easy-permit-e3", "--outcome", "void", "--reason", "exposure")]
    assert settled == {"easy-permit-e1", "easy-permit-e2", "easy-permit-e3"}
    assert "couru 41 min pour 40 min choisies" in shown[0]


def test_the_model_judges_only_what_no_rule_settles_the_oldest_first(monkeypatch):
    monkeypatch.setattr(review_frame, "MAX_JUDGED", 2)
    store = _Store([
        _prediction("late", dt.date(2030, 11, 20)), _prediction("older", dt.date(2030, 11, 1)),
        _prediction("bound", dt.date(2030, 11, 2), resolves_kind="wake-trace"),
        _prediction("settled", dt.date(2030, 11, 3)), _prediction("future", dt.date(2031, 1, 1)),
        _prediction("third", dt.date(2030, 12, 1))])
    lines, judged = review_frame._judged(store, TODAY, {"settled"})
    assert [item.key for item in judged] == ["older", "late"]
    assert lines[0].startswith("PRÉDICTIONS À JUGER (2)")


def test_each_long_run_gets_one_prediction_per_active_zone(monkeypatch):
    book = rulebook.current()
    monkeypatch.setattr(rulebook, "current", lambda: replace(
        book, parameters=replace(book.parameters, long_run_wake_max=1.0)))
    session = {"id": "w50-long", "title": "Sortie longue", "date": "2030-12-15",
               "workout": "long", "status": "planned"}
    monkeypatch.setattr(review_frame.weekly_plan_model, "active",
                        lambda plan: plan["revisions"][-1])
    store = _Store(plan={"revisions": [{"sessions": [session, {**session, "id": "w50-ef",
                                                                "workout": "easy"}]}]})
    lines, prepared = review_frame._prepared(store, "2030-W50", TODAY)
    assert [(item.key, item.zone) for item in prepared] == [
        ("long-run-w50-long-knee", "knee"), ("long-run-w50-long-calf", "calf")]
    assert "la trace Genou au réveil du lendemain reste au plus à 1" in lines[1]
    monkeypatch.setattr(rulebook, "current", lambda: book)
    assert review_frame._prepared(store, "2030-W50", TODAY) == ([], [])


def test_a_draft_that_raises_the_load_is_flagged(monkeypatch):
    from redline.analysis import weekly_draft

    def revision(volume, long_km):
        return {"volume_target_km": volume, "sessions": [
            {"id": "l", "kind": "run", "workout": "long", "status": "planned",
             "distance_target_km": long_km}]}
    plans = {"2030-W49": {"revisions": [revision(8.0, 0)]}, "2030-W50": None}
    store = _Store()
    store.load_plan = plans.get
    monkeypatch.setattr(weekly_draft, "frame", lambda store, week, today: object())
    monkeypatch.setattr(weekly_draft, "draft", lambda found, stamp: revision(12.0, 3))
    assert review_frame._rises(store, "2030-W49", "2030-W50", TODAY) == [
        "volume_target_km: 8 -> 12 km", "long run: 0 -> 3 km"]
    plans["2030-W50"] = {"revisions": [revision(12.0, 3)]}
    assert review_frame._rises(store, "2030-W49", "2030-W50", TODAY) == []


def test_the_controls_compare_the_week_to_its_own_medians():
    def intake(day, moving, elapsed, note, km):
        return {"started_at": f"{day}T08:00:00+00:00", "sport": "Run", "debrief_verdict": "held",
                "distilled": {"name": "Sortie", "moving_s": moving, "elapsed_s": elapsed,
                              "description": note, "distance_m": km * 1000}}
    store = _Store(intakes=[intake("2030-11-20", 3600, 3700, "x" * 40, 10),
                            intake("2030-11-27", 3600, 3800, "x" * 60, 10),
                            intake("2030-12-04", 3000, 4000, "", 8)])
    lines = review_frame._activities(store, "2030-W49")
    assert len(lines) == 2
    assert "held · pauses 25 % (4 %) · note 0 car. (50)" in lines[1]


def test_the_fuelled_sessions_of_the_week_carry_their_gut_symptoms():
    assert review_frame._fuel(_Store(), "2030-W49") == [
        review_frame.text.FUEL,
        "- 2030-12-07 · w49-long · cible 30 g/h · pris 30 · troubles digestifs 5/10"]
    assert "non déclaré" in review_frame._fuel(_Store(), "2030-W48")[1]


def test_a_capability_that_has_not_moved_for_two_months_is_flagged():
    def evaluation(slug, day, score):
        return {"slug": slug, "evaluated_on": dt.date.fromisoformat(day), "score": score}
    store = _Store(history=[
        evaluation("still", "2030-08-15", 3), evaluation("still", "2030-10-10", 3),
        evaluation("moving", "2030-08-15", 2), evaluation("moving", "2030-11-20", 3)])
    lines = review_frame._capabilities(store, dt.date(2030, 11, 1), dt.date(2030, 11, 30))
    assert lines[1].startswith("- still · 3 → 3 · IMMOBILE depuis 107 jours")
    assert lines[2] == "- moving · 2 → 3"


@pytest.mark.parametrize(("reasons", "voids", "signals"), [
    (["optimistic", "optimistic", "cautious"], 0, ["réfutées surtout optimistes (optimistes sur réfutées) : corps 2/3."]),
    (["optimistic", "cautious"], 0, ["aucun signal"]),
    ([], 2, ["2 void sur 5 soldées"]),
])
def test_the_calibration_signals_are_computed(reasons, voids, signals):
    resolved = dt.datetime(2030, 11, 15, tzinfo=dt.UTC)
    rows = [_prediction(f"r{number}", dt.date(2030, 11, 10), status="resolved", outcome=False,
                        outcome_reason=reason, resolved_at=resolved)
            for number, reason in enumerate(reasons)]
    rows += [_prediction(f"v{number}", dt.date(2030, 11, 10), status="void", resolved_at=resolved)
             for number in range(voids)]
    rows += [_prediction(f"t{number}", dt.date(2030, 11, 10), status="resolved", outcome=True,
                         resolved_at=resolved) for number in range(3 if voids else 0)]
    lines = review_frame._calibration(_Store(rows), dt.date(2030, 11, 1), dt.date(2030, 11, 30))
    for signal in signals:
        assert any(signal in line for line in lines)
