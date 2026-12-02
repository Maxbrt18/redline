"""Locate relevant corpus notes; the note must still be read before citing it."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from redline.coach.fr import knowledge_search as text
from redline.model import paths, vault_layout
from redline.model.errors import InputError

STOP = text.STOPWORDS


class SearchHit(TypedDict):
    path: str
    line: int
    score: int
    excerpt: str
    heading: str


def words(value: str) -> set[str]:
    ascii_text = unicodedata.normalize("NFKD", value.lower())
    ascii_text = "".join(char for char in ascii_text if not unicodedata.combining(char))
    return {word for word in re.findall(r"[a-z0-9]{3,}", ascii_text) if word not in STOP}


def search(query: str, limit: int = 6, *, root: Path | None = None) -> list[SearchHit]:
    root = root or paths.vault_root()
    terms = words(query)
    if not terms:
        return []
    results: list[SearchHit] = []
    for folder in (vault_layout.CONCEPTS, vault_layout.EPISODES):
        for path in (root / folder).glob("*.md"):
            lines = path.read_text(encoding="utf-8").splitlines()
            heading_lines = [line for line in lines[:20]
                             if line.startswith(("# ", "aliases:", "title:"))]
            title = " ".join(heading_lines) + " " + path.stem
            heading = " ".join(heading_lines)
            heading_matches = len(terms & words(title))
            matches = [(number, line) for number, line in enumerate(lines, 1)
                       if terms & words(line)]
            if not matches:
                continue
            coverage = len(set().union(*(terms & words(line) for _, line in matches)))
            best_passage = max(len(terms & words(line)) for _, line in matches)
            # A long note spreading the words over 500 lines must not beat a note that
            # keeps them together in the same passage.
            best_lines = [line for _, line in matches
                          if len(terms & words(line)) == best_passage]
            # A very long paragraph can contain every word by chance. Density breaks the
            # tie on these false positives without ousting the long note.
            density_penalty = min(len(words(line)) // 8 for line in best_lines)
            score = best_passage * 16 + coverage * 3 + heading_matches * 8
            score -= min(density_penalty, 12)
            # A concept note opens the reading; episodes give the detailed evidence
            # when the synthesis leaves an uncertainty.
            score += 4 if folder == vault_layout.CONCEPTS else 0
            line_number, excerpt = max(
                matches, key=lambda item: (len(terms & words(item[1])),
                                           -len(words(item[1])), item[0] <= 20, -item[0]))
            results.append({"path": str(path.relative_to(root)), "line": line_number,
                            "score": score, "excerpt": excerpt[:280],
                            "heading": heading[:180]})
    return sorted(results, key=lambda row: (-row["score"], row["path"]))[:limit]


HEADING = re.compile(r"(#{1,6}) +\S")
FENCE = ("```", "~~~")


@dataclass(frozen=True)
class Section:
    """A part of a note, from one of its headings to the next one of any level."""

    path: str
    heading: str
    level: int
    start: int
    lines: tuple[str, ...]

    @property
    def end(self) -> int:
        return self.start + len(self.lines) - 1


class SectionHit(TypedDict):
    path: str
    line: int
    heading: str
    score: int
    excerpt: str


def sections(path: str, text: str) -> list[Section]:
    """`text` cut at its Markdown headings; front matter and fenced code are no heading.

    The lines before the first heading form a section of level 0 named after the note.
    """
    lines = text.splitlines()
    body = 0
    if lines and lines[0].strip() == "---":
        closing = next((number for number, line in enumerate(lines[1:], 1)
                        if line.strip() == "---"), None)
        body = closing + 1 if closing is not None else 0
    found: list[Section] = []
    heading, level, start, fenced = Path(path).stem, 0, body, False
    for number in range(body, len(lines)):
        line = lines[number]
        if line.lstrip().startswith(FENCE):
            fenced = not fenced
        match = None if fenced else HEADING.match(line)
        if match and number > start:
            found.append(Section(path, heading, level, start + 1,
                                 tuple(lines[start:number])))
        if match:
            heading, level, start = line[match.end(1):].strip(), len(match.group(1)), number
    if start < len(lines):
        found.append(Section(path, heading, level, start + 1, tuple(lines[start:])))
    return [section for section in found if any(line.strip() for line in section.lines)]


def with_subsections(found: list[Section], index: int) -> Section:
    """Section `index` of a note together with the deeper sections that follow it."""
    section = found[index]
    lines = list(section.lines)
    for following in found[index + 1:]:
        if not section.level or following.level <= section.level:
            break
        gap = following.start - (section.start + len(lines))
        lines.extend([""] * gap + list(following.lines))
    return Section(section.path, section.heading, section.level, section.start,
                   tuple(lines))


def notes(names: list[str], root: Path) -> list[Path]:
    """The vault notes `names` designate: a note, or every note under a folder."""
    vault = root.resolve()
    found: list[Path] = []
    for name in names:
        target = (vault / name).resolve()
        if not target.is_relative_to(vault) or not target.exists():
            raise InputError(f"--note {name}: no such note in the vault")
        if target.is_dir():
            found.extend(sorted(target.rglob("*.md")))
        elif target.suffix == ".md":
            found.append(target)
        else:
            raise InputError(f"--note {name}: a Markdown note or a folder expected")
    return list(dict.fromkeys(found))


def search_sections(query: str, names: list[str] | None = None, limit: int = 6, *,
                    root: Path | None = None) -> list[tuple[SectionHit, Section]]:
    """The sections of `names` (the corpus otherwise) that speak of `query`, best first,
    each given with its subsections for reading.

    A section is ranked on its heading first, then on its densest line, then on how many
    of the query's words it holds.
    """
    root = root or paths.vault_root()
    files = (notes(names, root) if names else
             [path for folder in (vault_layout.CONCEPTS, vault_layout.EPISODES)
              for path in sorted((root / folder).glob("*.md"))])
    terms = words(query)
    if not terms:
        return []
    ranked: list[tuple[SectionHit, Section]] = []
    for file in files:
        relative = str(file.resolve().relative_to(root.resolve()))
        found = sections(relative, file.read_text(encoding="utf-8"))
        for index, section in enumerate(found):
            per_line = [(len(terms & words(line)), number)
                        for number, line in enumerate(section.lines, section.start)]
            best, line = max(per_line, key=lambda item: (item[0], -item[1]))
            heading = len(terms & words(section.heading))
            if not best and not heading:
                continue
            coverage = len(terms & words(" ".join((*section.lines, section.heading))))
            excerpt = section.lines[line - section.start] if best else section.lines[0]
            ranked.append(({"path": relative, "line": line if best else section.start,
                            "heading": section.heading[:120],
                            "score": heading * 10 + best * 6 + coverage * 3,
                            "excerpt": excerpt.strip()[:280]},
                           with_subsections(found, index)))
    ranked.sort(key=lambda item: (-item[0]["score"], item[0]["path"], item[1].start))
    return ranked[:limit]
