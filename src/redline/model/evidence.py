"""The evidence register: what supports each number of the engine's default declarations.

Every numeric value of the five default files (`rulebook`, `cycle_templates`,
`session_types`, `progression`, `strength`) and every rule of the default rulebook has a
claim here: its grade, where it stands against the published range, and the sources it
rests on. A source is declared once and cited by its id. The register belongs to the
engine: it grades the DEFAULT values, and an instance that declares another value gets
the grade only while that value stays inside the claim's published range
(`standing`); outside it, the value is the instance's own convention.

A claim is keyed by the document and the generic path of its values, the index of every
array replaced by `[]` (`cycle_templates:preparation[].taper_cut_pct`). `applies_to` narrows
it to the entries of the outermost array it names (their slug, level or distance); a
rule's claim is keyed `rulebook:rules[<id>]`.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from .errors import ConfigError
from .schema import Schema, SchemaError, field

PATH = Path(__file__).with_name("evidence.toml")

#: The documents the register grades, by the name a claim's key starts with.
DOCUMENTS = ("rulebook", "cycle_templates", "session_types", "progression", "strength")
#: The key of a rule's claim: `rulebook:rules[n3]`.
RULE_KEY = "rulebook:rules[{id}]"
#: What names an entry of an array of tables, in this order of preference.
ENTRY_NAMES = ("slug", "level", "distance_km", "role", "intent", "id", "name")

DOI = r"10\.\d{4,9}/\S+"
SOURCE_ID = r"[a-z][a-z0-9-]{2,60}"


class Grade(StrEnum):
    """How strongly the literature supports a value, from the strongest."""

    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    CONVENTION = "convention"


class Position(StrEnum):
    """Where a value stands against the range the literature publishes."""

    INSIDE = "inside"
    EDGE = "edge"
    OUTSIDE = "outside"
    NO_RANGE = "no_range"


class Design(StrEnum):
    META_ANALYSIS = "meta_analysis"
    SYSTEMATIC_REVIEW = "systematic_review"
    RCT = "rct"
    COHORT = "cohort"
    CROSS_SECTIONAL = "cross_sectional"
    MECHANISTIC = "mechanistic"
    NARRATIVE_REVIEW = "narrative_review"
    CONSENSUS = "consensus"
    BOOK = "book"


class Reading(StrEnum):
    """How much of a source was read when its claim was graded."""

    FULL_TEXT = "full_text"
    ABSTRACT = "abstract"


class RegisterError(ConfigError):
    """An unreadable or inconsistent evidence register."""


SCHEMA = Schema("evidence.toml", [
    field("source", list, item=field("source", dict, schema=Schema("[[source]]", [
        field("id", str, pattern=SOURCE_ID),
        field("cite", str, minimum=8, maximum=200,
              note="authors, year and journal, as the coach cites it"),
        field("doi", str, required=False, pattern=DOI),
        field("design", str, choices=[design.value for design in Design]),
        field("n", int, required=False, minimum=1),
        field("read", str, choices=[reading.value for reading in Reading]),
        field("checked_year", int, minimum=1900, maximum=2100,
              note="the year the source's grade and status were last checked"),
        field("superseded_by", str, required=False, pattern=SOURCE_ID),
    ]))),
    field("claim", list, item=field("claim", dict, schema=Schema("[[claim]]", [
        field("key", str, pattern=rf"(?:{'|'.join(DOCUMENTS)}):\S+"),
        field("applies_to", list, required=False, item=field("entry", str, minimum=1)),
        field("grade", str, choices=[grade.value for grade in Grade]),
        field("position", str, choices=[position.value for position in Position]),
        field("range", list, required=False, minimum=2, maximum=2,
              item=field("bound", float)),
        field("sources", list, required=False, item=field("source", str, pattern=SOURCE_ID)),
        field("contradicted_by", list, required=False,
              item=field("source", str, pattern=SOURCE_ID)),
        field("note", str, minimum=1, maximum=400),
    ]))),
])


@dataclass(frozen=True)
class Source:
    id: str
    cite: str
    design: Design
    read: Reading
    checked_year: int
    doi: str = ""
    n: int | None = None
    superseded_by: str = ""


@dataclass(frozen=True)
class Claim:
    key: str
    grade: Grade
    position: Position
    note: str
    applies_to: tuple[str, ...] = ()
    range: tuple[float, float] | None = None
    sources: tuple[str, ...] = ()
    contradicted_by: tuple[str, ...] = ()

    def covers(self, key: str, entry: str | None) -> bool:
        return self.key == key and (not self.applies_to or entry in self.applies_to)


@dataclass(frozen=True)
class Register:
    sources: dict[str, Source]
    claims: tuple[Claim, ...]

    def claim(self, key: str, entry: str | None = None) -> Claim | None:
        """The claim of a value; None when the register says nothing of it."""
        return next((claim for claim in self.claims if claim.covers(key, entry)), None)

    def matching(self, text: str) -> list[Claim]:
        """The claims whose key contains `text`."""
        return [claim for claim in self.claims if text in claim.key]


def _ids(items: list[str] | None) -> tuple[str, ...]:
    return tuple(items or ())


def parse(text: str, source: Path) -> Register:
    try:
        payload = SCHEMA.validate(tomllib.loads(text), str(source))
    except tomllib.TOMLDecodeError as exc:
        raise RegisterError(f"{source} unreadable: {exc}") from None
    except SchemaError as exc:
        raise RegisterError(str(exc)) from None
    sources = {}
    problems = []
    for entry in payload["source"]:
        if entry["id"] in sources:
            problems.append(f"duplicate source {entry['id']}")
        sources[entry["id"]] = Source(**{**entry, "design": Design(entry["design"]),
                                         "read": Reading(entry["read"])})
    claims = []
    for entry in payload["claim"]:
        bounds = entry.get("range")
        claim = Claim(key=entry["key"], grade=Grade(entry["grade"]),
                      position=Position(entry["position"]), note=entry["note"],
                      applies_to=_ids(entry.get("applies_to")),
                      range=(bounds[0], bounds[1]) if bounds else None,
                      sources=_ids(entry.get("sources")),
                      contradicted_by=_ids(entry.get("contradicted_by")))
        if unknown := [cited for cited in claim.sources + claim.contradicted_by
                       if cited not in sources]:
            problems.append(f"{claim.key}: unknown source {', '.join(unknown)}")
        if claim.range and claim.range[0] > claim.range[1]:
            problems.append(f"{claim.key}: range bounds reversed")
        if claim.grade is not Grade.CONVENTION and not claim.sources:
            problems.append(f"{claim.key}: a {claim.grade} claim cites no source")
        claims.append(claim)
    for found in sources.values():
        if found.superseded_by and found.superseded_by not in sources:
            problems.append(f"{found.id}: superseded by unknown source {found.superseded_by}")
    if problems:
        raise RegisterError("\n  - ".join([f"{source} :", *problems]))
    return Register(sources=sources, claims=tuple(claims))


@lru_cache(maxsize=1)
def load() -> Register:
    """The engine's register, read once."""
    return parse(PATH.read_text(encoding="utf-8"), PATH)


# ------------------------------------------------------------------ values of a document


@dataclass(frozen=True)
class Value:
    """A numeric value of a document: its generic path, the entry of the outermost array
    of tables it sits in (None outside one), and the value itself."""

    path: str
    entry: str | None
    value: Any


def numeric(value: object) -> bool:
    """A number, or a non-empty list of numbers (a band, a curve)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int | float):
        return True
    return isinstance(value, list) and bool(value) and all(numeric(item) for item in value)


def _entry_name(table: dict, index: int) -> str:
    for name in ENTRY_NAMES:
        if name in table and isinstance(table[name], str | int | float):
            return f"{table[name]:g}" if isinstance(table[name], float) else str(table[name])
    return str(index)


def values(document: dict) -> Iterator[Value]:
    """Every numeric value of a parsed document, in the order of the file."""
    yield from _walk(document, "", None)


def _walk(node: dict, prefix: str, entry: str | None) -> Iterator[Value]:
    for key, item in node.items():
        path = f"{prefix}.{key}" if prefix else key
        if numeric(item):
            yield Value(path, entry, item)
        elif isinstance(item, dict):
            yield from _walk(item, path, entry)
        elif isinstance(item, list) and item and all(isinstance(row, dict) for row in item):
            for index, row in enumerate(item):
                yield from _walk(row, f"{path}[]",
                                 entry if entry is not None else _entry_name(row, index))


def keyed(document_name: str, document: dict) -> Iterator[tuple[str, Value]]:
    """The register key of each numeric value of a document."""
    for found in values(document):
        yield f"{document_name}:{found.path}", found


# ------------------------------------------------------------------ an instance's values


def _numbers(value: Any) -> Iterator[float]:
    if isinstance(value, list):
        for item in value:
            yield from _numbers(item)
    else:
        yield float(value)


def standing(claim: Claim, value: Any, default: Any) -> Grade:
    """The grade a declared value inherits from the claim on the engine's default.

    The default value carries the claim's grade. Another value keeps it while every one of
    its numbers lies inside the claim's published range; without a range, or outside it,
    the value is a convention: the literature that graded the default does not cover it.
    """
    if value == default:
        return claim.grade
    if claim.range is None:
        return Grade.CONVENTION
    low, high = claim.range
    if all(low <= number <= high for number in _numbers(value)):
        return claim.grade
    return Grade.CONVENTION
