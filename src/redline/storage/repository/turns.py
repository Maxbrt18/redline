"""An agent turn: its staged commands, applied together or discarded."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from redline.model import commands, ledger
from redline.model import vocabulary as voc
from redline.model.errors import InputError

from ..database import StorageError
from ..schema import (
    conversation_messages,
    conversation_questions,
    observations,
    proactive_markers,
    turn_commands,
)
from ._common import _audit, _jsonable, _uuid
from .cycles import Cycles
from .days import Days
from .proposals import Proposals
from .strava_intake import StravaIntake
from .strength import Strength


@dataclass(frozen=True)
class Submitted:
    """A command either waits for the end of its turn, or was applied with this result."""

    staged: bool
    result: object = None


class TurnCommands(StravaIntake, Strength, Proposals, Days, Cycles):
    def stage_command(self, turn_id: str, command_key: str, kind: str,
                      payload: dict) -> uuid.UUID:
        """Record an intent only if the whole turn remains applicable.

        Each staged command is replayed with the ones before it inside a SAVEPOINT. The
        replay is rolled back before the commit: the domain does not move, but an
        inconsistency returns to the CLI immediately and the faulty command never
        enters the turn. `apply_turn_with_receipts` repeats the check at the final
        commit.
        """
        command_id = uuid.uuid4()
        canonical_payload = _jsonable(payload)
        statement = pg_insert(turn_commands).values(
            id=command_id, turn_id=_uuid(turn_id), command_key=command_key,
            kind=kind, payload=canonical_payload,
        ).on_conflict_do_update(index_elements=[turn_commands.c.command_key], set_={
            "command_key": command_key,
        }).returning(turn_commands.c.id, turn_commands.c.turn_id,
                     turn_commands.c.kind, turn_commands.c.payload)
        with self.database.transaction() as connection:
            row = connection.execute(statement).mappings().one()
            if (row["turn_id"] != _uuid(turn_id) or row["kind"] != kind
                    or row["payload"] != canonical_payload):
                raise StorageError(
                    f"idempotency collision for command {command_key!r}")
            dry_run = connection.begin_nested()
            try:
                self._apply_turn_in(connection, turn_id)
            finally:
                dry_run.rollback()
            return row["id"]

    def preview_command(self, kind: str, payload: dict, *, turn_id: str = "") -> int:
        """Test against the pending commands, keeping no effect.

        The same engine checks the simulation and the application. The SAVEPOINT also
        wraps the temporary command, the audit and the projections. A simulation is not
        a reservation: the application re-checks the state.
        """
        actual_turn_id = turn_id or str(uuid.uuid4())
        with self.database.transaction() as connection:
            preview = connection.begin_nested()
            try:
                connection.execute(turn_commands.insert().values(
                    id=uuid.uuid4(), turn_id=_uuid(actual_turn_id),
                    command_key=f"preview:{uuid.uuid4()}", kind=kind,
                    payload=_jsonable(payload),
                ))
                return self._apply_turn_in(connection, actual_turn_id)
            finally:
                preview.rollback()

    def apply_turn_with_receipts(self, turn_id: str) -> tuple[int, tuple[dict, ...]]:
        """Apply the whole turn in the single canonical transaction, then re-read its receipts.

        Receipts are only released after the commit. A replay keeps the proofs already
        recorded, but its count of new applications stays zero.

        Facts are unconditional. A session, a measurement, a daily state are ground
        truth; the weekly program is a COMPUTATION derived from them. A stale plan must
        never roll back the facts.

        Plan staleness is therefore not a write error: it is a PRESCRIBABILITY VERDICT,
        returned by `VaultRepo.validate_weekly_plan`, which withholds the prescription
        without touching the facts or the conversation.

        What is still rejected here is what this turn writes BADLY: an invalid plan
        revision does not enter the database, because the write itself is faulty.
        """
        with self.database.transaction() as connection:
            applied = self._apply_turn_in(connection, turn_id)
            rows = connection.execute(sa.select(
                turn_commands.c.command_key, turn_commands.c.kind,
                turn_commands.c.payload, turn_commands.c.applied_at,
            ).where(turn_commands.c.turn_id == _uuid(turn_id),
                    turn_commands.c.applied_at.is_not(None))
              .order_by(turn_commands.c.created_at, turn_commands.c.id)).mappings()
            receipts = tuple({
                "command_key": row["command_key"], "kind": row["kind"],
                "payload": row["payload"], "applied_at": row["applied_at"].isoformat(),
            } for row in rows)
        return applied, receipts

    def pending_turn_kinds(self, turn_id: str) -> tuple[str, ...]:
        """The command kinds of a turn not yet applied, in order."""
        with self.database.engine.connect() as connection:
            kinds = connection.execute(sa.select(turn_commands.c.kind).where(
                turn_commands.c.turn_id == _uuid(turn_id),
                turn_commands.c.applied_at.is_(None),
            ).order_by(turn_commands.c.created_at, turn_commands.c.id)).scalars()
            return tuple(dict.fromkeys(kinds))

    def submit(self, kind: str, payload: dict, *, command_key: str, turn_id: str,
               actor: str) -> Submitted:
        """Within a turn, stage the command; outside one, apply it now.

        Both paths go through the same handler with the same canonical payload, so a
        command behaves the same whether the coach or the operator runs it.
        """
        if turn_id:
            self.stage_command(turn_id, command_key, kind, payload)
            return Submitted(staged=True)
        handler = self._handlers().get(kind)
        if handler is None:
            raise StorageError(f"unknown command: {kind}")
        with self.database.transaction() as connection:
            result = self._applied(connection, kind, handler, _jsonable(payload), actor)
            self.validate_revised_in(connection, self._revised_week(kind, payload))
        return Submitted(staged=False, result=result)

    def _handlers(self) -> dict[str, Callable[[Connection, dict, str], object]]:
        return {
            commands.OBSERVATION_ADD: self._apply_observation,
            commands.OBSERVATION_REMOVE: self._apply_observation_remove,
            commands.ACTIVITY_LINK: self._apply_activity_link,
            commands.MEASUREMENT_COMPLETE: self._apply_measurement,
            commands.HR_DOUBT: self._apply_hr_doubt,
            commands.EXPOSURE_UPSERT: self._apply_exposure,
            commands.PLAN_REVISE: self._apply_plan,
            commands.PLAN_PROPOSE: self._apply_proposals,
            commands.DAILY_UPSERT: self._apply_daily,
            commands.CAPABILITY_EVALUATE: self._apply_capability,
            commands.THREAD_UPSERT: self._apply_thread,
            commands.QUESTION_REVIEW: self._apply_question_review,
            commands.QUESTION_ASK: self._apply_question_ask,
            commands.DEADLINE_UPSERT: self._apply_deadline,
            commands.SESSION_START: self._apply_session_start,
            commands.SESSION_MATCH: self._apply_session_match,
            commands.PROACTIVE_ANGLE: self._apply_proactive_angle,
            commands.GEAR_UPSERT: self._apply_gear,
            commands.EFFORT_UPSERT: self._apply_effort,
            commands.BREAK_UPSERT: self._apply_break,
            commands.CYCLE_PROPOSE: self._apply_cycle_propose,
            commands.CYCLE_LEVEL: self._apply_cycle_level,
            commands.CYCLE_DEFER: self._apply_cycle_defer,
            commands.CYCLE_START: self._apply_cycle_start,
            commands.PREDICTION_UPSERT: self._apply_prediction,
            commands.CORRECTION_REGISTER: self._apply_correction,
            commands.PERMIT_SEAL: self._apply_permit_seal,
        }

    @staticmethod
    def _applied(connection: Connection, kind: str,
                 handler: Callable[[Connection, dict, str], object], payload: dict,
                 actor: str) -> object:
        try:
            return handler(connection, dict(payload), actor)
        except (KeyError, TypeError, ValueError) as exc:
            raise StorageError(f"invalid {kind} command: {exc}") from exc

    @staticmethod
    def _revised_week(kind: str, payload: dict) -> list[str]:
        return [payload["week"]] if kind in {commands.PLAN_REVISE, commands.PLAN_PROPOSE} else []

    def validate_revised_in(self, connection: Connection, weeks: list[str]) -> None:
        """Re-read the weeks a write revised: writing an invalid plan is a write fault.

        The state of a week that was not touched is unrelated to the facts just recorded.
        """
        from redline.model import weekly_plan as weekly_plan_model
        for week in weeks:
            plan = self._load_plan_connection(connection, week)
            if plan is None:
                raise StorageError(f"plan {week} missing after its revision")
            try:
                weekly_plan_model.validate(plan)
            except (InputError, KeyError, TypeError, ValueError) as exc:
                raise StorageError(f"revision refused, plan {week} invalid: {exc}") from exc

    def _apply_turn_in(self, connection: Connection, turn_id: str) -> int:
        rows = list(connection.execute(sa.select(turn_commands).where(
            turn_commands.c.turn_id == _uuid(turn_id),
            turn_commands.c.applied_at.is_(None),
        ).order_by(turn_commands.c.created_at, turn_commands.c.id).with_for_update()).mappings())
        rows.sort(key=lambda row: row["kind"] == commands.PLAN_REVISE)
        handlers = self._handlers()
        revised_weeks: list[str] = []
        for row in rows:
            handler = handlers.get(row["kind"])
            if handler is None:
                raise StorageError(f"unknown turn command: {row["kind"]}")
            self._applied(connection, row["kind"], handler, row["payload"], f"turn:{turn_id}")
            revised_weeks += self._revised_week(row["kind"], row["payload"])
            connection.execute(turn_commands.update().where(
                turn_commands.c.id == row["id"]).values(applied_at=sa.func.now()))
        self.validate_revised_in(connection, revised_weeks)
        return len(rows)

    def _apply_observation(self, connection: Connection, payload: dict,
                           actor: str) -> uuid.UUID:
        payload["occurred_on"] = dt.date.fromisoformat(payload["occurred_on"])
        if isinstance(payload.get("started_at"), str):
            payload["started_at"] = dt.datetime.fromisoformat(payload["started_at"])
        return self.add_observation_in(connection, payload, actor=actor)

    def _apply_observation_remove(self, connection: Connection, payload: dict,
                                  actor: str) -> uuid.UUID:
        return self.remove_observation_in(connection, payload["idempotency_key"],
                                          payload["reason"], actor=actor)

    def _apply_activity_link(self, connection: Connection, payload: dict,
                             actor: str) -> object:
        return self.link_activity_in(connection, payload["idempotency_key"],
                              int(payload["strava_activity_id"]), actor=actor)

    def _apply_measurement(self, connection: Connection, payload: dict,
                           actor: str) -> None:
        observation_id = connection.execute(sa.select(observations.c.id).where(
            observations.c.athlete_id == self.athlete_id,
            observations.c.idempotency_key == payload["idempotency_key"],
        )).scalar_one_or_none()
        if observation_id is None:
            raise StorageError(f"unknown observation: {payload["idempotency_key"]}")
        self.complete_measurement_in(
            connection, observation_id, payload["metric"], payload.get("value"),
            zone=payload.get("zone"), unavailable=bool(payload.get("unavailable")),
            actor=actor)

    def _apply_hr_doubt(self, connection: Connection, payload: dict, actor: str) -> None:
        observation_id = connection.execute(sa.select(observations.c.id).where(
            observations.c.athlete_id == self.athlete_id,
            observations.c.idempotency_key == payload["idempotency_key"],
        )).scalar_one_or_none()
        if observation_id is None:
            raise StorageError(f"unknown observation: {payload["idempotency_key"]}")
        self.doubt_hr_in(connection, observation_id, payload["reason"], payload["note"],
                         actor=actor)

    def _apply_exposure(self, connection: Connection, payload: dict,
                        actor: str) -> object:
        return self.upsert_exposure_in(connection, payload, actor=actor)

    def _apply_plan(self, connection: Connection, payload: dict, actor: str) -> dict:
        revision = dict(payload["revision"])
        revision["computed_at"] = dt.datetime.fromisoformat(revision["computed_at"])
        for session in revision.get("sessions", []):
            session["date"] = dt.date.fromisoformat(session["date"])
        for gate in revision.get("gates", []):
            gate["due"] = dt.date.fromisoformat(gate["due"])
        return self.append_plan_revision_in(connection, payload["week"], revision, actor=actor)

    def _apply_proposals(self, connection: Connection, payload: dict, actor: str) -> list[uuid.UUID]:
        return self.add_proposals_in(connection, payload["week"], payload["based_on"],
                                     payload["proposals"], actor=actor)

    def _apply_daily(self, connection: Connection, payload: dict, actor: str) -> None:
        payload["day"] = dt.date.fromisoformat(payload["day"])
        self.put_daily_in(connection, payload, actor=actor)

    def _apply_capability(self, connection: Connection, payload: dict,
                          actor: str) -> bool:
        payload["evaluated_on"] = dt.date.fromisoformat(payload["evaluated_on"])
        return self.add_capability_evaluation_in(connection, payload, actor=actor)

    def _apply_proactive_angle(self, connection: Connection, payload: dict,
                               actor: str) -> None:
        """The angle has nothing to mutate: the command IS the deposit.

        The owner of the delivered angle is `proactive_messages.angle`, and that row only
        exists AFTER the chat delivery, well past the persistence boundary. The turn
        command therefore acts as the instruction: `turn_angle()` re-reads it when the
        trace is written. Applying it acknowledges it, and an abandoned turn takes it
        away, which is the intended behavior.
        """
        if not str(payload.get("angle", "")).strip():
            raise ValueError("angle vide")

    def turn_angle(self, turn_id: str) -> str:
        """The angle deposited by this turn, or the empty string if it deposited none."""
        if not turn_id:
            return ""
        with self.database.transaction() as connection:
            row = connection.execute(sa.select(turn_commands.c.payload).where(
                turn_commands.c.turn_id == _uuid(turn_id),
                turn_commands.c.kind == commands.PROACTIVE_ANGLE,
            ).order_by(turn_commands.c.created_at.desc()).limit(1)).scalar_one_or_none()
        return str((row or {}).get("angle", "")).strip()

    def _apply_question_ask(self, connection: Connection, payload: dict, actor: str) -> None:
        """Declaration only; the markers wait for delivery of the exact text."""
        text = payload.get("text")
        if not isinstance(text, str) or not 3 <= len(text.strip()) <= 500:
            raise ValueError("question expected between 3 and 500 characters")
        cells = payload.get("cells", [])
        if not isinstance(cells, list) or len(cells) > 3:
            raise ValueError("cells expects at most three declarative keys")
        for key in cells:
            if not isinstance(key, str):
                raise ValueError("text cell key expected")
            day, kind, column = key.split(":", 2)
            dt.date.fromisoformat(day)
            if not kind or ledger.column_base(column) not in ledger.DECLARED_COLUMNS:
                raise ValueError("invalid declarative cell")

    def _apply_question_review(self, connection: Connection, payload: dict, actor: str) -> None:
        question_id, answer_id = _uuid(payload["question_id"]), _uuid(payload["answer_id"])
        status, note = payload["status"], payload["note"]
        if status not in {"open", "deferred", "answered", "expired"}:
            raise ValueError("unknown question state")
        if not isinstance(note, str) or not 1 <= len(note.strip()) <= 500:
            raise ValueError("review note expected between 1 and 500 characters")
        follow_up = payload.get("follow_up_on")
        if follow_up and not isinstance(follow_up, dt.date):
            follow_up = dt.date.fromisoformat(follow_up)
        if follow_up and status != "deferred":
            raise ValueError("a resume date requires deferred")
        question = connection.execute(sa.select(conversation_questions).where(
            conversation_questions.c.id == question_id).with_for_update()).mappings().one_or_none()
        answer = connection.execute(sa.select(conversation_messages).where(
            conversation_messages.c.id == answer_id)).mappings().one_or_none()
        if not question or not answer or answer["role"] != "athlete":
            raise ValueError("athlete question or message not found")
        if answer["psid"] != question["psid"] or answer["created_at"] < question["asked_at"]:
            raise ValueError("the answer cannot belong to this question")
        connection.execute(conversation_questions.update().where(
            conversation_questions.c.id == question_id).values(
                status=status, review_note=note, follow_up_on=follow_up,
                candidate_answer_message_id=answer_id,
                resolved_at=(dt.datetime.now(dt.UTC) if status in {"answered", "expired"} else None)))
        _audit(connection, actor, "question.reviewed", "question", question_id,
               {"answer_id": str(answer_id), "status": status, "note": note,
                "follow_up_on": follow_up.isoformat() if follow_up else None})
    def _apply_thread(self, connection: Connection, payload: dict, actor: str) -> None:
        payload["opened_on"] = dt.date.fromisoformat(payload["opened_on"])
        if payload.get("follow_up_on"):
            payload["follow_up_on"] = dt.date.fromisoformat(payload["follow_up_on"])
        self.add_thread_in(connection, payload, actor=actor)

    def _apply_deadline(self, connection: Connection, payload: dict, actor: str) -> None:
        payload["due_on"] = dt.date.fromisoformat(payload["due_on"])
        for key in ("starts_on", "ends_on", "completed_on"):
            if payload.get(key) and isinstance(payload[key], str):
                payload[key] = dt.date.fromisoformat(payload[key])
        self.add_deadline_in(connection, payload, actor=actor)

    def _apply_session_start(self, connection: Connection, payload: dict,
                             actor: str) -> None:
        payload["declared_at"] = dt.datetime.fromisoformat(payload["declared_at"])
        self.declare_session_start_in(connection, payload, actor=actor)

    def _apply_session_match(self, connection: Connection, payload: dict,
                             actor: str) -> None:
        self.match_session_in(connection, payload["session_key"],
                              int(payload["strava_activity_id"]), actor=actor)

    def _apply_gear(self, connection: Connection, payload: dict, actor: str) -> None:
        self.upsert_gear_in(connection, payload, actor=actor)

    def _apply_effort(self, connection: Connection, payload: dict, actor: str) -> None:
        payload["done_on"] = dt.date.fromisoformat(str(payload["done_on"]))
        self.upsert_effort_in(connection, payload, actor=actor)

    def _apply_cycle_propose(self, connection: Connection, payload: dict,
                             actor: str) -> str:
        from redline.model import cycles as cycle_model
        now = dt.datetime.now(dt.UTC)
        expires = dt.datetime.fromisoformat(payload["expires_at"])
        version = self.propose_cycle_in(connection, cycle_model.from_payload(payload["trame"]),
                                        payload["decision"], payload["race_key"], expires,
                                        fallen=payload.get("fallen") or (), actor=actor)
        self.offer_cycle_in(connection, version, payload["race"], expires, now)
        return str(version.id)

    def _apply_cycle_defer(self, connection: Connection, payload: dict, actor: str) -> str:
        """The candidate the coach waits for: a marker the plan review reads, which the
        purge never removes, and the decision in the audit."""
        from redline.model import cycle_transitions
        key = cycle_transitions.deferral_key(payload["race_key"], payload["week"])
        connection.execute(pg_insert(proactive_markers).values(
            marker_key=key).on_conflict_do_nothing())
        _audit(connection, actor, "cycle.deferred", "plan_review", uuid.uuid5(
            uuid.NAMESPACE_URL, key), payload)
        return key

    def _apply_cycle_start(self, connection: Connection, payload: dict, actor: str) -> None:
        self.declare_start_in(connection, payload, actor=actor)

    def _apply_cycle_level(self, connection: Connection, payload: dict, actor: str) -> str:
        from redline.model import cycles as cycle_model
        version = self.apply_transition_in(
            connection, cycle_model.from_payload(payload["trame"]), voc.CycleCause.LEVEL_CHANGE,
            level=voc.GeneralLevel(payload["level"]), actor=actor)
        self.announce_cycle_in(connection, version, dt.datetime.now(dt.UTC))
        return str(version.id)

    def _apply_break(self, connection: Connection, payload: dict, actor: str) -> None:
        for key in ("starts_on", "ends_on"):
            payload[key] = dt.date.fromisoformat(str(payload[key]))
        self.upsert_break_in(connection, payload, actor=actor)

    def _apply_prediction(self, connection: Connection, payload: dict, actor: str) -> None:
        if payload.get("due_on") and isinstance(payload["due_on"], str):
            payload["due_on"] = dt.date.fromisoformat(payload["due_on"])
        self.upsert_prediction_in(connection, payload, actor=actor)

    def _apply_permit_seal(self, connection: Connection, payload: dict, actor: str) -> None:
        self.seal_permit_choice_in(connection, payload, actor=actor)

    def _apply_correction(self, connection: Connection, payload: dict, actor: str) -> None:
        self.register_correction_in(connection, payload, actor=actor)

    def discard_turn(self, turn_id: str) -> int:
        with self.database.transaction() as connection:
            result = connection.execute(turn_commands.delete().where(
                turn_commands.c.turn_id == _uuid(turn_id),
                turn_commands.c.applied_at.is_(None)))
            return result.rowcount
