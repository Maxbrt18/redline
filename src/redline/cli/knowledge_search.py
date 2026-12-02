"""The `redline knowledge-search` command: the corpus notes relevant to a topic, or the
sections of given vault notes that speak of it, read in the same call."""

from __future__ import annotations

from redline.cli import _args
from redline.coach.fr import knowledge_search as text
from redline.model import entrypoint
from redline.model.knowledge_search import Section, SectionHit, search, search_sections

#: What `--read` prints at most: one section, and every section of the call. A search
#: followed by a read of the lines it found cost two model requests; a section read
#: whole costs one, and these bounds keep it from turning into a whole note.
SECTION_CHARS = 4000
READ_CHARS = 9000


def _spotted(hit: SectionHit) -> str:
    return f"{hit['path']}:{hit['line']} | § {hit['heading']} | score {hit['score']} | " \
           f"{hit['excerpt']}"


def _read(found: list[tuple[SectionHit, Section]]) -> list[str]:
    """The sections found, whole within the bounds, each read once.

    Only a section scoring at least half of the best one is read: a heading that names
    the topic outweighs a passing mention, which stays listed for a later read.
    """
    lines: list[str] = []
    printed: list[tuple[str, int, int]] = []
    beyond: list[SectionHit] = []
    spent = 0
    best = max((hit["score"] for hit, _ in found), default=0)
    for hit, section in found:
        if any(path == section.path and start <= section.start and section.end <= end
               for path, start, end in printed):
            continue
        if spent >= READ_CHARS or 2 * hit["score"] < best:
            beyond.append(hit)
            continue
        room = min(SECTION_CHARS, READ_CHARS - spent)
        body, kept = "", section.start - 1
        for line in section.lines:
            if body and len(body) + len(line) + 1 > room:
                break
            body += line + "\n"
            kept += 1
        # A section the call's budget cut leaves no room for the next ones.
        spent = READ_CHARS if kept < section.end and room < SECTION_CHARS else spent + len(body)
        printed.append((section.path, section.start, kept))
        lines.append(text.SECTION.format(path=section.path, start=section.start,
                                         end=section.end, heading=section.heading))
        lines.append(body.rstrip("\n"))
        if kept < section.end:
            lines.append(text.SECTION_CUT.format(start=kept + 1, end=section.end))
    if beyond:
        lines.append(text.BEYOND_BUDGET)
        lines.extend(_spotted(hit) for hit in beyond)
    return lines


def main() -> int:
    parser = _args.Parser(description=__doc__)
    parser.add_argument("--query", required=True, help="topic to search")
    parser.add_argument("--limit", type=int, default=6)
    parser.add_argument(
        "--note", action="append", default=[],
        help="a vault note or folder to search by section, repeatable; the corpus otherwise")
    parser.add_argument(
        "--read", action="store_true",
        help=f"print the sections found, up to {READ_CHARS} characters, instead of a line")
    args = parser.parse_args()
    if not 1 <= args.limit <= 12 or not 3 <= len(args.query.strip()) <= 160:
        parser.error("a query of 3 to 160 characters and a limit of 1 to 12 expected")
    if not args.note and not args.read:
        found = search(args.query, args.limit)
        if not found:
            print(text.NOTHING_FOUND)
            return 0
        print(text.SPOTTING_ONLY)
        for row in found:
            print(f"{row['path']}:{row['line']} | score {row['score']} | {row['excerpt']}")
        return 0
    sections = search_sections(args.query, args.note, args.limit)
    if not sections:
        print(text.NO_SECTION)
        return 0
    if args.read:
        print("\n".join(_read(sections)))
        return 0
    print(text.SPOTTING_ONLY)
    print("\n".join(_spotted(hit) for hit, _ in sections))
    return 0


if __name__ == "__main__":
    entrypoint.run(main)
