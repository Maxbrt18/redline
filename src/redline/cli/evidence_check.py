"""The `redline evidence-check` command: the editorial notices Crossref holds on each source
of the evidence register. An operator's command, outside the coach's allowlist.

A retraction or an expression of concern fails the check: the register must then regrade
the claims citing that source. A correction is listed, to be read.
"""

from __future__ import annotations

from redline.cli import _args
from redline.integrations import crossref
from redline.model import entrypoint, evidence

#: The notices that fail the check.
FAILING = frozenset({"retraction", "expression_of_concern", "withdrawal", "removal"})


def main() -> int:
    parser = _args.Parser(description=__doc__)
    parser.add_argument("--source", action="append", default=[],
                        help="a source id of the register, repeatable; every source otherwise")
    args = parser.parse_args()
    register = evidence.load()
    if unknown := [source for source in args.source if source not in register.sources]:
        parser.error(f"unknown source: {', '.join(unknown)}")
    chosen = [register.sources[source] for source in args.source] or list(
        register.sources.values())
    failing = 0
    without_doi = []
    for source in chosen:
        if not source.doi:
            without_doi.append(source.id)
            continue
        for notice in crossref.notices(source.doi):
            failing += notice.kind in FAILING
            print(f"{source.id} ({source.doi}): {notice.kind} {notice.doi} {notice.date}".rstrip())
    checked = len(chosen) - len(without_doi)
    print(f"{checked} sources checked, {failing} failing notice(s)"
          + (f"; without a DOI, not checked: {', '.join(without_doi)}" if without_doi else ""))
    return 1 if failing else 0


if __name__ == "__main__":
    entrypoint.run(main)
