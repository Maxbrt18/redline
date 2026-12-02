"""Apply a review's typed output inside its turn, or say everything it refuses.

The model returned one object (`redline.model.review`); the engine writes it through the
same functions as the coach's CLIs (`fact-write`, `week-plan revise --patch`), staged in
the turn, so the same checks hold. Notes are edited as text (`redline.model.markdown_notes`)
and the vault's file checks are run before and after: only a failure the review brought
is a refusal. Any refusal resets the turn (`TurnExecutor`), so a refused output leaves
nothing behind, and the correction run sees every refusal at once.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import logging
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any

from redline.analysis import review_frame
from redline.analysis.review_frame import Frame
from redline.coach.fr import review as text
from redline.model import commands, iso_week, markdown_notes, vault_layout
from redline.model import review as review_model
from redline.model import vocabulary as voc
from redline.model import weekly_plan as weekly_plan_model
from redline.model.errors import RedlineError
from redline.model.schema import SchemaError
from redline.model.weekly_plan import active

from .agent import RunResult

log = logging.getLogger("redline")

#: Who writes the revisions a review decides.
ACTOR = "review"
#: How much of a refused output the correction run is shown again.
PREVIOUS_CHARS = 6000


@dataclass
class Attempt:
    """One output of the review and what the engine refused in it."""

    output: dict | None
    refusals: list[str] = field(default_factory=list)


class ReviewCheck:
    """The `OutputCheck` of a weekly or monthly review (`redline.service.turns`)."""

    def __init__(self, store: Any, root: Path, frame: Frame, *, today: dt.date, stamp: str,
                 warn: Callable[[str], None] = log.warning) -> None:
        self._store = store
        self._root = root
        self.frame = frame
        self._today = today
        self._stamp = stamp
        self._warn = warn
        self.attempts: list[Attempt] = []
        self.review: review_model.Review | None = None

    def apply(self, result: RunResult, turn_id: str) -> list[str]:
        attempt = Attempt(result.structured)
        self.attempts.append(attempt)
        try:
            review = review_model.parse(self.frame.kind, result.structured)
        except SchemaError as exc:
            attempt.refusals = list(exc.problems)
            return attempt.refusals
        except ValueError as exc:
            attempt.refusals = [f"review: {exc}"]
            return attempt.refusals
        before = set(_static_failures(self._root))
        refusals = self._notes(review)
        for argv in self.frame.settled:
            refusals += self._fact(list(argv), turn_id)
        refusals += self._verdicts(review, turn_id)
        if self.frame.kind == voc.ProactiveKind.WEEKLY:
            refusals += self._increase(review, turn_id)
            final, problems = self._plan(review, turn_id)
            refusals += problems
            refusals += self._prepared(review, final, turn_id)
        refusals += self._capabilities(review, turn_id)
        refusals += self._facts(review, turn_id)
        refusals += self._quoted(review)
        refusals += [f"vault-check: {line}" for line in _static_failures(self._root)
                     if line not in before]
        attempt.refusals = refusals
        if not refusals:
            self.review = review
        return refusals

    def correction(self, prompt: str, result: RunResult, refusals: list[str]) -> str:
        previous = json.dumps(result.structured, ensure_ascii=False)[:PREVIOUS_CHARS]
        return prompt + "\n\n" + text.CORRECTION_NOTE.format(
            refusals="\n".join(f"- {line}" for line in refusals), previous=previous)

    def _fact(self, argv: list[str], turn_id: str) -> list[str]:
        """Stage one `fact-write` command; its refusal, with the parser's own words."""
        from redline.cli import fact_write
        errors = io.StringIO()
        try:
            with contextlib.redirect_stderr(errors):
                args = fact_write.parser().parse_args(argv)
        except SystemExit:
            return [f"fact-write {shlex.join(argv)[:200]}: "
                    + " ".join(errors.getvalue().split())[:600]]
        try:
            fact_write.submit(self._store, args, turn_id)
        except RedlineError as exc:
            return [" ".join(str(exc).split())]
        return []

    def _capabilities(self, review: review_model.Review, turn_id: str) -> list[str]:
        """Each re-evaluation, written over the capability's latest row: its number, need,
        scale and lock come from it, the date is today's."""
        latest = {row["slug"]: row for row in self._store.latest_capabilities()}
        refusals = []
        for item in review.capabilities:
            row = latest.get(item.slug)
            if row is None:
                refusals.append(f"capabilities: {item.slug} unknown (expected: "
                                f"{', '.join(latest) or 'none'})")
                continue
            argv = ["capability", "--capability-number", str(row["capability_number"]),
                    "--slug", item.slug, "--need", row["need"], "--score", str(item.score),
                    "--scale", str(row["scale"]), "--status", item.status,
                    "--evaluated-on", self._today.isoformat()]
            argv += ["--next-test", item.next_test] if item.next_test else []
            argv += ["--lock-reason", row["lock_reason"]] if row.get("lock_reason") else []
            refusals += [f"capabilities: {problem}" for problem in self._fact(argv, turn_id)]
        return refusals

    def _facts(self, review: review_model.Review, turn_id: str) -> list[str]:
        refusals = []
        for line in review.facts:
            try:
                argv = shlex.split(line)
            except ValueError as exc:
                refusals.append(f"facts: {line[:120]}: {exc}")
                continue
            if argv[:1] == ["fact-write"]:
                argv = argv[1:]
            if argv[:1] == ["batch"]:
                refusals.append(f"facts: {line[:120]}: one command per entry, no batch")
                continue
            refusals += self._fact(argv, turn_id)
        return refusals

    def _verdicts(self, review: review_model.Review, turn_id: str) -> list[str]:
        """One verdict per prediction shown to judge, none for any other."""
        shown = [judged.key for judged in self.frame.judged]
        given = [verdict.key for verdict in review.verdicts]
        refusals = [f"verdicts: {key} is not among the predictions to judge"
                    for key in given if key not in shown]
        refusals += [f"verdicts: {key} judged twice" for key in sorted(set(given))
                     if given.count(key) > 1]
        refusals += [f"verdicts: {key} has no verdict" for key in shown if key not in given]
        if refusals:
            return refusals
        for verdict in review.verdicts:
            refusals += self._fact(
                ["prediction", "--key", verdict.key, "--outcome", verdict.outcome,
                 *(["--reason", verdict.reason] if verdict.reason else [])], turn_id)
        return refusals

    def _increase(self, review: review_model.Review, turn_id: str) -> list[str]:
        """The challenged increase prediction, staged before the plan whose load increase
        it allows (`Plans._consume_challenged_increase`)."""
        increase = review.increase
        if increase is None:
            return []
        key = f"increase-{self.frame.upcoming.lower()}"
        refusals = self._fact(
            ["prediction", "--key", key, "--domain", text.BODY_DOMAIN, "--statement",
             increase.statement, "--probability", f"{increase.probability:g}",
             "--due-on", increase.due_on, "--direction", "increase"], turn_id)
        if refusals:
            return [f"increase: {problem}" for problem in refusals]
        return [f"increase: {problem}" for problem in
                self._fact(["prediction", "--key", key, "--challenge", increase.challenge],
                           turn_id)]

    def _plan(self, review: review_model.Review,
              turn_id: str) -> tuple[dict | None, list[str]]:
        """The revision the next week ends with, and the refusals of writing it.

        No amendment keeps the week's revision, or writes the engine's draft as its first
        one, decided by the engine, so that the week is never left without a plan."""
        from redline.analysis import weekly_draft

        from . import plan_revision
        week = self.frame.upcoming
        existing = self._store.load_plan(week)
        try:
            if review.plan is None:
                if existing is not None:
                    return active(existing), []
                found = weekly_draft.frame(self._store, week, self._today)
                if found is None:
                    return None, [f"plan: {week} has no revision and no cycle version holds "
                                  "it"]
                revision = {**weekly_draft.draft(found, self._stamp),
                            "decision": {"by": voc.Decider.ENGINE, "alternatives": []}}
                _, current = plan_revision.checked(self._store, week, revision, None,
                                                   stamp=self._stamp, warn=self._warn,
                                                   engine=True)
            else:
                revision = plan_revision.patched_revision(self._store, week, review.plan,
                                                          existing, stamp=self._stamp)
                problems = _change_fields(
                    plan_revision.patched_revision(self._store, week, {}, existing,
                                                   stamp=self._stamp), revision, self._stamp)
                if problems:
                    return None, problems
                _, current = plan_revision.checked(self._store, week, revision, existing,
                                                   stamp=self._stamp, warn=self._warn)
            self._store.submit(commands.PLAN_REVISE, {"week": week, "revision": current},
                               turn_id=turn_id,
                               command_key=f"plan:{week}:r{current['revision']}",
                               actor=ACTOR)
        except SchemaError as exc:
            return None, [f"plan: {problem}" for problem in exc.problems]
        except RedlineError as exc:
            return None, [f"plan: {' '.join(str(exc).split())}"]
        return current, []

    def _prepared(self, review: review_model.Review, final: dict | None,
                  turn_id: str) -> list[str]:
        """The prepared predictions of the long runs the final plan still holds."""
        prepared = {item.key: item for item in self.frame.prepared}
        given = {item.key: item.probability for item in review.probabilities}
        refusals = [f"probabilities: {key} is not a prepared prediction"
                    for key in given if key not in prepared]
        refusals += [f"probabilities: {key} has no probability" for key in prepared
                     if key not in given]
        if refusals or final is None:
            return refusals
        sessions = {session["id"]: session for session in review_frame.long_runs(final)}
        labels = {zone["slug"]: zone["label"] for zone in self._store.pain_zones()}
        for key, item in prepared.items():
            session = sessions.get(item.session_id)
            if session is None:
                continue
            morning = (dt.date.fromisoformat(session["date"]) + dt.timedelta(days=1)).isoformat()
            refusals += self._fact(
                ["prediction", "--key", key, "--domain", text.BODY_DOMAIN,
                 "--statement", review_frame.long_run_statement(session, item.zone,
                                                                item.maximum, labels),
                 "--probability", f"{given[key]:g}", "--due-on", morning,
                 "--resolves", "wake-trace", "--resolves-on", morning,
                 "--success-if", f"<={item.maximum:g}",
                 *(["--resolves-zone", item.zone] if item.zone else [])], turn_id)
        return refusals

    def _quoted(self, review: review_model.Review) -> list[str]:
        """The proof a monthly message quotes is one of the bank, not quoted lately."""
        if not review.quoted_proof:
            return []
        bank = self._root / vault_layout.MENTAL_BANK
        rows = markdown_notes.table_rows(bank.read_text(encoding="utf-8")
                                         if bank.is_file() else "")
        if review.quoted_proof not in {row[0] for row in rows}:
            return [f"quoted_proof: no proof dated {review.quoted_proof} in the bank"]
        already = review_frame.quoted(self._store, self._today).get(review.quoted_proof)
        if already:
            return [f"quoted_proof: {review.quoted_proof} was already quoted on {already}"]
        return []

    def _notes(self, review: review_model.Review) -> list[str]:
        """Every note edit of the review, each refused on its own."""
        day = self._today.isoformat()
        edits: list[tuple[str, Path, Callable[[str], str]]] = []
        if self.frame.kind == voc.ProactiveKind.WEEKLY:
            week, upcoming = self.frame.period, self.frame.upcoming
            closing = vault_layout.journal(week)
            edits.append(("journal", closing, lambda note: markdown_notes.set_section(
                note or text.JOURNAL_TITLE.format(week=week), text.CLOSING_HEADING,
                self.frame.closing)))
            if review.reading:
                edits.append(("reading", closing, lambda note: markdown_notes.set_section(
                    note or text.JOURNAL_TITLE.format(week=week), text.READING_HEADING,
                    review.reading)))
            if review.opening:
                edits.append(("opening", vault_layout.journal(upcoming),
                              lambda note: markdown_notes.set_section(
                                  note or text.JOURNAL_TITLE.format(week=upcoming),
                                  text.OPENING_HEADING, review.opening)))
        for name, path, entries in (("decisions", vault_layout.DECISIONS, review.decisions),
                                    ("corrections", vault_layout.CORRECTIONS,
                                     review.corrections)):
            edits += [(name, path, partial(_add_entry, heading=f"{day} — {entry.title}",
                                           body=entry.body)) for entry in entries]
        for name, path, rows in (("proofs", vault_layout.MENTAL_BANK, review.proofs),
                                 ("adherence", vault_layout.ADHERENCE, review.adherence)):
            edits += [(name, path, partial(_insert_row, cells=row.cells)) for row in rows]
        edits += [("hot_cache", vault_layout.HOT_CACHE,
                   partial(_replace_section, heading=section.heading, body=section.body))
                  for section in review.hot_cache]
        refusals = []
        for name, path, edit in edits:
            target = self._root / path
            note = target.read_text(encoding="utf-8") if target.is_file() else ""
            try:
                changed = edit(note)
            except RedlineError as exc:
                refusals.append(f"{name}: {path}: {exc}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(changed, encoding="utf-8")
        return refusals


def _change_fields(base: dict, revision: dict, stamp: str) -> list[str]:
    """Give each `changes` entry the fields its session changes against `base`, the
    revision in place or the engine's draft; an entry for an unchanged session is
    refused."""
    changed = weekly_plan_model.changed_session_fields(base, revision, stamp[:10])
    refusals = []
    for change in revision.get("changes") or []:
        fields = changed.get(str(change.get("session_id")))
        if fields is None:
            refusals.append(f"plan: changes: {change.get('session_id')} does not differ from "
                            "the revision it amends")
        else:
            change["fields"] = sorted(fields)
    return refusals


def _existing(note: str) -> str:
    """A note a review adds to exists already: the review never creates its shape."""
    if not note:
        raise SchemaError(["the note does not exist"])
    return note


def _add_entry(note: str, *, heading: str, body: str) -> str:
    return markdown_notes.add_entry(_existing(note), heading, body)


def _insert_row(note: str, *, cells: tuple[str, ...]) -> str:
    return markdown_notes.insert_row(_existing(note), cells)


def _replace_section(note: str, *, heading: str, body: str) -> str:
    return markdown_notes.replace_section(_existing(note), heading, body)


def _static_failures(root: Path) -> list[str]:
    from redline.cli import vault_check
    return vault_check.static_failures(root)


#: The `fact-write` commands a review writes as `facts`.
FACT_COMMANDS = ("angle", "prediction", "permit", "thread", "deadline")


def fact_syntax() -> str:
    """The usage of each command of `FACT_COMMANDS`, from the parser itself."""
    from redline.cli import fact_write
    commands_action = next(action for action in fact_write.parser()._actions
                           if isinstance(action, argparse._SubParsersAction))
    lines = [text.SYNTAX_HEADER]
    for name in FACT_COMMANDS:
        usage = commands_action.choices[name].format_usage().split()
        lines.append("- " + " ".join([name, *usage[usage.index(name) + 1:]]).replace(" [-h]", ""))
    return "\n".join(lines)


def frame(store: Any, root: Path, psid: str, kind: str, today: dt.date) -> Frame:
    """The frame of the review of `kind` that runs on `today`: the week that closes on
    this Sunday, or the month that ended yesterday, its dossier ending on the syntax of
    the writes it may ask for."""
    if kind == voc.ProactiveKind.WEEKLY:
        found = review_frame.weekly(store, root, psid, iso_week.of(today), today)
    else:
        ended = today.replace(day=1) - dt.timedelta(days=1)
        found = review_frame.monthly(store, root, ended.strftime("%Y-%m"), today)
    return replace(found, dossier=f"{found.dossier}\n\n{fact_syntax()}")
