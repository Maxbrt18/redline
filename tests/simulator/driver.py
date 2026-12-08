"""Lives one fictional profile day by day against the real planner, on PostgreSQL.

Each day: the planner's pass at 00:10 (transitions, plan reviews, the week's draft), the
morning trace, the planned sessions run at 18:00 as the execution model says, the coach's
Sunday review at 20:30 (the engine's draft submitted as the next week's revision, with the
challenged `increase` prediction a rise needs), the planner's pass at 23:30 (missed
sessions, the day's transitions). The coach's LLM turns are replaced by fixed policies;
nothing else is mocked. The invariants are checked each Monday after the first pass and
each Sunday after the review (`invariants`).
"""

from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import sqlalchemy as sa
import time_machine

from redline.analysis import review_frame, weekly_draft
from redline.cli import cycle as cycle_cli
from redline.cli import ledger_add
from redline.model import commands, cycle_templates, iso_week, paths
from redline.model import plan_generator as generator
from redline.model import race as race_model
from redline.model import vocabulary as voc
from redline.model.local_time import zone
from redline.model.week_settings import WeekSettings
from redline.model.weekly_plan import active as active_revision
from redline.model.weekly_plan import week_rises
from redline.service import plan_revision
from redline.service.postgres_state import PostgresStateStore
from redline.storage.database import Database
from redline.storage.repository import OperationalStore

from . import clock, invariants
from .profiles import START, Event, EventKind, Profile, Race

#: The watched zone of the fictional instance (`[[injuries]]` in its redline.toml).
ZONE = "knee"
#: Fictional paces (s/km), RPE and heart rates by workout: what a run is recorded with.
PACE = {"easy": 375, "long": 370, "strides": 365, "threshold": 300, "race-pace": 290,
        "mixed": 300, "vo2": 290, "hills": 330, "cadence": 360, "race": 280,
        "first-threshold": 330, "test": 340}
RPE = {"easy": 2, "long": 4, "strides": 3, "threshold": 6, "race-pace": 7, "mixed": 7,
       "vo2": 8, "hills": 7, "cadence": 3, "race": 9, "first-threshold": 4}
HR = {"easy": 140, "long": 143, "threshold": 162, "mixed": 163, "vo2": 166, "race": 172}
#: Strava ids of simulated activities start here, far above any real one.
STRAVA_BASE = 9_000_000_000_000
#: The distance a session states neither as distance nor duration is run at.
DEFAULT_KM = 8.0


@dataclass(frozen=True)
class Finding:
    day: dt.date
    invariant: str
    detail: str

    @property
    def week(self) -> str:
        return iso_week.of(self.day)


class Simulation:
    """One profile lived `weeks` weeks from START. `url` is the service's database, `admin`
    the role that may move the database's clock."""

    def __init__(self, profile: Profile, url: str, admin: sa.Engine, weeks: int) -> None:
        self.profile, self.weeks, self.admin = profile, weeks, admin
        self.rng = random.Random(profile.seed)
        self.db = Database(url, application_name=f"sim-{profile.slug}")
        self.state = PostgresStateStore(self.db)
        self.store = OperationalStore(self.db)
        self.vault = paths.vault_root()
        self.traveller: Any = None
        self.lines: list[str] = []
        self.findings: list[Finding] = []
        self.counter = 0
        self.today = START
        self.end = START + dt.timedelta(weeks=weeks)
        self.weeks_seen: dict[str, dict] = {}
        self.versions_seen: set = set()
        self.ran_planned: set[dt.date] = set()
        self.races_run: list[Race] = []
        self.pending: set[str] = set()
        self.digest = ""

    # ------------------------------------------------------------------ plumbing

    def note(self, line: str) -> None:
        self.lines.append(line)

    def at(self, day: dt.date, hour: int, minute: int = 0) -> dt.datetime:
        local = dt.datetime.combine(day, dt.time(hour, minute), zone())
        if self.traveller is not None:
            self.traveller.stop()
        self.traveller = time_machine.travel(local, tick=False)
        self.traveller.start()
        clock.move(self.admin, local)
        return local

    def query(self, sql: str, **params) -> list[dict]:
        with self.db.engine.connect() as connection:
            return [dict(row) for row in connection.execute(sa.text(sql), params).mappings()]

    def submit(self, kind: str, payload: dict, actor: str = "sim"):
        self.counter += 1
        return self.store.submit(
            kind, payload, turn_id="", actor=actor,
            command_key=f"sim:{kind}:{self.counter}:{commands.digest(payload)}")

    def finding(self, day: dt.date, invariant: str, detail: str) -> None:
        self.findings.append(Finding(day, invariant, detail))
        self.note(f"  !! [{invariant}] {detail}".replace("\n", " | "))

    def violated(self) -> set[str]:
        return {found.invariant for found in self.findings}

    # ------------------------------------------------------------------ set-up

    def setup(self) -> None:
        profile = self.profile
        since = START - dt.timedelta(weeks=profile.history_weeks + 4)
        self.at(since, 9)
        for weekday in profile.days_off:
            self.store.add_habit({"weekday": weekday, "starts_on": since, "kind": "off"},
                                 actor="sim")
        if profile.runs_per_week is not None:
            self.store.set_week_settings(since, WeekSettings(profile.runs_per_week),
                                         actor="sim")
        for race in profile.races:
            self.upsert_race(race)
        # The history: the profile's weekly volume, its long run on Sunday and the rest in
        # easy runs on its open days, none in its gap nor in a declared break.
        open_days = [day for day in range(1, 8) if day not in profile.days_off]
        easy_days = [day for day in open_days if day != 7][
            :max(1, (profile.runs_per_week or len(open_days)) - 1)]
        easy_km = round((profile.history_km - profile.history_long_km) / len(easy_days), 1)
        for back in range(profile.history_weeks, profile.history_gap_weeks, -1):
            monday = START - dt.timedelta(weeks=back)
            if any(event.kind == EventKind.BREAK
                   and START + dt.timedelta(days=event.day) <= monday
                   <= START + dt.timedelta(days=event.day + event.days)
                   for event in profile.events):
                continue
            for weekday in easy_days:
                self.ledger(monday + dt.timedelta(days=weekday - 1), "easy", easy_km)
            self.ledger(monday + dt.timedelta(days=6), "long", profile.history_long_km)
        for event in profile.events:
            if event.day < 0:
                self.apply_event(event)

    def upsert_race(self, race: Race, state: str = "active") -> None:
        context: dict = {"distance_km": race.distance_km, "terrain": race.terrain}
        if race.dplus_m:
            context["dplus_m"] = race.dplus_m
        if race.firsts:
            context["firsts"] = list(race.firsts)
        self.submit(commands.DEADLINE_UPSERT, {
            "deadline_key": race.key, "due_on": race.on, "item": race.key,
            "fact_owner": "athlete/goals.md", "kind": "race", "priority": race.priority,
            "race_state": state, "context": context})

    def apply_event(self, event: Event) -> None:
        day = START + dt.timedelta(days=event.day)
        if event.kind == EventKind.BREAK:
            self.submit(commands.BREAK_UPSERT, {
                "break_key": f"break-{day}", "starts_on": day,
                "ends_on": day + dt.timedelta(days=event.days), "note": "simulated break"})
        elif event.kind == EventKind.DROP_RACE and event.race is not None:
            self.upsert_race(event.race, voc.RaceState.CANCELLED)
        elif event.kind == EventKind.ADD_RACE and event.race is not None:
            self.upsert_race(event.race)
        self.note(f"  event {event.kind} {event.race.key if event.race else ''}")

    # ------------------------------------------------------------------ the athlete

    def ledger(self, day: dt.date, kind: str, km: float, *, rpe: float | None = None,
               pain: float = 0.0, session_key: str = "") -> None:
        seconds = int(km * PACE.get(kind, PACE["easy"]))
        effort = rpe if rpe is not None else RPE.get(kind, RPE["strides"])
        raw = {"date": day.isoformat(), "type": kind, "km": f"{km:.2f}",
               "time": f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}",
               "hr_avg": str(HR.get(kind, HR["easy"])), "rpe": f"{min(10, max(1, effort)):g}",
               "enjoyment": "4", "note": "simulated"}
        self.counter += 1
        key = f"sim:{self.profile.slug}:{day}:{self.counter}"
        if session_key:
            # A run the watch brought: matched to its planned session through its Strava
            # id and its start, as the activity pipeline does.
            strava = STRAVA_BASE + int(day.strftime("%Y%m%d")) * 100 + self.counter % 100
            raw["strava"] = str(strava)
            key = f"strava:{strava}"
        ledger_add._write(self.store, raw, {ZONE: f"{pain:g}"}, key,
                          start_local=f"{day.isoformat()}T18:00:00" if session_key else "",
                          session_key=session_key)

    def wake(self, day: dt.date, value: float) -> None:
        raw = {"date": day.isoformat(), "type": "wake-trace", "note": "simulated"}
        ledger_add._write(self.store, raw, {ZONE: f"{value:g}"},
                          f"sim:{self.profile.slug}:wake:{day}")

    def pain_on(self, day: dt.date) -> float:
        offset = (day - START).days
        for first, values in self.profile.execution.pain:
            if first <= offset < first + len(values):
                return float(values[offset - first])
        return 0.0

    def ill_on(self, day: dt.date) -> bool:
        offset = (day - START).days
        return any(first <= offset < first + days
                   for first, days in self.profile.execution.illness)

    def session_km(self, session: dict) -> float:
        km = session.get("distance_target_km")
        if km:
            return float(km)
        minutes = session.get("duration_cap_min") or session.get("duration_min")
        if minutes:
            return round(float(minutes) * 60 / PACE.get(session["workout"], PACE["easy"]), 2)
        return DEFAULT_KM

    def current_races(self) -> list[Race]:
        races = {race.key: race for race in self.profile.races}
        for event in self.profile.events:
            if event.race is None or START + dt.timedelta(days=event.day) > self.today:
                continue
            if event.kind == EventKind.DROP_RACE:
                races.pop(event.race.key, None)
            elif event.kind == EventKind.ADD_RACE:
                races[event.race.key] = event.race
        return list(races.values())

    def run_day(self, day: dt.date) -> None:
        week = iso_week.of(day)
        races = {race.on: race for race in self.current_races()}
        if day in races:
            race = races[day]
            self.ledger(day, "race", race.distance_km, rpe=RPE["race"],
                        session_key=f"{week}:{week.lower()}-race")
            self.upsert_race(race, voc.RaceState.RUN)
            self.races_run.append(race)
            self.note(f"  race {race.key} run ({race.distance_km} km)")
            return
        plan = self.store.load_plan(week)
        if plan is None:
            return
        execution = self.profile.execution
        for session in active_revision(plan)["sessions"]:
            if session["date"] != day.isoformat() or session.get("status") != "planned":
                continue
            if session.get("workout") == "race":
                # The race is run on its own day, never on the day a plan puts it.
                self.finding(day, "I23", f"{week}: race session {session['id']} dated "
                                         f"{session['date']}, race on "
                                         f"{', '.join(str(on) for on in races) or '?'}")
                continue
            if self.ill_on(day):
                self.note(f"  ill: skips {session['id']}")
                continue
            if self.rng.random() < execution.miss:
                self.note(f"  skips {session['id']} ({session['workout']})")
                continue
            if session["kind"] == "strength":
                with self.db.transaction() as connection:
                    self.store._add_strength_session_in(connection, {
                        "session_key": f"sim:{week}:{session['id']}", "performed_on": day,
                        "workout": session.get("routine"), "duration_minutes": 30,
                        "note": "simulated", "exercises": []}, actor="sim")
                continue
            if session["kind"] not in invariants.RUNS:
                continue
            share = execution.compliance + self.rng.uniform(-1, 1) * execution.compliance_spread
            km = round(self.session_km(session) * share, 2)
            pain = self.pain_on(day)
            self.ran_planned.add(day)
            if session["kind"] == "test":
                # No ledger line can settle a test: it is run as an unplanned run with its
                # two efforts declared, the only way the athlete has.
                self.ledger(day, "easy", km, pain=pain)
                self.efforts(day)
                self.note("  test run as an unplanned easy run, efforts declared")
                continue
            self.ledger(day, session["workout"], km,
                        rpe=RPE.get(session["workout"], RPE["strides"]) + execution.rpe_bias,
                        pain=pain, session_key=f"{week}:{session['id']}")
            self.note(f"  ran {session['id']} {session['workout']} {km} km")

    def efforts(self, day: dt.date) -> None:
        """The two all-out efforts of a test, from the profile's critical speed."""
        for metres in (1200, 3600):
            seconds = (metres - self.profile.dprime_m) / self.profile.cs_mps
            self.submit(commands.EFFORT_UPSERT, {
                "effort_key": f"test-{day}-{metres}", "done_on": day,
                "distance_km": metres / 1000, "duration_s": round(seconds),
                "terrain": "flat", "kind": "test", "note": "simulated test"})

    # ------------------------------------------------------------------ the coach

    def tick(self, day: dt.date, label: str) -> list[dict]:
        before = {row["job_key"] for row in self.query("SELECT job_key FROM redline.proactive_jobs")}
        try:
            self.state.materialize_intelligence(dt.datetime.now(zone()))
        except Exception as error:
            self.finding(day, "planner-pass", f"{label}: {type(error).__name__}: {error}")
        jobs = [row for row in self.query(
            "SELECT job_key, kind FROM redline.proactive_jobs WHERE status = 'pending'")
            if row["job_key"] not in before]
        for job in jobs:
            self.note(f"  job {label}: {job['kind']} {job['job_key']}")
        return jobs

    def close_jobs(self) -> None:
        with self.db.engine.begin() as connection:
            connection.execute(sa.text(
                "UPDATE redline.proactive_jobs SET status = 'done', completed_at = now(), "
                "attempts = attempts + 1 WHERE status = 'pending'"))

    def plan_review(self, day: dt.date) -> None:
        """The coach's policy: the profile's candidate the week it starts; a replan
        proposes the candidate in force again; a start already passed takes the candidate
        that starts now, else the shortest window. The athlete takes it at 12:15."""
        goal = race_model.active_goal(self.store)
        if goal is None or goal.goal is None:
            self.note("  plan review without a goal")
            return
        active = self.store.active_cycle()
        template = cycle_templates.load(self.vault).preparation_for(goal.goal.distance_km,
                                                                    goal.goal.terrain)
        if template is None:
            self.finding(day, "plan-review", f"no preparation template for {goal.key}")
            return
        starts = generator.candidate_starts(template, goal.on)
        upcoming = iso_week.shift(iso_week.of(day), 1)
        policy = self.profile.policy
        if active is not None and active.kind == voc.CycleKind.PREPARATION:
            choice = active.trame.candidate or policy
        elif starts.get(policy) == upcoming:
            choice = policy
        elif starts.get(policy, upcoming) < upcoming:
            choice = next((slug for slug, start in starts.items() if start == upcoming),
                          min(starts, key=lambda slug: (starts[slug] < upcoming, starts[slug])))
        else:
            self.note(f"  coach declines: {policy} starts {starts.get(policy)}")
            return
        args = SimpleNamespace(command="propose", candidate=choice, peak_km=None, decision={
            "by": "judgment", "alternatives": [
                {"option": slug, "rejected_because": "simulated coach policy"}
                for slug in starts if slug != choice]})
        try:
            cycle_cli._write(self.store, args, day)
        except Exception as error:
            self.finding(day, "plan-review", f"propose {choice}: {type(error).__name__}: {error}")
            return
        self.note(f"  coach proposes {choice}")
        self.at(day, 12, 15)
        proposal = self.store.open_cycle_proposal(dt.datetime.now(dt.UTC))
        if proposal is None:
            self.finding(day, "plan-review", "the proposal written is not open")
            return
        self.state.take_cycle(proposal.id)
        self.note(f"  athlete takes {choice}")

    def sunday_review(self, day: dt.date) -> None:
        week = iso_week.of(day)
        upcoming = iso_week.shift(week, 1)
        try:
            review_frame.weekly(self.store, self.vault, "simulated", week, day)
        except Exception as error:
            self.finding(day, "dossier", invariants.described(error))
        if (iso_week.monday(upcoming) - START).days // 7 in self.profile.review_missed:
            self.note(f"  review of {upcoming} not run")
            return
        if self.store.load_plan(upcoming) is not None:
            return
        found = weekly_draft.frame(self.store, upcoming, day)
        if found is None:
            self.note(f"  no draft frame for {upcoming}")
            return
        stamp = dt.datetime.now(zone()).isoformat(timespec="seconds")
        draft = weekly_draft.draft(found, stamp)
        revision = {**draft, "decision": {"by": voc.Decider.ENGINE, "alternatives": []}}
        before = self.store.load_plan(week)
        rises = week_rises(active_revision(before) if before else None, draft)
        if rises:
            self.increase(upcoming)
        try:
            _, current = plan_revision.checked(self.store, upcoming, revision, None,
                                               stamp=stamp, warn=lambda _: None, engine=True)
            self.store.submit(commands.PLAN_REVISE, {"week": upcoming, "revision": current},
                              turn_id="", command_key=f"plan:{upcoming}:r1", actor="review")
        except Exception as error:
            self.finding(day, "draft-refused", f"{upcoming}: {type(error).__name__}: {error}")
            return
        self.note(f"  review writes {upcoming}: {len(current['sessions'])} sessions, "
                  f"{current.get('volume_target_km')} km" + (f"; rises {rises}" if rises else ""))

    def increase(self, upcoming: str) -> None:
        """The prediction a rise needs, created and challenged as the coach's turn does."""
        key = f"increase-{upcoming.lower()}"
        self.submit(commands.PREDICTION_UPSERT, {
            "prediction_key": key, "operation": "create", "domain": "corps",
            "statement": f"The rise of {upcoming} passes without pain", "probability": 0.7,
            "due_on": iso_week.sunday(upcoming) + dt.timedelta(days=1),
            "direction": "increase"})
        self.submit(commands.PREDICTION_UPSERT, {
            "prediction_key": key, "operation": "challenge",
            "challenge": "Counter-reading: a rise within the cycle's bounds"})

    # ------------------------------------------------------------------ one day

    def live(self, day: dt.date) -> None:
        self.today = day
        self.note(f"\n## {day} {day.strftime('%a')} {iso_week.of(day)}")
        for event in self.profile.events:
            if START + dt.timedelta(days=event.day) == day:
                self.at(day, 0, 5)
                self.apply_event(event)
        self.at(day, 0, 10)
        for job in self.tick(day, "0010"):
            if job["kind"] == "plan_review":
                self.at(day, 7, 30)
                self.plan_review(day)
                self.at(day, 12, 20)
                self.tick(day, "1220")
        self.close_jobs()
        self.at(day, 7, 0)
        self.wake(day, self.pain_on(day))
        if day.weekday() == 0:
            invariants.monday(self, day)
        else:
            invariants.late(self, day)
        self.at(day, 18, 0)
        self.run_day(day)
        if day.weekday() == 6:
            self.at(day, 20, 30)
            self.sunday_review(day)
            invariants.sunday(self, day)
        self.at(day, 23, 30)
        self.tick(day, "2330")
        self.close_jobs()

    def run(self) -> Simulation:
        errors = invariants.Errors(self)
        invariants.LOGGER.addHandler(errors)
        try:
            self.at(START - dt.timedelta(days=1), 9)
            self.setup()
            # The takeover happens on the Sunday before START: a transition starts with
            # the week after the day it is written, so the first week lived has its cycle.
            self.today = START - dt.timedelta(days=1)
            self.at(self.today, 0, 10)
            self.tick(self.today, "warm-up")
            self.at(self.today, 20, 30)
            self.sunday_review(self.today)
            self.close_jobs()
            day = START
            while day < self.end:
                self.live(day)
                day += dt.timedelta(days=1)
            invariants.final(self)
            self.digest = invariants.digest(self)
        finally:
            invariants.LOGGER.removeHandler(errors)
            if self.traveller is not None:
                self.traveller.stop()
        return self

    def write(self, out: Path) -> None:
        """The day-by-day log and the findings, to read a campaign."""
        out.mkdir(parents=True, exist_ok=True)
        (out / "log.md").write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        (out / "findings.json").write_text(json.dumps(
            [{"day": found.day.isoformat(), "week": found.week, "invariant": found.invariant,
              "detail": found.detail} for found in self.findings], indent=1), encoding="utf-8")
