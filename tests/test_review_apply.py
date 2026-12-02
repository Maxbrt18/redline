"""The engine applies a review's output through the coach's own write paths, or refuses
all of what does not pass at once.

The model judges; the engine writes. A verdict, a plan amendment or a note that the
engine would refuse from a CLI is refused here too, and every refusal comes back in one
list so that the single correction run can fix them all.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from redline.analysis.review_frame import Frame, Judged, Prepared
from redline.model import vault_layout
from redline.model.vocabulary import ProactiveKind
from redline.service import plan_revision
from redline.service import review as review_service
from redline.service.agent import RunResult

TODAY = dt.date(2030, 12, 8)
WEEK, UPCOMING = "2030-W49", "2030-W50"
LONG_RUN = {"id": "w50-long", "title": "Sortie longue", "date": "2030-12-15", "kind": "run",
            "workout": "long", "status": "planned"}


class _Store:
    def __init__(self, plan=None):
        self.submitted: list[tuple[str, dict]] = []
        self.plan = plan
        self.records: list[dict] = []

    def submit(self, kind, payload, *, command_key, turn_id, actor):
        self.submitted.append((kind, payload))
        return SimpleNamespace(staged=True, result=None)

    def load_plan(self, week):
        return self.plan

    def pain_zones(self):
        return [{"slug": "knee", "label": "Genou", "active": True}]

    def review_rows(self, kind, since):
        return self.records

    def latest_capabilities(self):
        return [{"capability_number": 2, "slug": "cap2-hills", "need": "monter", "scale": 5,
                 "lock_reason": None}]


def _vault(root):
    notes = {
        vault_layout.DECISIONS: "# Décisions\n\n## 2030-12-01 — Avant\ncorps\n",
        vault_layout.MENTAL_BANK: ("# Banque\n## Les preuves\n| Date | Quoi | Mots |\n|---|---|---|\n"
                                   "| 2030-11-28 | a | b |\n"),
        vault_layout.ADHERENCE: ("# Observance\n| Date | Demandé | Suivi | Ensuite |\n"
                                 "|---|---|---|---|\n| 2030-11-01 | a | b | c |\n"),
        vault_layout.HOT_CACHE: "# Hot cache\n## Le plan\nancien\n",
    }
    for path, body in notes.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(body, encoding="utf-8")


def _frame(**overrides):
    values = {"kind": ProactiveKind.WEEKLY, "period": WEEK, "dossier": "DOSSIER",
              "judged": (Judged("k1"),),
              "prepared": (Prepared("long-run-w50-long", UPCOMING, "w50-long", None, 1.0),),
              "settled": (("prediction", "--key", "easy-permit-e1", "--outcome", "true"),),
              "closing": "Volume : 42 km."}
    return Frame(**{**values, **overrides})


WEEKLY = {
    "send": True, "text": "Semaine tenue.",
    "verdicts": [{"key": "k1", "outcome": "void", "reason": "exposure"}],
    "probabilities": [{"key": "long-run-w50-long", "probability": 0.8}],
    "plan": {"patch": "", "reason": "", "evidence": [], "changes": [],
             "decision": {"by": "judgment", "rule": "", "alternatives": []}},
    "increase": {"statement": "", "probability": 0.5, "due_on": "", "challenge": ""},
    "capabilities": [{"slug": "cap2-hills", "score": 3, "status": "amber",
                      "next_test": "SL vallonnée"}],
    "facts": ["angle \"semaine tenue\""], "reading": "Lecture.",
    "opening": "Intention.", "decisions": [{"title": "Volume tenu", "body": "Le coach."}],
    "corrections": [], "proofs": [], "adherence": [["2030-12-07", "x", "suivie", "y"]],
    "hot_cache": [{"heading": "Le plan", "body": "nouveau"}],
}


@pytest.fixture
def applied(tmp_path, monkeypatch):
    _vault(tmp_path)
    failures: list[list[str]] = [[], []]
    monkeypatch.setattr(review_service, "_static_failures", lambda root: failures.pop(0))
    monkeypatch.setattr(review_service, "active", lambda plan: plan["revisions"][-1])
    monkeypatch.setattr(plan_revision, "checked",
                        lambda store, week, revision, existing, **kw: (None, revision))
    monkeypatch.setattr(plan_revision, "patched_revision",
                        lambda store, week, patch, existing, **kw: {
                            **{key: value for key, value in patch.items() if key != "sessions"},
                            "revision": 2,
                            "sessions": [{**LONG_RUN, **(patch.get("sessions") or [{}])[0]}]})

    def run(output, *, frame=None, store=None, failing=None):
        if failing is not None:
            failures[:] = failing
        store = store or _Store(plan={"week": UPCOMING, "revisions": [
            {"revision": 1, "sessions": [LONG_RUN]}]})
        check = review_service.ReviewCheck(store, tmp_path, frame or _frame(), today=TODAY,
                                           stamp="2030-12-08T18:00:00+01:00")
        refusals = check.apply(RunResult(structured=output), "turn-1")
        return refusals, store, check
    return run


def test_a_whole_weekly_output_is_written_through_the_coach_paths(applied, tmp_path):
    refusals, store, check = applied(WEEKLY)
    assert refusals == []
    assert check.review is not None
    predictions = [payload for kind, payload in store.submitted if kind == "prediction.upsert"]
    assert [(row["prediction_key"], row["operation"]) for row in predictions] == [
        ("easy-permit-e1", "resolve"), ("k1", "resolve"), ("long-run-w50-long", "create")]
    created = predictions[-1]
    assert created["resolves_on"] == {"kind": "wake-trace", "date": "2030-12-16",
                                      "success_if": "<=1"}
    assert created["probability"] == 0.8
    journal = (tmp_path / vault_layout.journal(WEEK)).read_text(encoding="utf-8")
    assert "## Bilan de clôture\nVolume : 42 km." in journal
    assert "## Lecture du coach\nLecture." in journal
    assert "Intention." in (tmp_path / vault_layout.journal(UPCOMING)).read_text(encoding="utf-8")
    decisions = (tmp_path / vault_layout.DECISIONS).read_text(encoding="utf-8")
    assert decisions.index("## 2030-12-08 — Volume tenu") < decisions.index("## 2030-12-01")
    assert "| 2030-12-07 | x | suivie | y |" in (
        tmp_path / vault_layout.ADHERENCE).read_text(encoding="utf-8").splitlines()[-1]
    assert "nouveau" in (tmp_path / vault_layout.HOT_CACHE).read_text(encoding="utf-8")


def test_an_increase_is_predicted_and_challenged_before_the_plan(applied):
    refusals, store, _ = applied({**WEEKLY, "increase": {
        "statement": "La trace reste à la base.", "probability": 0.7, "due_on": "2030-12-15",
        "challenge": "Contre : trois jours après la course."}, "plan": {
        **WEEKLY["plan"], "patch": '{"sessions": [{"id": "w50-long"}]}'}})
    assert refusals == []
    staged = [(kind, payload.get("operation")) for kind, payload in store.submitted]
    first = staged.index(("prediction.upsert", "challenge"))
    assert staged[first - 1] == ("prediction.upsert", "create")
    assert first < staged.index(("plan.revise", None))
    created = store.submitted[first - 1][1]
    assert (created["prediction_key"], created["direction"]) == ("increase-2030-w50", "increase")


def test_the_engine_names_the_fields_each_change_touches(applied):
    def change(session_id):
        return {"session_id": session_id, "trigger": "request: plus tard", "context": "c",
                "rule": "règle", "restriction_rule": "", "restriction_fact": ""}
    plan = {**WEEKLY["plan"], "reason": "Décalée.", "evidence": ["request: plus tard"],
            "decision": {"by": "request", "rule": "", "alternatives": []},
            "patch": '{"sessions": [{"id": "w50-long", "date": "2030-12-14"}]}'}
    refusals, store, _ = applied({**WEEKLY, "plan": {**plan, "changes": [change("w50-long")]}})
    assert refusals == []
    revision = next(payload["revision"] for kind, payload in store.submitted
                    if kind == "plan.revise")
    assert revision["changes"][0]["fields"] == ["date"]
    refused, _, _ = applied({**WEEKLY, "plan": {**plan, "changes": [change("w50-ef")]}},
                            failing=[[], []])
    assert refused == ["plan: changes: w50-ef does not differ from the revision it amends"]


def test_a_capability_is_reevaluated_over_its_latest_row(applied):
    refusals, store, _ = applied(WEEKLY)
    assert refusals == []
    evaluated = next(payload for kind, payload in store.submitted
                     if kind == "capability.evaluate")
    assert {key: evaluated[key] for key in ("capability_number", "need", "scale", "score",
                                            "evaluated_on", "next_test")} == {
        "capability_number": 2, "need": "monter", "scale": 5, "score": 3,
        "evaluated_on": TODAY, "next_test": "SL vallonnée"}
    refused, _, _ = applied({**WEEKLY, "capabilities": [
        {"slug": "cap9", "score": 1, "status": "red", "next_test": ""}]}, failing=[[], []])
    assert refused == ["capabilities: cap9 unknown (expected: cap2-hills)"]


def test_every_refusal_is_said_at_once(applied):
    refusals, _, check = applied({
        **WEEKLY, "verdicts": [{"key": "k9", "outcome": "true", "reason": ""}],
        "probabilities": [], "facts": ["prediction --key k --outcome peut-être"],
        "hot_cache": [{"heading": "Absente", "body": "x"}],
    })
    joined = " ".join(refusals)
    for expected in ("k9 is not among the predictions to judge", "k1 has no verdict",
                     "long-run-w50-long has no probability", "fact-write prediction",
                     "no section « Absente »"):
        assert expected in joined
    assert check.review is None


def test_a_long_run_the_amendment_removes_writes_no_prediction(applied, monkeypatch):
    monkeypatch.setattr(plan_revision, "patched_revision",
                        lambda store, week, patch, existing, **kw: {
                            "revision": 2, "sessions": [{**LONG_RUN, "status": "cancelled"}]})
    refusals, store, _ = applied({**WEEKLY, "plan": {
        **WEEKLY["plan"], "patch": '{"sessions": [{"id": "w50-long"}]}'}})
    assert refusals == []
    kinds = [kind for kind, _ in store.submitted]
    assert "plan.revise" in kinds
    assert all(payload.get("operation") != "create" for _, payload in store.submitted)


def test_only_a_vault_failure_the_review_brought_is_refused(applied):
    refusals, _, _ = applied(WEEKLY, failing=[["liens : ancien"], ["liens : ancien", "nouveau"]])
    assert refusals == ["vault-check: nouveau"]


def test_an_output_outside_the_schema_is_refused_before_anything_is_written(applied):
    refusals, store, _ = applied({"send": True})
    assert any("missing" in refusal for refusal in refusals)
    assert store.submitted == []


def test_a_monthly_message_quotes_a_proof_of_the_bank_not_quoted_lately(applied):
    monthly = {"send": True, "text": "Mois tenu.", "capabilities": [], "facts": [], "decisions": [],
               "corrections": [], "proofs": [], "hot_cache": [], "quoted_proof": "2030-11-28"}
    frame = Frame(ProactiveKind.MONTHLY, "2030-11", "DOSSIER")
    assert applied(monthly, frame=frame)[0] == []
    assert "no proof dated 2030-10-01" in applied(
        {**monthly, "quoted_proof": "2030-10-01"}, frame=frame, failing=[[], []])[0][0]
    store = _Store()
    store.records = [{"outcome": "applied", "output": {"quoted_proof": "2030-11-28"},
                      "created_at": dt.datetime(2030, 11, 1, tzinfo=dt.UTC)}]
    assert "already quoted on 2030-11-01" in applied(
        monthly, frame=frame, store=store, failing=[[], []])[0][0]
