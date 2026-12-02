"""The typed output of a review: strict for both providers, parsed once, every problem
said at once so that one correction can fix them all."""

from __future__ import annotations

import json

import pytest

from redline.model import review
from redline.model.schema import SchemaError
from redline.model.vocabulary import ProactiveKind

NO_PLAN = {"patch": "", "reason": "", "evidence": [], "changes": [],
           "decision": {"by": "judgment", "rule": "", "alternatives": []}}
NO_INCREASE = {"statement": "", "probability": 0.5, "due_on": "", "challenge": ""}
WEEKLY = {
    "send": True, "text": "Semaine tenue.", "verdicts": [], "probabilities": [],
    "plan": NO_PLAN, "increase": NO_INCREASE, "capabilities": [], "facts": [], "reading": "", "opening": "", "decisions": [],
    "corrections": [], "proofs": [], "adherence": [], "hot_cache": [],
}


def _strict(schema: dict) -> None:
    if schema.get("type") == "object":
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])
        for child in schema["properties"].values():
            _strict(child)
    if schema.get("type") == "array":
        _strict(schema["items"])


@pytest.mark.parametrize("kind", list(review.KIND_FIELDS))
def test_every_field_is_required_and_nothing_else_is_allowed(kind):
    _strict(review.schema(kind))


def test_a_full_weekly_output_is_typed():
    found = review.parse(ProactiveKind.WEEKLY, {
        **WEEKLY,
        "verdicts": [{"key": "k1", "outcome": "false", "reason": "optimistic"}],
        "probabilities": [{"key": "long-run-x", "probability": 0.7}],
        "plan": {**NO_PLAN, "patch": json.dumps({"sessions": [{"id": "s1", "note": "à jeun"}]}),
                 "reason": "Séance à jeun demandée.", "evidence": ["request: à jeun"],
                 "changes": [{"session_id": "s1", "fields": ["title"], "trigger": "request: à jeun",
                              "context": "c", "rule": "r", "restriction_rule": "",
                              "restriction_fact": ""}],
                 "decision": {"by": "request", "rule": "", "alternatives": []}},
        "capabilities": [{"slug": "cap1", "score": 3, "status": "amber", "next_test": "SL"}],
        "decisions": [{"title": "Volume tenu", "body": "Propriétaire : le coach."}],
        "proofs": [["2030-12-01", "a | b", "c"]],
    })
    assert found.verdicts == (review.Verdict("k1", "false", "optimistic"),)
    assert found.plan == {
        "sessions": [{"id": "s1", "note": "à jeun"}], "reason": "Séance à jeun demandée.",
        "evidence": ["request: à jeun"],
        "changes": [{"session_id": "s1", "fields": ["title"], "trigger": "request: à jeun",
                     "context": "c", "rule": "r"}],
        "decision": {"by": "request", "alternatives": []}}
    assert found.capabilities == (review.Capability("cap1", 3, "amber", "SL"),)
    assert found.proofs == (review.Row(("2030-12-01", "a / b", "c")),)


def test_an_empty_plan_leaves_the_week_to_the_engine():
    assert review.parse(ProactiveKind.WEEKLY, json.dumps(WEEKLY)).plan is None


def test_every_problem_is_said_at_once():
    with pytest.raises(SchemaError) as caught:
        review.parse(ProactiveKind.WEEKLY, {
            **WEEKLY, "text": "", "plan": {**NO_PLAN, "patch": "{pas du json"},
            "verdicts": [{"key": "k1", "outcome": "true", "reason": "instrument"}],
            "probabilities": [{"key": "k2", "probability": 1}],
            "quoted_proof": "2030-12-01",
        })
    problems = " ".join(caught.value.problems)
    for expected in ("plan.patch: unreadable JSON", "reason 'instrument' does not go with true",
                     "probabilities[1]", "quoted_proof: not part of a weekly review",
                     "text: empty although send is true"):
        assert expected in problems


def test_the_own_fields_of_a_revision_stay_out_of_the_patch_text():
    with pytest.raises(SchemaError, match=r"plan\.patch: decision go in their own fields"):
        review.parse(ProactiveKind.WEEKLY, {**WEEKLY, "plan": {
            **NO_PLAN, "patch": json.dumps({"decision": {"by": "rule"}, "sessions": []})}})


def test_an_increase_comes_with_its_due_date_and_its_challenge():
    increase = {"statement": "La trace reste à la base.", "probability": 0.7,
                "due_on": "2030-12-15", "challenge": "Contre : la course date de trois jours."}
    found = review.parse(ProactiveKind.WEEKLY, {**WEEKLY, "increase": increase})
    assert found.increase == review.Increase("La trace reste à la base.", 0.7, "2030-12-15",
                                             "Contre : la course date de trois jours.")
    assert review.parse(ProactiveKind.WEEKLY, WEEKLY).increase is None
    with pytest.raises(SchemaError, match="a challenge expected"):
        review.parse(ProactiveKind.WEEKLY, {**WEEKLY, "increase": {**increase, "challenge": ""}})


def test_the_engine_never_decides_a_review_amendment():
    plan = review.schema(ProactiveKind.WEEKLY)["properties"]["plan"]
    assert "engine" not in plan["properties"]["decision"]["properties"]["by"]["enum"]


def test_a_missing_field_is_named():
    partial = {key: value for key, value in WEEKLY.items() if key != "opening"}
    with pytest.raises(SchemaError, match="opening: missing"):
        review.parse(ProactiveKind.WEEKLY, partial)
