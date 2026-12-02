"""The typed output of a review: what the model decides, parsed once at the boundary.

A weekly or monthly review is one model call that returns one object. The engine
computed everything that follows from a rule before the call (`redline.analysis.review_frame`)
and applies everything after it (`redline.service.review`): the model only judges.
Every field is required in the schema, so both providers' strict structured outputs
accept it; an empty string, an empty list or an empty plan patch says "nothing to add".
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from redline.model import formats
from redline.model import predictions as prediction_model
from redline.model.schema import SchemaError
from redline.model.vocabulary import CapabilityStatus, Decider, ProactiveKind
from redline.model.weekly_plan import CHANGE_FIELDS

#: The outcomes a verdict may give a prediction, as `fact-write prediction --outcome`
#: takes them.
OUTCOMES = ("true", "false", "void")


@dataclass(frozen=True)
class Verdict:
    """The model's verdict on a due prediction the engine could not settle."""

    key: str
    outcome: str
    reason: str = ""


@dataclass(frozen=True)
class Probability:
    """The probability the model gives a prediction the engine prepared."""

    key: str
    probability: float


@dataclass(frozen=True)
class Increase:
    """The prediction a load increase is written against, and the best case against it."""

    statement: str
    probability: float
    due_on: str
    challenge: str


@dataclass(frozen=True)
class Capability:
    """A capability re-evaluated today; the engine carries its number, need and scale."""

    slug: str
    score: int
    status: str
    next_test: str = ""


@dataclass(frozen=True)
class Entry:
    """A dated entry of a journal note kept newest first (decisions, corrections)."""

    title: str
    body: str


@dataclass(frozen=True)
class Row:
    """A row added to the table of a note (mental bank, adherence)."""

    cells: tuple[str, ...]


@dataclass(frozen=True)
class Section:
    """The new body of an existing section of the hot cache, named by its heading."""

    heading: str
    body: str


@dataclass(frozen=True)
class Review:
    send: bool
    text: str
    verdicts: tuple[Verdict, ...] = ()
    probabilities: tuple[Probability, ...] = ()
    #: The plan amendment as `week-plan revise --patch` takes it, its own fields
    #: included; None leaves the week as the engine wrote it.
    plan: dict | None = None
    #: Required by the engine when the plan raises the load of the closing week.
    increase: Increase | None = None
    capabilities: tuple[Capability, ...] = ()
    #: Other writes, one `fact-write` command line each, as `fact-write batch` takes them.
    facts: tuple[str, ...] = ()
    #: The coach's reading of the closing week, for its journal.
    reading: str = ""
    #: The intention the next week opens with, for its journal.
    opening: str = ""
    decisions: tuple[Entry, ...] = ()
    corrections: tuple[Entry, ...] = ()
    proofs: tuple[Row, ...] = ()
    adherence: tuple[Row, ...] = ()
    hot_cache: tuple[Section, ...] = ()
    #: The date cell of the mental-bank proof the message quotes, so that the next
    #: reviews do not quote it again within the window.
    quoted_proof: str = ""
    raw: dict[str, Any] = field(default_factory=dict, compare=False)


def _object(properties: dict[str, dict]) -> dict:
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}
_ENTRIES = {"type": "array", "items": _object({"title": _TEXT, "body": _TEXT})}
_ROWS = {"type": "array", "items": _TEXTS}

#: The fields a plan revision states about itself (`weekly_plan.OWN_FIELDS`) that the
#: review types, so that their shape is the schema's and not the prompt's.
PLAN_OWN = ("reason", "evidence", "changes", "decision")
_PLAN = _object({
    "patch": _TEXT,
    "reason": _TEXT,
    "evidence": _TEXTS,
    "changes": {"type": "array", "items": _object({
        "session_id": _TEXT,
        "fields": {"type": "array", "items": {"type": "string", "enum": list(CHANGE_FIELDS)}},
        "trigger": _TEXT, "context": _TEXT, "rule": _TEXT,
        "restriction_rule": _TEXT, "restriction_fact": _TEXT})},
    "decision": _object({
        "by": {"type": "string", "enum": [by.value for by in Decider if by != Decider.ENGINE]},
        "rule": _TEXT,
        "alternatives": {"type": "array", "items": _object(
            {"option": _TEXT, "rejected_because": _TEXT})}}),
})


@dataclass(frozen=True)
class _Field:
    schema: dict
    read: Callable[[Any, str, list[str]], Any]


def _text(value: Any, name: str, problems: list[str]) -> str:
    if not isinstance(value, str):
        problems.append(f"{name}: text expected")
        return ""
    return value.strip()


def _texts(value: Any, name: str, problems: list[str]) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        problems.append(f"{name}: list of texts expected")
        return ()
    return tuple(item.strip() for item in value if item.strip())


def _items(value: Any, name: str, problems: list[str]) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        problems.append(f"{name}: list of objects expected")
        return []
    return value


def _verdicts(value: Any, name: str, problems: list[str]) -> tuple[Verdict, ...]:
    found = []
    for number, item in enumerate(_items(value, name, problems), 1):
        key, outcome = item.get("key"), item.get("outcome")
        reason = item.get("reason") or ""
        allowed = {"false": prediction_model.REFUTED_REASONS,
                   "void": prediction_model.VOID_REASONS}.get(str(outcome), ())
        if not isinstance(key, str) or not key or outcome not in OUTCOMES:
            problems.append(f"{name}[{number}]: a key and an outcome among "
                            f"{', '.join(OUTCOMES)} expected")
        elif reason and reason not in allowed:
            problems.append(f"{name}[{number}] {key}: reason {reason!r} does not go with "
                            f"{outcome}" + (f" ({', '.join(allowed)})" if allowed else ""))
        else:
            found.append(Verdict(key, outcome, reason))
    return tuple(found)


def _probabilities(value: Any, name: str, problems: list[str]) -> tuple[Probability, ...]:
    found = []
    for number, item in enumerate(_items(value, name, problems), 1):
        key, probability = item.get("key"), item.get("probability")
        if (not isinstance(key, str) or isinstance(probability, bool)
                or not isinstance(probability, int | float) or not 0 < probability < 1):
            problems.append(f"{name}[{number}]: a key and a probability between 0 and 1 "
                            "excluded expected")
        else:
            found.append(Probability(key, float(probability)))
    return tuple(found)


def _plan(value: Any, name: str, problems: list[str]) -> dict | None:
    """The patch `week-plan revise --patch` takes: the sessions and week fields from the
    model's JSON text, its own fields (reason, evidence, changes, decision) typed."""
    if not isinstance(value, dict):
        problems.append(f"{name}: an object expected")
        return None
    text = _text(value.get("patch"), f"{name}.patch", problems)
    if not text:
        return None
    try:
        patch = json.loads(text)
    except json.JSONDecodeError as exc:
        problems.append(f"{name}.patch: unreadable JSON ({exc})")
        return None
    if not isinstance(patch, dict):
        problems.append(f"{name}.patch: a JSON object expected")
        return None
    own = sorted(set(patch) & set(PLAN_OWN))
    if own:
        problems.append(f"{name}.patch: {', '.join(own)} go in their own fields of {name}")
        return None
    found = value.get("decision")
    decision: dict = found if isinstance(found, dict) else {}
    rule = _text(decision.get("rule"), f"{name}.decision.rule", problems)
    changes = []
    for item in _items(value.get("changes"), f"{name}.changes", problems):
        change = {key: item.get(key) for key in ("session_id", "fields", "trigger", "context",
                                                 "rule")}
        restriction = {"rule": item.get("restriction_rule"), "fact": item.get("restriction_fact")}
        if any(restriction.values()):
            change["restriction"] = restriction
        changes.append(change)
    return {**patch, "reason": _text(value.get("reason"), f"{name}.reason", problems),
            "evidence": list(_texts(value.get("evidence"), f"{name}.evidence", problems)),
            "changes": changes,
            "decision": {"by": decision.get("by"), **({"rule": rule} if rule else {}),
                         "alternatives": _items(decision.get("alternatives"),
                                                f"{name}.decision.alternatives", problems)}}


def _increase(value: Any, name: str, problems: list[str]) -> Increase | None:
    if not isinstance(value, dict):
        problems.append(f"{name}: an object expected")
        return None
    statement = _text(value.get("statement"), f"{name}.statement", problems)
    if not statement:
        return None
    probability, due_on = value.get("probability"), value.get("due_on")
    challenge = _text(value.get("challenge"), f"{name}.challenge", problems)
    if (isinstance(probability, bool) or not isinstance(probability, int | float)
            or not 0 < probability < 1 or not isinstance(due_on, str)
            or not re.fullmatch(formats.DATE, due_on) or not challenge):
        problems.append(f"{name}: a probability between 0 and 1 excluded, a due date "
                        "(YYYY-MM-DD) and a challenge expected with the statement")
        return None
    return Increase(statement, float(probability), due_on, challenge)


def _capabilities(value: Any, name: str, problems: list[str]) -> tuple[Capability, ...]:
    found = []
    for number, item in enumerate(_items(value, name, problems), 1):
        slug, score, status = item.get("slug"), item.get("score"), item.get("status")
        next_test = item.get("next_test")
        if (not isinstance(slug, str) or not slug or type(score) is not int
                or status not in tuple(CapabilityStatus) or not isinstance(next_test, str)):
            problems.append(f"{name}[{number}]: a slug, an integer score, a status among "
                            f"{', '.join(CapabilityStatus)} and a next test expected")
        else:
            found.append(Capability(slug, score, status, next_test.strip()))
    return tuple(found)


def _entries(value: Any, name: str, problems: list[str]) -> tuple[Entry, ...]:
    found = []
    for number, item in enumerate(_items(value, name, problems), 1):
        title, body = item.get("title"), item.get("body")
        if not isinstance(title, str) or not title.strip() or not isinstance(body, str):
            problems.append(f"{name}[{number}]: a title and a body expected")
        elif "\n" in title.strip():
            problems.append(f"{name}[{number}]: a title holds on one line")
        else:
            found.append(Entry(title.strip(), body.strip()))
    return tuple(found)


def _rows(value: Any, name: str, problems: list[str]) -> tuple[Row, ...]:
    if not isinstance(value, list):
        problems.append(f"{name}: list of rows expected")
        return ()
    found = []
    for number, row in enumerate(value, 1):
        if (not isinstance(row, list) or not row
                or not all(isinstance(cell, str) and "\n" not in cell for cell in row)):
            problems.append(f"{name}[{number}]: a row is a list of one-line texts")
        else:
            found.append(Row(tuple(cell.strip().replace("|", "/") for cell in row)))
    return tuple(found)


def _hot_cache(value: Any, name: str, problems: list[str]) -> tuple[Section, ...]:
    found = []
    for number, item in enumerate(_items(value, name, problems), 1):
        heading, body = item.get("heading"), item.get("body")
        if not isinstance(heading, str) or not heading.strip() or not isinstance(body, str):
            problems.append(f"{name}[{number}]: a section names its heading and gives its body")
        else:
            found.append(Section(heading.strip(), body.strip()))
    return tuple(found)


def _send(value: Any, name: str, problems: list[str]) -> bool:
    if type(value) is not bool:
        problems.append(f"{name}: true or false expected")
        return False
    return value


FIELDS: dict[str, _Field] = {
    "send": _Field({"type": "boolean"}, _send),
    "text": _Field(_TEXT, _text),
    "verdicts": _Field({"type": "array", "items": _object(
        {"key": _TEXT, "outcome": {"type": "string", "enum": list(OUTCOMES)},
         "reason": _TEXT})}, _verdicts),
    "probabilities": _Field({"type": "array", "items": _object(
        {"key": _TEXT, "probability": {"type": "number"}})}, _probabilities),
    "plan": _Field(_PLAN, _plan),
    "increase": _Field(_object({"statement": _TEXT, "probability": {"type": "number"},
                                "due_on": _TEXT, "challenge": _TEXT}), _increase),
    "capabilities": _Field({"type": "array", "items": _object(
        {"slug": _TEXT, "score": {"type": "integer"},
         "status": {"type": "string", "enum": list(CapabilityStatus)},
         "next_test": _TEXT})}, _capabilities),
    "facts": _Field(_TEXTS, _texts),
    "reading": _Field(_TEXT, _text),
    "opening": _Field(_TEXT, _text),
    "decisions": _Field(_ENTRIES, _entries),
    "corrections": _Field(_ENTRIES, _entries),
    "proofs": _Field(_ROWS, _rows),
    "adherence": _Field(_ROWS, _rows),
    "hot_cache": _Field({"type": "array", "items": _object(
        {"heading": _TEXT, "body": _TEXT})}, _hot_cache),
    "quoted_proof": _Field(_TEXT, _text),
}


#: What each review returns. A field absent from a kind keeps its empty default.
KIND_FIELDS: dict[str, tuple[str, ...]] = {
    ProactiveKind.WEEKLY: ("send", "text", "verdicts", "probabilities", "plan", "increase",
                           "capabilities", "facts", "reading", "opening", "decisions",
                           "corrections", "proofs", "adherence", "hot_cache"),
    ProactiveKind.MONTHLY: ("send", "text", "capabilities", "facts", "decisions", "corrections",
                            "proofs", "hot_cache", "quoted_proof"),
}


def schema(kind: str) -> dict:
    """The JSON schema the model's output follows for a review of `kind`."""
    return _object({name: FIELDS[name].schema for name in KIND_FIELDS[kind]})


def parse(kind: str, raw: object) -> Review:
    """The review of `kind` the model returned, or SchemaError with every problem."""
    data = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(data, dict):
        raise SchemaError(["review: a JSON object expected"])
    expected = KIND_FIELDS[kind]
    problems = [f"{name}: missing" for name in expected if name not in data]
    problems += [f"{name}: not part of a {kind} review" for name in data
                 if name not in expected]
    values = {name: FIELDS[name].read(data[name], name, problems)
              for name in expected if name in data}
    if values.get("send") and not values.get("text"):
        problems.append("text: empty although send is true")
    if problems:
        raise SchemaError(problems)
    return Review(**values, raw=data)
