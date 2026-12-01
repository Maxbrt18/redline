"""Obsidian/Git projections, regenerable from PostgreSQL."""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

import sqlalchemy as sa

from redline.model import iso_week, strength_log, vault_layout, weekly_plan
from redline.model.errors import StorageError
from redline.model.views import apply as apply_view

from .repository import OperationalStore


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _csv(path: Path, columns, rows) -> None:
    """Write a projected CSV atomically; the single path shared by all CSV projections.

    `csv` escapes commas and quotes in a free-text note, so rows are never concatenated
    by hand.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    _atomic(path, buffer.getvalue())


def project_daily(store: OperationalStore, root: Path) -> None:
    _csv(root / vault_layout.DAILY_CSV,
         ("date", "sleep", "life_load", "desire", "note"),
         [[row["checked_on"].isoformat(), row["sleep"] or "", row["life_load"] or "",
           row["desire"] or "", row["note"] or ""] for row in store.daily_rows()])


def project_instruments(store: OperationalStore, root: Path) -> None:
    path = root / vault_layout.INSTRUMENTS_CSV
    fields = ("iso_week", "reviewed_on", "cmj_cm", "calf_right_straight",
              "calf_left_straight", "calf_right_bent", "calf_left_bent", "enjoyment",
              "canary_pain", "pain_calibration_gap", "hr_calibration_gap", "sleep",
              "life_load", "note")
    _csv(path, ("week", *fields[1:]),
         [[row[field] if row[field] is not None else "" for field in fields]
          for row in store.weekly_instrument_rows()])


def _strength_row(session: dict, exercise: dict) -> list:
    sides: dict[str, list[str]] = {"both": [], "right": [], "left": []}
    for series in exercise["sets"]:
        sides[series["side"]].append(str(series["repetitions"]))
    values = {
        "date": session["performed_on"].isoformat(), "sid": session["session_key"],
        "workout": session["workout"] or "", "slug": exercise["exercise_slug"],
        "both": "|".join(sides["both"]), "right": "|".join(sides["right"]),
        "left": "|".join(sides["left"]),
        "score": "" if exercise["difficulty"] is None else str(exercise["difficulty"]),
        "skipped": strength_log.YES if exercise["skipped"] else "",
        "status": exercise.get("status") or "",
        "completed_slots": exercise.get("completed_slots") if exercise.get("completed_slots") is not None else "",
        "note": exercise.get("note", ""),
    }
    return [values[column] for column in strength_log.COLUMNS]


def project_strength(store: OperationalStore, root: Path) -> None:
    _csv(root / vault_layout.STRENGTH_LOG_CSV, strength_log.COLUMNS,
         [_strength_row(session, exercise) for session in store.strength_history()
          for exercise in session["exercises"]])


def _plan_projections(store: OperationalStore, root: Path):
    """What PostgreSQL says each program block must contain.

    Single source of the list: `project_plans` writes it, `plan_drift` checks it. Two
    copies of this loop would eventually disagree about which files they cover.
    """
    for path in sorted((root / vault_layout.JOURNAL).glob("20??-w??.md")):
        plan = store.load_plan(path.stem.upper())
        if plan:
            yield path, weekly_plan.render_journal(plan)
    plan = store.load_plan(iso_week.of(dt.date.today()))
    # `.exists()` like the glob above: a projection targets a file that EXISTS.
    # Without this guard `plan_drift` would read a missing path and crash instead of
    # reporting drift.
    hot_cache = root / vault_layout.HOT_CACHE
    if plan and hot_cache.exists():
        yield hot_cache, weekly_plan.render_hot_cache(plan)


def ensure_journals(store: OperationalStore, root: Path,
                    today: dt.date | None = None) -> list[Path]:
    """Create the journal for the current and next week when a program exists.

    A projection targets an existing file (see `_plan_projections`): without a journal
    the program would stay invisible in Obsidian. An existing file is never rewritten.
    """
    day = today or dt.date.today()
    created = []
    for week in (iso_week.of(day), iso_week.of(day + dt.timedelta(days=7))):
        path = root / vault_layout.journal(week)
        if path.exists() or store.load_plan(week) is None:
            continue
        _atomic(path, weekly_plan.journal_skeleton(week, day))
        created.append(path)
    return created


def project_plans(store: OperationalStore, root: Path) -> None:
    ensure_journals(store, root)
    for path, content in _plan_projections(store, root):
        apply_view(path, weekly_plan.BLOCK, content)


def plan_drift(store: OperationalStore, root: Path) -> list[str]:
    """Program blocks that no longer match PostgreSQL, without rewriting anything.

    A check that silently repairs is not a check.
    """
    return [str(path.relative_to(root))
            for path, content in _plan_projections(store, root)
            if apply_view(path, weekly_plan.BLOCK, content, check=True)]


def project_cycle(store: OperationalStore, root: Path) -> None:
    """The cycle version in force, as `coaching/current-plan.md`; left as it is before the
    first version. A note written by hand there (one without the projection's header) is
    kept aside first (`CURRENT_PLAN_KEPT`), never overwritten; with one kept already, the
    projection waits for an operator."""
    from redline.coach.fr import cycle as text
    from redline.coach.fr import session_labels
    from redline.model import prescription, session_types
    from redline.model import race as race_model
    version = store.active_cycle()
    if version is None:
        return
    race = next((race for race in race_model.typed(store) if race.key == version.race_key),
                None) if version.race_key else None
    weeks = [(week.label, str(week.phase), week.deload, week.volume_km, week.long_run_km,
              week.qualities, "; ".join(
                  f"[{key.position}] {session_labels.name(key.workout)}"
                  + (f" {key.dose}" if key.dose is not None else "")
                  + (" " + text.BLOCKS_JOINED.join(prescription.blocks_of(
                      {"blocks": session_types.payload(key.blocks)}))
                     if key.blocks is not None else "")
                  for key in version.keys_of(week.label)))
             for week in version.trame.weeks]
    path, kept = root / vault_layout.CURRENT_PLAN, root / vault_layout.CURRENT_PLAN_KEPT
    if path.is_file() and not path.read_text(encoding="utf-8").startswith(text.NOTE_HEADER):
        if kept.exists():
            raise StorageError(f"{vault_layout.CURRENT_PLAN} was written by hand and "
                               f"{vault_layout.CURRENT_PLAN_KEPT} already exists: merge them")
        os.replace(path, kept)
    _atomic(path, text.note(
        str(version.kind), str(version.level or ""), version.version, str(version.cause),
        weeks, (race.name, race.on) if race is not None else None))


def plan_view_count(store: OperationalStore, root: Path) -> int:
    """How many program blocks exist: the count a check is allowed to cite."""
    return sum(1 for _ in _plan_projections(store, root))


def project_all(store: OperationalStore, root: Path,
                *, finalize: Callable[[], None] | None = None) -> None:
    # Session lock: the Mac, the VPS and the Git hook never interleave two generations.
    # The outbox stays unacknowledged if a single file fails.
    with store.database.engine.connect() as lock_connection:
        lock_connection.execute(sa.text(
            "SELECT pg_advisory_lock(hashtext('redline:obsidian-projector'))"))
        try:
            token = store.projection_token()
            project_daily(store, root)
            project_instruments(store, root)
            project_strength(store, root)
            project_plans(store, root)
            project_cycle(store, root)
            if finalize is not None:
                finalize()
            store.mark_projected(token)
        finally:
            lock_connection.execute(sa.text(
                "SELECT pg_advisory_unlock(hashtext('redline:obsidian-projector'))"))
