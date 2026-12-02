#!/usr/bin/env python3
"""Create/revise/show/check the canonical weekly training plan.

Exit codes of `check` and `show`; the distinction carries everything else:

- ``0`` prescribable;
- ``2`` valid but AWAITING AN ANSWER FROM THE ATHLETE: a dated check is due. The
  program is intact, `show` still prints it on stdout, and the right move is to ASK the
  check's question (it is on stderr), not to repair anything;
- ``3`` valid but TO BE REVIEWED: an activity not attached to a planned session appeared
  since the plan was computed. Intact and printed as well; the right move is to arbitrate
  that unplanned load, not to copy the completed sessions;
- ``1`` invalid: missing or unreadable. Only there is nothing readable and nothing printed.

`propose` checks one to three full revisions the athlete asked for from the notebook and
keeps them as proposals: none prescribes anything until the athlete takes one.

`draft` prints the engine's draft of the week (`redline.analysis.weekly_draft`), the first
revision the coach amends with evidence; nothing is written.

`variants` reads the athlete's days (`--input`, see `redline.model.week_days`) and prints the
placements of the remaining sessions those days allow, best first. `days` prints the days
already known for the week: habits and days stated ahead. Neither writes anything.

Confusing 2 with 1 suppresses the morning message on check days. Confusing 3 with 1 is
worse: the CLI reports "invalid" with an EMPTY stdout while the service reports "stale,
you may answer", so the coach concludes the program is broken although it is in its
prompt.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from redline.cli import _args
from redline.coach import dates
from redline.coach.fr import plan as wording
from redline.coach.fr import reorganize as reorganize_text
from redline.model import (
    agent_input,
    commands,
    entrypoint,
    iso_week,
)
from redline.model.errors import InputError
from redline.model.notes import NoteError
from redline.model.weekly_plan import (
    active,
    as_json,
    gate_reasons,
    now_stamp,
    patched,
    revision_readback,
    validate,
)
from redline.service import plan_revision


def _distance_notes(store, revision: dict) -> str:
    """The gap to the rule n8 window for each upcoming session (informative)."""
    from redline.analysis import ledger
    from redline.model import rulebook
    days = rulebook.current().parameters.transition_lookback_days
    try:
        rows = ledger.parse_ledger(store)
    except Exception as exc:
        return wording.GAP_UNREADABLE.format(days=days, name=exc.__class__.__name__)
    # The revision timestamp is the service's (`now_stamp`): it is the day "upcoming" is
    # judged from, not the clock of the machine rereading.
    written_on = dt.date.fromisoformat(str(revision["computed_at"])[:10])
    notes = ledger.transition_notes(rows, revision["sessions"], written_on)
    if not notes:
        return ""
    return "\n".join([wording.GAP_TITLE.format(days=days),
                      *(f"  - {note}" for note in notes)])


def _day(date: dt.date) -> str:
    return f"{dates.weekday(date, 'abbreviated')} {date:%d/%m}"


def _readback(week: str, revision: dict, outcome) -> str:
    titles = {session["id"]: session["title"] for session in revision["sessions"]}
    lines = [reorganize_text.HEADER.format(week=week, revision=revision["revision"])]
    if not outcome.variants:
        lines.append(reorganize_text.NONE)
    for number, variant in enumerate(outcome.variants, 1):
        parts = []
        if variant.moves:
            parts.append(reorganize_text.MOVED_ONE if len(variant.moves) == 1
                         else reorganize_text.MOVED_MANY.format(count=len(variant.moves)))
        if variant.dropped:
            parts.append(reorganize_text.DROPPED_ONE if len(variant.dropped) == 1
                         else reorganize_text.DROPPED_MANY.format(count=len(variant.dropped)))
        lines.append(reorganize_text.VARIANT.format(
            number=number, summary=", ".join(parts) or reorganize_text.UNCHANGED))
        lines += [reorganize_text.MOVE.format(title=titles[move.session], before=_day(move.before),
                                              after=_day(move.after)) for move in variant.moves]
        lines += [reorganize_text.DROP.format(title=titles[item]) for item in variant.dropped]
        if variant.carried:
            placed = dict(variant.placement)
            lines.append(reorganize_text.CARRIED.format(
                day=_day(placed[variant.carried]), title=titles[variant.carried])
                + (reorganize_text.AROUND.format(minutes=variant.around_min)
                   if variant.around_min else ""))
        lines += [reorganize_text.REMARKS[note.remark].format(
            title=titles.get(note.session or "", ""), day=_day(note.date) if note.date else "",
            value=note.value) for note in variant.notes]
    if outcome.others:
        lines.append(reorganize_text.OTHERS.format(count=outcome.others))
    if outcome.held_back:
        lines.append(reorganize_text.HELD_BACK.format(
            titles=", ".join(titles[item] for item in outcome.held_back)))
    return "\n".join(lines)


def _variants(store, week: str, input_path: str | None, as_json: bool,
              today: dt.date | None = None) -> int:
    from redline.analysis import reorganize as search
    from redline.service import reorganize
    plan = store.load_plan(week)
    if plan is None:
        raise NoteError(f"{week}: weekly plan missing in PostgreSQL")
    validate(plan)
    request = reorganize.request_of(store, week, agent_input.read_json(input_path))
    today = today or dt.date.today()
    computation = reorganize.compute(store, plan, week, request, today,
                                     reorganize.pain_signal(store, today))
    if as_json:
        print(json.dumps({"week": week, "revision": computation.revision["revision"],
                          **search.as_dict(computation.outcome)}, ensure_ascii=False))
    else:
        print(_readback(week, computation.revision, computation.outcome))
    return EXIT_OK


def _propose(store, week: str, input_path: str | None) -> int:
    from redline.model import weekly_plan
    from redline.service import reorganize
    based_on, proposals = reorganize.checked_proposals(
        store, week, agent_input.read_json(input_path), now_stamp(),
        warn=lambda line: print(line, file=sys.stderr))
    submitted = store.submit(
        commands.PLAN_PROPOSE, {"week": week, "based_on": based_on, "proposals": proposals},
        command_key=f"propose:{week}:r{based_on}", turn_id=agent_input.current_turn(),
        actor=ACTOR)
    line = reorganize_text.PROPOSED_STAGED if submitted.staged else reorganize_text.PROPOSED
    print(line.format(week=week, based_on=based_on))
    current = active(store.load_plan(week))
    for number, proposal in enumerate(proposals, 1):
        print(reorganize_text.PROPOSAL.format(number=number, title=proposal["title"]))
        for line in weekly_plan.revision_diff(current, proposal["revision"]):
            print("     " + line)
    return EXIT_OK


EXIT_OK = 0
EXIT_AWAITING_GATE = 2
EXIT_STALE = 3


ACTOR = "week-plan-cli"


def _patch_base(store, week: str, existing: dict | None) -> dict:
    """What a patch amends: the active revision, or the engine's draft of a week without
    one."""
    if existing is not None:
        return active(existing)
    from redline.analysis import weekly_draft
    found = weekly_draft.frame(store, week, dt.date.today())
    if found is None:
        raise InputError(f"{week}: no revision and no cycle version holds the week, nothing "
                         "to patch (`redline cycle show`)")
    return weekly_draft.draft(found, now_stamp())


def _status(week: str, existing: dict | None, current: dict) -> None:
    """What `check` would say of the plan once `current` is written, so the coach reads it
    in the same call: a due gate waits for the athlete."""
    plan = {"week": week, "revisions": [*(existing or {}).get("revisions", []), current]}
    gates = gate_reasons(plan)
    if gates:
        print("\n  - ".join([wording.AWAITING_ATHLETE.format(week=week), *gates]))
    else:
        print(wording.PLAN_VALID.format(week=week, revision=current["revision"],
                                        sessions=len(current["sessions"])))


def _database_command(store, command: str, week: str, optional: bool,
                      input_path: str | None = None, patch: bool = False) -> int:
    if command in {"revise", "preview"}:
        # A coach turn hands its JSON over via `--input`, never `<`: see
        # `src/redline/model/agent_input.py`. stdin remains the operator-launch path.
        revision = agent_input.read_json(input_path)
        existing = store.load_plan(week)
        if patch:
            revision = patched(_patch_base(store, week, existing), revision,
                               1 if existing is None else len(existing["revisions"]) + 1)
        previous, current = plan_revision.checked(
            store, week, revision, existing, stamp=now_stamp(),
            warn=lambda line: print(line, file=sys.stderr))
        # The readback goes to stdout in BOTH paths. The Messenger turn goes through
        # `stage_command`, which is precisely the coach's path and so the one that must
        # reread; rendering it only on the CLI path would leave production without the
        # guardrail.
        turn_id = agent_input.current_turn()
        if command == "preview":
            store.preview_command(commands.PLAN_REVISE,
                                  {"week": week, "revision": current}, turn_id=turn_id)
            print(wording.PREVIEW_VALID)
            print(revision_readback(week, previous, current))
            notes = _distance_notes(store, current)
            if notes:
                print(notes)
            _status(week, existing, current)
            return EXIT_OK
        submitted = store.submit(
            commands.PLAN_REVISE, {"week": week, "revision": current}, turn_id=turn_id,
            command_key=f"plan:{week}:r{current['revision']}", actor=ACTOR)
        if submitted.staged:
            print(wording.CHANGE_STAGED)
        print(revision_readback(week, previous,
                                current if submitted.staged else active(submitted.result)))
        notes = _distance_notes(store, current)
        if notes:
            print(notes)
        _status(week, existing, current)
        return EXIT_OK
    plan = store.load_plan(week)
    if plan is None:
        if optional:
            print(wording.NO_PLAN.format(week=week))
            return EXIT_OK
        raise NoteError(f"{week}: weekly plan missing in PostgreSQL")
    validate(plan)
    revision = active(plan)
    stale = store.plan_needs_arbitration(week, revision["revision"])
    gates = gate_reasons(plan)
    if command == "show":
        print(as_json(plan))
    else:
        print(wording.PLAN_VALID.format(week=week, revision=revision["revision"],
                                        sessions=len(revision["sessions"])))
    if gates:
        print("\n  - ".join([wording.AWAITING_ATHLETE.format(week=week), *gates]),
              file=sys.stderr)
        return EXIT_AWAITING_GATE
    if stale:
        # The program is INTACT: it simply no longer describes the week. It is printed,
        # as for a dated check, and only the prescription waits. Raising a NoteError before
        # printing would give exit code 1 and an empty stdout, and a coach running `show`
        # would conclude the program is broken.
        print(wording.ARBITRATION_REQUIRED.format(week=week),
              file=sys.stderr)
        return EXIT_STALE
    return EXIT_OK


def _draft(store, week: str) -> int:
    """The engine's draft of `week`, as JSON."""
    from redline.analysis import weekly_draft
    found = weekly_draft.frame(store, week, dt.date.today())
    if found is None:
        raise InputError(f"{week}: no cycle version holds the week (`redline cycle show`)")
    print(json.dumps(weekly_draft.draft(found, now_stamp()), ensure_ascii=False, indent=2))
    return EXIT_OK


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",
                        choices=("check", "show", "revise", "preview", "variants", "days",
                                 "propose", "draft"))
    parser.add_argument("--week", type=_args.week, default=iso_week.of(dt.date.today()))
    parser.add_argument("--optional", action="store_true")
    parser.add_argument("--input", help="revise/preview JSON, or the days of variants "
                                         "(default: stdin outside a turn)")
    parser.add_argument("--json", action="store_true", help="variants: print JSON")
    parser.add_argument(
        "--patch", action="store_true",
        help="revise/preview: --input holds only what changes (reason, evidence, decision, "
             "changes, and the sessions that differ, by id; \"remove\": true drops one); the "
             "rest comes from the active revision, or from the engine's draft")
    args = parser.parse_args()
    if args.patch and args.command not in {"revise", "preview"}:
        parser.error("--patch goes with revise or preview")
    from redline.storage import open_store
    store = open_store("week-plan")
    if args.command == "propose":
        return _propose(store, args.week, args.input)
    if args.command == "days":
        from redline.service import reorganize
        print(reorganize.days_readback(store, args.week))
        return EXIT_OK
    if args.command == "variants":
        return _variants(store, args.week, args.input, args.json)
    if args.command == "draft":
        return _draft(store, args.week)
    return _database_command(store, args.command, args.week, args.optional, args.input,
                             args.patch)

if __name__ == "__main__":
    entrypoint.run(main)
