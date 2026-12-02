"""What the engine computes before a weekly or monthly review, and what it settles itself.

A review is one model call (`redline.model.review`). Before it, the engine renders the
dossier the model reads, settles what a rule decides (an easy-permit prediction is held
or not by the minutes run), lists what is left for the model to judge and prepares the
predictions whose wording and threshold the rulebook fixes. After it,
`redline.service.review` applies the output against this same frame, so the model can
neither judge a prediction it was not shown nor skip one it was.
"""

from __future__ import annotations

import datetime as dt
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from redline.analysis import ledger, permit_report, weekly_dossier
from redline.coach import dates
from redline.coach.fr import review as text
from redline.coach.fr import weekly_dossier as dossier_text
from redline.model import iso_week, markdown_notes, rulebook, session_kinds, vault_layout
from redline.model import weekly_plan as weekly_plan_model
from redline.model.vocabulary import ProactiveKind, SessionStatus, ThreadStatus

#: Beyond this many due predictions, the oldest are judged first and the rest wait for
#: the next review.
MAX_JUDGED = weekly_dossier.MAX_LISTED
#: The weeks the Strava controls compare the closing week against.
CONTROL_WEEKS = 8
#: How much of the athlete's own words a review reads, newest kept.
MESSAGE_CHARS = 4000
#: The latest entries a review is shown of the notes it may add to.
LATEST_DECISIONS = 8
LATEST_ROWS = 4


@dataclass(frozen=True)
class Judged:
    """A due prediction no rule settles: the model gives its verdict."""

    key: str


@dataclass(frozen=True)
class Prepared:
    """A prediction the engine writes after the review, once the model gave its
    probability. It follows the long run `session_id` of the final plan; a long run the
    review removed writes nothing."""

    key: str
    week: str
    session_id: str
    zone: str | None
    maximum: float


@dataclass(frozen=True)
class Frame:
    kind: str
    #: The ISO week that closes, or the month (`YYYY-MM`) looked back on.
    period: str
    dossier: str
    judged: tuple[Judged, ...] = ()
    prepared: tuple[Prepared, ...] = ()
    #: The `fact-write` commands the engine writes itself, as argument lists.
    settled: tuple[tuple[str, ...], ...] = ()
    #: The closing lines of the week, for its journal.
    closing: str = ""

    @property
    def upcoming(self) -> str:
        """The week a weekly review prepares."""
        return iso_week.shift(self.period, 1)


def _permit_verdicts(store: Any, today: dt.date) -> tuple[list[str], list[tuple[str, ...]],
                                                          set[str]]:
    """The dossier lines, the commands and the keys of the easy-permit predictions the
    minutes run settle: a run settles by its agreement with the sealed choice, a skipped
    run is void for exposure, an unmeasured one void for its instrument."""
    found = permit_report.evaluated(store, today)
    if found is None:
        return [], [], set()
    lines, _, choices = found
    keys = {(choice["iso_week"], choice["session_key"]): choice["prediction_key"]
            for choice in choices}
    weeks = {line.session_key: iso_week.of(line.date) for line in lines}
    open_due = {row["prediction_key"] for row in store.prediction_rows()
                if row["status"] == "open" and row["due_on"] <= today}
    shown, commands, settled = [], [], set()
    for line in lines:
        key = keys.get((weeks[line.session_key], line.session_key))
        if key is None or key not in open_due or line.status not in {"run", "skipped"}:
            continue
        if line.status == "skipped":
            outcome, reason, why = "void", "exposure", text.VOID_SKIPPED
        elif line.agrees is None:
            outcome, reason, why = "void", "instrument", text.VOID_UNMEASURED
        else:
            outcome, reason, why = ("true" if line.agrees else "false"), "", ""
        command = ("prediction", "--key", key, "--outcome", outcome,
                   *(("--reason", reason) if reason else ()))
        commands.append(command)
        settled.add(key)
        shown.append(text.ENGINE_VOID.format(key=key, reason=reason, why=why) if why else
                     text.ENGINE_VERDICT.format(key=key, outcome=text.OUTCOMES[outcome],
                                                actual=round(line.measured_minutes or 0),
                                                chosen=line.coach_minutes))
    return shown, commands, settled


def _judged(store: Any, today: dt.date, settled: set[str]) -> tuple[list[str], list[Judged]]:
    """The due predictions left to the model: open, unbound to a measure, not settled by
    the engine; the oldest first, at most MAX_JUDGED."""
    due = sorted((row for row in store.prediction_rows()
                  if row["status"] == "open" and row["due_on"] <= today
                  and not row.get("resolves_kind") and row["prediction_key"] not in settled),
                 key=lambda row: (row["due_on"], row["prediction_key"]))[:MAX_JUDGED]
    if not due:
        return [text.NOTHING_TO_JUDGE], []
    return ([text.TO_JUDGE.format(count=len(due)),
             *(text.TO_JUDGE_LINE.format(key=row["prediction_key"], due_on=row["due_on"],
                                         statement=" ".join(str(row["statement"]).split()))
               for row in due)],
            [Judged(row["prediction_key"]) for row in due])


def long_run_statement(session: dict, zone: str | None, maximum: float, labels: dict) -> str:
    """What a prepared long-run prediction states, from the session of the final plan."""
    day = dates.weekday(dt.date.fromisoformat(session["date"]))
    if zone is None:
        return text.LONG_RUN_STATEMENT_ANY.format(title=session["title"], date=day,
                                                  maximum=f"{maximum:g}")
    return text.LONG_RUN_STATEMENT.format(title=session["title"], date=day,
                                          zone=labels.get(zone, zone), maximum=f"{maximum:g}")


def long_runs(revision: dict) -> list[dict]:
    """The long runs a revision still schedules."""
    return [session for session in revision["sessions"]
            if session.get("workout") == session_kinds.LONG
            and session.get("status") != SessionStatus.CANCELLED]


def _prepared(store: Any, week: str, today: dt.date) -> tuple[list[str], list[Prepared]]:
    """One wake-trace prediction per long run of `week` and per active zone, against the
    rulebook's ceiling; none without a ceiling or a plan to read."""
    maximum = rulebook.current().parameters.long_run_wake_max
    if maximum is None:
        return [], []
    existing = store.load_plan(week)
    if existing is not None:
        revision = weekly_plan_model.active(existing)
    else:
        from redline.analysis import weekly_draft
        found = weekly_draft.frame(store, week, today)
        if found is None:
            return [], []
        revision = weekly_draft.draft(found, f"{today.isoformat()}T00:00:00+00:00")
    zones = [zone for zone in store.pain_zones() if zone["active"]]
    labels = {zone["slug"]: zone["label"] for zone in zones}
    targets: list[str | None] = [zone["slug"] for zone in zones] or [None]
    taken = {row["prediction_key"] for row in store.prediction_rows()}
    prepared, lines = [], []
    for session in long_runs(revision):
        for zone in targets:
            key = f"long-run-{session['id']}" + (f"-{zone}" if zone and len(targets) > 1 else "")
            if key in taken:
                continue
            prepared.append(Prepared(key, week, session["id"],
                                     zone if len(targets) > 1 else None, maximum))
            lines.append(text.PREPARED_LINE.format(
                key=key, statement=long_run_statement(session, zone, maximum, labels)))
    if not prepared:
        return [], []
    return [text.PREPARED.format(count=len(prepared)), *lines], prepared


def _week_of(started_at: str) -> str:
    return iso_week.of(dt.date.fromisoformat(started_at[:10]))


def _pause(distilled: dict) -> float | None:
    moving, elapsed = distilled.get("moving_s"), distilled.get("elapsed_s")
    if not moving or not elapsed:
        return None
    return max(0.0, 1 - moving / elapsed) * 100


def _median(values: list[float]) -> str:
    return f"{statistics.median(values):.0f}" if values else text.UNKNOWN


def _targets(store: Any, week: str) -> dict[str, list[float]]:
    """The distance targets the week's plan set, per date."""
    existing = store.load_plan(week)
    if existing is None:
        return {}
    found: dict[str, list[float]] = {}
    for session in weekly_plan_model.active(existing)["sessions"]:
        if session.get("kind") == "run" and session.get("distance_target_km"):
            found.setdefault(session["date"], []).append(session["distance_target_km"])
    return found


def _fuel(store: Any, week: str) -> list[str]:
    """The fuelled sessions of `week`: the target, the carbohydrate taken and the gut
    symptoms, which a fuelling prediction is judged on."""
    def number(value: float | None) -> str:
        return f"{value:g}" if value is not None else text.UNDECLARED
    monday = iso_week.monday(week)
    rows = [row for row in store.fuelled_sessions()
            if monday <= row["on"] < monday + dt.timedelta(days=7)]
    if not rows:
        return []
    return [text.FUEL, *(text.FUEL_LINE.format(
        on=row["on"].isoformat(), session=row["session"], target=f"{row['target_g_h']:g}",
        taken=number(row["carbs_taken_g_h"]),
        gut=(text.FUEL_GUT.format(value=f"{row['gut_symptoms']:g}")
             if row["gut_symptoms"] is not None else text.UNDECLARED))
        for row in sorted(rows, key=lambda row: row["on"]))]


def _activities(store: Any, week: str) -> list[str]:
    """The week's Strava runs: the engine's verdict, the share of pauses and the length
    of the athlete's note against their medians of the previous weeks, and the distance
    run against the plan's target. A gap opens a hypothesis, never a proof."""
    first = iso_week.shift(week, -CONTROL_WEEKS)
    runs = [row for row in store.strava_intakes()
            if row.get("started_at") and session_kinds.family_for_sport(row["sport"]) == "run"
            and first <= _week_of(row["started_at"]) <= week]
    before = [row["distilled"] for row in runs if _week_of(row["started_at"]) < week]
    pauses = [value for value in map(_pause, before) if value is not None]
    notes = [float(len((distilled.get("description") or "").strip())) for distilled in before]
    targets = _targets(store, week)
    lines = [text.CONTROLS.format(weeks=CONTROL_WEEKS)]
    for row in sorted((row for row in runs if _week_of(row["started_at"]) == week),
                      key=lambda row: row["started_at"]):
        distilled = row["distilled"]
        pause = _pause(distilled)
        day = row["started_at"][:10]
        planned = targets.get(day, [])
        lines.append(text.CONTROL_LINE.format(
            date=dates.weekday(dt.date.fromisoformat(day)), name=distilled.get("name") or "",
            verdict=row.get("debrief_verdict") or text.NO_VERDICT,
            pause=text.UNKNOWN if pause is None else f"{pause:.0f}",
            pause_median=_median(pauses),
            note=len((distilled.get("description") or "").strip()), note_median=_median(notes),
            target=text.CONTROL_TARGET.format(
                done=round((distilled.get("distance_m") or 0) / 1000, 1), target=planned[0])
            if len(planned) == 1 else ""))
    if len(lines) == 1:
        lines.append(text.NO_CONTROL)
    return lines


def _threads(store: Any, today: dt.date) -> list[str]:
    rows = [row for row in store.thread_rows() if row["status"] == ThreadStatus.OPEN]
    if not rows:
        return []
    return [text.THREADS, *(text.THREAD_LINE.format(
        key=row["thread_key"], follow_up=row["follow_up_on"] or text.NO_FOLLOW_UP,
        due=text.THREAD_DUE if row["follow_up_on"] and row["follow_up_on"] <= today else "",
        body=" ".join(row["body"].split())) for row in rows)]


def _messages(store: Any, psid: str, since: dt.date) -> list[str]:
    """What the athlete wrote since `since`, newest kept within MESSAGE_CHARS."""
    rows = store.athlete_messages(psid, dt.datetime.combine(since, dt.time(), dt.UTC))
    kept: list[str] = []
    spent = 0
    for row in reversed(rows):
        line = text.MESSAGE_LINE.format(sent_at=row["created_at"].strftime("%d/%m %H:%M"),
                                        body=" ".join(row["body"].split()))
        if spent + len(line) > MESSAGE_CHARS:
            break
        kept.append(line)
        spent += len(line)
    if not kept:
        return []
    cut = len(rows) - len(kept)
    return [text.MESSAGES, *([text.MESSAGES_CUT.format(count=cut)] if cut else []),
            *reversed(kept)]


def _note(root: Path, path: Path) -> str:
    target = root / path
    return target.read_text(encoding="utf-8") if target.is_file() else ""


def hot_cache_headings(root: Path) -> list[str]:
    """The sections of the hot cache a review may rewrite."""
    return [line[len(markdown_notes.SECTION):].strip()
            for line in _note(root, vault_layout.HOT_CACHE).splitlines()
            if line.startswith(markdown_notes.SECTION)]


def _notes(root: Path, *, weekly: bool) -> list[str]:
    """The latest entries of the notes a review adds to, so that it writes in their
    shape and does not repeat them, and the hot-cache sections it may rewrite. The
    monthly review reads the whole mental bank elsewhere (`_proofs`)."""
    lines = []
    titles = markdown_notes.entry_titles(_note(root, vault_layout.DECISIONS),
                                         LATEST_DECISIONS)
    if titles:
        lines += ["", text.DECISIONS, *(text.TABLE_LINE.format(cells=title) for title in titles)]
    tables = ([(text.PROOFS, vault_layout.MENTAL_BANK, True),
               (text.ADHERENCE, vault_layout.ADHERENCE, False)] if weekly else [])
    for heading, path, newest_first in tables:
        rows = markdown_notes.table_rows(_note(root, path))
        shown = rows[:LATEST_ROWS] if newest_first else rows[-LATEST_ROWS:]
        if shown:
            lines += ["", heading, *(text.TABLE_LINE.format(cells=" | ".join(row))
                                     for row in shown)]
    headings = hot_cache_headings(root)
    if headings:
        lines += ["", text.HOT_CACHE_SECTIONS.format(headings=" · ".join(headings))]
    return lines


def _rises(store: Any, week: str, upcoming: str, today: dt.date) -> list[str]:
    """What the engine's draft of `upcoming` raises against `week`, when the draft is to
    be its first revision: the load the plan store refuses without a challenged increase
    prediction (`weekly_plan.week_rises`)."""
    from redline.analysis import weekly_draft
    closing = store.load_plan(week)
    if closing is None or store.load_plan(upcoming) is not None:
        return []
    found = weekly_draft.frame(store, upcoming, today)
    if found is None:
        return []
    draft = weekly_draft.draft(found, dt.datetime.combine(today, dt.time()).isoformat())
    return weekly_plan_model.week_rises(closing["revisions"][-1], draft)


def weekly(store: Any, root: Path, psid: str, week: str, today: dt.date) -> Frame:
    """The frame of the review of `week`, the week that closes, seen from `today`."""
    verdicts, commands, settled = _permit_verdicts(store, today)
    judged_lines, judged = _judged(store, today, settled)
    upcoming = iso_week.shift(week, 1)
    prepared_lines, prepared = _prepared(store, upcoming, today)
    rises = _rises(store, week, upcoming, today)
    rows = ledger.parse_ledger(store)
    from redline.analysis import expected_rpe, week_review
    closing = week_review.week_report(store, rows, ledger.load_instruments(store),
                                      expected_rpe.above_range(store, rows), week, today,
                                      closing=True)
    lines = [weekly_dossier.render(store, root, week, today, typed=True)]
    if verdicts:
        lines += ["", text.ENGINE_VERDICTS, *verdicts]
    lines += ["", *judged_lines]
    if prepared_lines:
        lines += ["", *prepared_lines]
    if rises:
        lines += ["", text.RISES.format(rises="; ".join(rises))]
    lines += ["", *_activities(store, week)]
    fuel = _fuel(store, week)
    if fuel:
        lines += ["", *fuel]
    threads = _threads(store, today)
    if threads:
        lines += ["", *threads]
    messages = _messages(store, psid, iso_week.monday(week))
    if messages:
        lines += ["", *messages]
    lines += [*_notes(root, weekly=True), dossier_text.FOOTER]
    return Frame(ProactiveKind.WEEKLY, week, "\n".join(lines), tuple(judged), tuple(prepared),
                 tuple(commands), "\n".join(line for line in closing if line.strip()))


#: A capability whose score has not moved over this many whole months is a point of the
#: monthly review, however defensible each week was.
STILL_MONTHS = 2
#: Above this share of void verdicts among the predictions settled in the month, the
#: review rereads how the last predictions were written.
VOID_SHARE_MAX = 0.2
#: How far back a proof the monthly message quoted stays unquotable.
QUOTE_WINDOW_DAYS = 31


def _month_bounds(month: str) -> tuple[dt.date, dt.date]:
    first = dt.date.fromisoformat(f"{month}-01")
    following = (first + dt.timedelta(days=32)).replace(day=1)
    return first, following - dt.timedelta(days=1)


def _months_before(day: dt.date, months: int) -> dt.date:
    """The same day `months` earlier, or the last day of that month when it is shorter."""
    year, index = divmod(day.year * 12 + day.month - 1 - months, 12)
    first = dt.date(year, index + 1, 1)
    end = (first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    return min(first + dt.timedelta(days=day.day - 1), end)


def _totals(store: Any, month: str, first: dt.date, last: dt.date) -> str:
    rows = [row for row in ledger.parse_ledger(store) if first <= row.date <= last]
    runs = [row for row in rows if row.type in session_kinds.RUN]
    sessions = [row for row in rows if row.type in session_kinds.EFFORT]
    return text.MONTH_TOTALS.format(
        month=month, km=round(sum(row.km or 0 for row in runs), 1),
        dplus=round(sum(row.dplus or 0 for row in runs)), runs=len(runs),
        sessions=len(sessions))


def _score_on(history: list[dict], slug: str, day: dt.date) -> int | None:
    scores = [row["score"] for row in history if row["slug"] == slug and row["evaluated_on"] <= day]
    return scores[-1] if scores else None


def _capabilities(store: Any, first: dt.date, last: dt.date) -> list[str]:
    """Each capability's score at the start and the end of the month, flagged when it has
    not moved over STILL_MONTHS whole months."""
    history = store.capability_history()
    slugs = list(dict.fromkeys(row["slug"] for row in history))
    if not slugs:
        return []
    since = _months_before(last, STILL_MONTHS)
    lines = [text.MONTH_CAPABILITIES]
    for slug in slugs:
        start = _score_on(history, slug, first - dt.timedelta(days=1))
        end = _score_on(history, slug, last)
        moved = [row["evaluated_on"] for row in history
                 if row["slug"] == slug and row["evaluated_on"] <= last
                 and row["score"] != _score_on(history, slug, row["evaluated_on"]
                                               - dt.timedelta(days=1))]
        changed = moved[-1] if moved else None
        still = (end is not None and _score_on(history, slug, since) == end
                 and (changed is None or changed <= since))
        lines.append(text.MONTH_CAPABILITY.format(
            slug=slug, start=text.UNKNOWN if start is None else start,
            end=text.UNKNOWN if end is None else end,
            still=text.STILL_TWO_MONTHS.format(days=(last - changed).days)
            if still and changed is not None else ""))
    return lines


def _calibration(store: Any, first: dt.date, last: dt.date) -> list[str]:
    """The calibration signals of the predictions settled in the month: a domain whose
    refuted ones are mostly optimistic, and a void share above VOID_SHARE_MAX."""
    settled = [row for row in store.prediction_rows()
               if row["status"] != "open" and row.get("resolved_at") is not None
               and first <= row["resolved_at"].date() <= last]
    lines = [text.MONTH_CALIBRATION]
    flagged = []
    for domain in sorted({row["domain"] for row in settled}):
        refuted = [row for row in settled if row["domain"] == domain
                   and row["status"] == "resolved" and row.get("outcome") is False]
        optimistic = [row for row in refuted if row.get("outcome_reason") == "optimistic"]
        if refuted and len(optimistic) * 2 > len(refuted):
            flagged.append(text.OPTIMISTIC_DOMAIN.format(domain=domain, optimistic=len(optimistic),
                                                         refuted=len(refuted)))
    if flagged:
        lines.append(text.OPTIMISTIC.format(domains=" · ".join(flagged)))
    void = [row for row in settled if row["status"] == "void"]
    if settled and len(void) / len(settled) > VOID_SHARE_MAX:
        lines.append(text.VOID_SHARE.format(void=len(void), settled=len(settled),
                                            share=round(100 * len(void) / len(settled))))
    if len(lines) == 1:
        lines.append(text.NO_CALIBRATION_SIGNAL)
    return lines


def quoted(store: Any, today: dt.date) -> dict[str, str]:
    """The proofs the last monthly messages quoted, by their date cell, with the day."""
    since = dt.datetime.combine(today - dt.timedelta(days=QUOTE_WINDOW_DAYS), dt.time(),
                                dt.UTC)
    return {row["output"]["quoted_proof"]: row["created_at"].date().isoformat()
            for row in store.review_rows(ProactiveKind.MONTHLY, since)
            if row["outcome"] == "applied" and (row["output"] or {}).get("quoted_proof")}


def _proofs(store: Any, root: Path, today: dt.date) -> list[str]:
    rows = markdown_notes.table_rows(_note(root, vault_layout.MENTAL_BANK))
    if not rows:
        return []
    already = quoted(store, today)
    return [text.PROOFS, *(text.TABLE_LINE.format(cells=" | ".join(row)) + (
        text.PROOF_QUOTED.format(quoted_on=already[row[0]]) if row[0] in already else "")
        for row in rows)]


def _cycle(store: Any, today: dt.date) -> list[str]:
    from redline.analysis import cycle_report, cycle_review
    from redline.model.errors import RedlineError
    try:
        return [*cycle_report.review_lines(store, iso_week.of(today), today),
                *cycle_review.lines(store, today)]
    except RedlineError as exc:
        return [dossier_text.CYCLE_UNAVAILABLE.format(reason=" ".join(str(exc).split()))]


def monthly(store: Any, root: Path, month: str, today: dt.date) -> Frame:
    """The frame of the look back on `month`, seen from `today`."""
    first, last = _month_bounds(month)
    lines = [text.MONTH_HEADER, "", _totals(store, month, first, last)]
    for part in (_capabilities(store, first, last), _cycle(store, today),
                 _calibration(store, first, last), _proofs(store, root, today)):
        if part:
            lines += ["", *part]
    lines += [*_notes(root, weekly=False), dossier_text.FOOTER]
    return Frame(ProactiveKind.MONTHLY, month, "\n".join(lines))
