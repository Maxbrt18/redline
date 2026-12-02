"""The few edits a review makes to the vault's Markdown notes, as pure text functions.

A note keeps its own shape: a table gains a row where its dates keep their order, a
journal of entries gains one under its title, newest first, and a section is found by its
`## ` heading. Generated blocks (`<!-- X_START -->`) are never touched: a section body
stops at the first one.
"""

from __future__ import annotations

import re

from redline.model.errors import InputError

SECTION = "## "
SEPARATOR = re.compile(r"^\|(\s*:?-{3,}:?\s*\|)+\s*$")
BLOCK = re.compile(r"^<!-- [A-Z_]+_START -->$")
DATE = re.compile(r"\d{4}-\d{2}(-\d{2})?")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table(lines: list[str]) -> tuple[int, int] | None:
    """The first and last data line of the note's first table, or None."""
    for number, line in enumerate(lines[1:], 1):
        if SEPARATOR.match(line.strip()) and lines[number - 1].lstrip().startswith("|"):
            end = number
            while end + 1 < len(lines) and lines[end + 1].lstrip().startswith("|"):
                end += 1
            return number + 1, end
    return None


def table_rows(text: str) -> list[list[str]]:
    """The data rows of the note's first table."""
    lines = text.splitlines()
    found = _table(lines)
    return [] if found is None else [_cells(line) for line in lines[found[0]:found[1] + 1]]


def insert_row(text: str, cells: tuple[str, ...]) -> str:
    """`text` with a row added to its first table, where its leading date keeps the
    table's order (newest first or oldest first); at the end without a date to compare."""
    lines = text.splitlines()
    found = _table(lines)
    if found is None:
        raise InputError("no table in the note to add a row to")
    first, last = found
    width = len(_cells(lines[first - 2]))
    if len(cells) != width:
        raise InputError(f"a row of this table has {width} cells, not {len(cells)}")
    row = "| " + " | ".join(cells) + " |"
    dates = [match.group(0) for line in lines[first:last + 1]
             if (match := DATE.match(_cells(line)[0]))]
    position = last + 1
    new = DATE.match(cells[0])
    if new and len(dates) >= 2 and dates[0] > dates[-1]:
        position = next((number for number in range(first, last + 1)
                         if (match := DATE.match(_cells(lines[number])[0]))
                         and match.group(0) <= new.group(0)), last + 1)
    elif new and dates:
        position = next((number for number in range(first, last + 1)
                         if (match := DATE.match(_cells(lines[number])[0]))
                         and match.group(0) > new.group(0)), last + 1)
    lines.insert(position, row)
    return "\n".join(lines) + "\n"


def entry_titles(text: str, limit: int) -> list[str]:
    """The headings of the note's first `limit` entries."""
    return [line[len(SECTION):].strip() for line in text.splitlines()
            if line.startswith(SECTION)][:limit]


def add_entry(text: str, heading: str, body: str) -> str:
    """`text` with an entry `## heading` above its first entry, newest first."""
    lines = text.splitlines()
    position = next((number for number, line in enumerate(lines)
                     if line.startswith(SECTION)), len(lines))
    entry = [SECTION + heading, "", *body.splitlines(), ""]
    return "\n".join([*lines[:position], *entry, *lines[position:]]).rstrip("\n") + "\n"


def _section(lines: list[str], heading: str) -> tuple[int, int] | None:
    """The heading line of `## heading` and the end of its body, or None."""
    start = next((number for number, line in enumerate(lines)
                  if line.strip() == SECTION + heading), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines) and not lines[end].startswith(("# ", SECTION)) \
            and not BLOCK.match(lines[end].strip()):
        end += 1
    return start, end


def replace_section(text: str, heading: str, body: str) -> str:
    """`text` with the body of its section `## heading` replaced; the section must exist."""
    lines = text.splitlines()
    found = _section(lines, heading)
    if found is None:
        raise InputError(f"no section « {heading} » in the note")
    start, end = found
    return "\n".join([*lines[:start + 1], *body.splitlines(), "", *lines[end:]]
                     ).rstrip("\n") + "\n"


def set_section(text: str, heading: str, body: str) -> str:
    """`text` with its section `## heading` holding `body`, added at the end if absent."""
    if _section(text.splitlines(), heading) is not None:
        return replace_section(text, heading, body)
    return text.rstrip("\n") + f"\n\n{SECTION}{heading}\n{body.strip()}\n"
