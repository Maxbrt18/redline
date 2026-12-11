"""The `redline evidence` command: what supports a number or a rule of the engine, its
grade, its sources, and the value in force with the grade it keeps."""

from __future__ import annotations

import tomllib
from collections import defaultdict
from pathlib import Path
from typing import Any

from redline.cli import _args
from redline.coach.fr import evidence as text
from redline.model import (
    cycle_templates,
    entrypoint,
    evidence,
    paths,
    program,
    progression,
    rulebook,
    session_types,
)

#: Beyond this many claims, the command lists their keys only.
MAX_SHOWN = 8

DEFAULTS = {"rulebook": rulebook.DEFAULT, "cycle_templates": cycle_templates.DEFAULT,
            "session_types": session_types.DEFAULT, "progression": progression.DEFAULT,
            "strength": program.DEFAULT}


def in_force(document: str, vault: Path) -> Path:
    """The file the instance applies for a document: its own, else the engine's."""
    own = {"rulebook": rulebook.location(vault), "strength": program.location(vault),
           "cycle_templates": vault / cycle_templates.INSTANCE_NAME,
           "session_types": vault / session_types.INSTANCE_NAME}.get(document)
    return own if own is not None and own.is_file() else DEFAULTS[document]


Values = dict[tuple[str, str | None], list[Any]]


def _values(path: Path, document: str) -> Values:
    found: Values = defaultdict(list)
    for key, value in evidence.keyed(document, tomllib.loads(path.read_text("utf-8"))):
        found[key, value.entry].append(value.value)
    return found


def _said(value: Any) -> str:
    items = value if isinstance(value, list) else [value]
    shown = ", ".join(f"{item:g}" if isinstance(item, float) else str(item) for item in items)
    return shown.replace(".", ",") if len(items) == 1 else f"[{shown.replace('.', ',')}]"


def _in_force(claim: evidence.Claim, current: Values, default: Values) -> str:
    shown = []
    for (key, entry), values in current.items():
        if not claim.covers(key, entry):
            continue
        value = values[0] if len(values) == 1 else values
        reference = default.get((key, entry), [None])
        reference = reference[0] if len(reference) == 1 else reference
        standing = evidence.standing(claim, value, reference)
        said = (text.VALUE.format(value=_said(value)) if standing is claim.grade
                else text.VALUE_STANDING.format(value=_said(value),
                                                standing=text.INSTANCE_CONVENTION))
        shown.append(text.ENTRY_VALUE.format(entry=entry, value=said) if entry else said)
    return text.IN_FORCE.format(values=" ; ".join(shown)) if shown else ""


def _sources(register: evidence.Register, ids: tuple[str, ...]) -> str:
    sources = [register.sources[source] for source in ids]
    return " ; ".join(text.SOURCE.format(
        cite=source.cite, doi=text.DOI.format(doi=source.doi) if source.doi else "",
        reading=text.READINGS[source.read]) for source in sources)


def describe(register: evidence.Register, claim: evidence.Claim, vault: Path) -> list[str]:
    lines = [text.CLAIM.format(
        key=claim.key,
        entries=text.ENTRIES.format(entries=", ".join(claim.applies_to))
        if claim.applies_to else "",
        grade=text.GRADES[claim.grade], position=text.POSITIONS[claim.position],
        range=text.RANGE.format(low=_said(claim.range[0]), high=_said(claim.range[1]))
        if claim.range else "")]
    document = claim.key.split(":", 1)[0]
    current = in_force(document, vault)
    if not claim.key.startswith(evidence.RULE_KEY.split("[", 1)[0]) and (
            line := _in_force(claim, _values(current, document),
                              _values(DEFAULTS[document], document))):
        lines.append(line)
    if claim.sources:
        lines.append(text.SOURCES.format(sources=_sources(register, claim.sources)))
    if claim.contradicted_by:
        lines.append(text.AGAINST.format(sources=_sources(register, claim.contradicted_by)))
    lines.append(text.NOTE.format(note=claim.note))
    return lines


def main() -> int:
    parser = _args.Parser(description=__doc__)
    parser.add_argument("--key", required=True,
                        help="part of a register key: taper_cut_pct, carbs_cap, rules[n3]")
    args = parser.parse_args()
    if not 2 <= len(args.key.strip()) <= 120:
        parser.error("a key of 2 to 120 characters expected")
    register = evidence.load()
    found = register.matching(args.key.strip())
    if not found:
        print(text.NOTHING.format(key=args.key))
        return 0
    if len(found) > MAX_SHOWN:
        print(text.TOO_MANY.format(count=len(found), key=args.key))
        print("\n".join(sorted({claim.key for claim in found})))
        return 0
    vault = paths.vault_root()
    print("\n".join(line for claim in found for line in describe(register, claim, vault)))
    return 0


if __name__ == "__main__":
    entrypoint.run(main)
