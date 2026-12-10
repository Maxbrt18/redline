"""The service's durable state: sessions, queues, claims and atomic quotas."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import logging
import math
import re
import time
import uuid
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy import RowMapping
from sqlalchemy.dialects.postgresql import insert as pg_insert

from redline.analysis import (
    calibration,
    cycle_choice,
    cycle_inputs,
    cycle_review,
    ledger,
    pain_rules,
    plan_horizon,
    triggered_deload,
    weekly_draft,
)
from redline.analysis import signals as signal_model
from redline.coach.fr import relationship as wording
from redline.coach.fr import signals as signal_wording
from redline.model import calibration as calibration_model
from redline.model import (
    commands,
    cycle_templates,
    cycle_transitions,
    hypotheses,
    iso_week,
    local_time,
    paths,
    rulebook,
    session_types,
)
from redline.model import efforts as effort_model
from redline.model import plan_generator as generator
from redline.model import race as race_model
from redline.model import vocabulary as voc
from redline.model.errors import RedlineError, StorageError
from redline.model.schema import SchemaError
from redline.model.vocabulary import (
    CycleState,
    DeadlineStatus,
    Desire,
    MeasurementState,
    ThreadStatus,
)
from redline.service import plan_revision
from redline.storage.database import Database
from redline.storage.repository import ATHLETE, CORRECTION_ANNOUNCE_WINDOW, OperationalStore
from redline.storage.schema import (
    agent_calls,
    agent_sessions,
    agent_turns,
    athlete_activity_states,
    coach_predictions,
    conversation_messages,
    conversation_questions,
    conversation_threads,
    correction_deliveries,
    daily_checkins,
    deadlines,
    delivery_debts,
    gear_items,
    handoffs,
    inbound_activity_states,
    inbound_messages,
    messenger_message_refs,
    observation_metrics,
    observations,
    outbound_deliveries,
    patience_notifications,
    planned_sessions,
    proactive_delivery_budgets,
    proactive_jobs,
    proactive_markers,
    session_cycles,
    strength_session_links,
    strength_sessions,
    turn_commands,
    turn_scopes,
    weekly_plans,
)

from . import strength
from .agent import AgentCall, TurnIdentity
from .attachments import safe_conversation_label
from .config import Config
from .race_countdown import compile_deadline
from .relationship import SERVICE_LINE_PREFIXES, question_fingerprint, render_memory
from .state import Disposition, ProactiveState, StateStore

JOB_KEEP = 100
#: The markers of the forecasts written, by anchor (`plan_horizon.anchor`).
FORECAST_PREFIX = "plan-horizon:"
#: The markers of the weeks whose engine draft was refused, by ISO week: logged once.
ENGINE_DRAFT_PREFIX = "engine-draft-refused:"

log = logging.getLogger("redline")


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{4,}", text.lower()))


def _at(epoch: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(epoch, tz=dt.UTC)


def _epoch(value: dt.datetime | None) -> float:
    return value.timestamp() if value else 0.0


class PostgresStateStore(StateStore):
    def __init__(self, database: Database) -> None:
        self.database = database
        self.proactive = PostgresProactiveState(self)

    def register_turn(self, turn_id: str, psid: str) -> None:
        """Bind the history read to this turn without exposing the PSID to the shell."""
        with self.database.transaction() as connection:
            connection.execute(turn_scopes.delete().where(
                turn_scopes.c.created_at < dt.datetime.now(dt.UTC) - dt.timedelta(days=1)))
            connection.execute(turn_scopes.insert().values(turn_id=uuid.UUID(turn_id), psid=psid))

    def record_turn(self, identity: TurnIdentity) -> None:
        with self.database.transaction() as connection:
            connection.execute(pg_insert(agent_turns).values(
                turn_id=uuid.UUID(identity.turn_id), psid=identity.psid,
                provider=identity.provider, route=identity.route, model=identity.model,
                model_reported=identity.model_reported, effort=identity.effort,
                instruction_digest=identity.instruction_digest,
                rulebook_digest=identity.rulebook_digest,
                engine_tree=identity.engine_tree,
            ).on_conflict_do_nothing())

    def record_call(self, call: AgentCall) -> None:
        with self.database.transaction() as connection:
            connection.execute(agent_calls.insert().values(
                id=uuid.uuid4(), turn_id=uuid.UUID(call.turn_id) if call.turn_id else None,
                psid=call.psid or None, provider=call.provider, purpose=call.purpose.value,
                **dataclasses.asdict(call.consumption),
            ))

    def session_id(self, psid: str, provider: str) -> str | None:
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(agent_sessions.c.session_id).where(
                agent_sessions.c.psid == psid, agent_sessions.c.provider == provider,
            )).scalar_one_or_none()

    def session_age(self, psid: str, provider: str) -> float:
        with self.database.engine.connect() as connection:
            value = connection.execute(sa.select(agent_sessions.c.last_seen_at).where(
                agent_sessions.c.psid == psid, agent_sessions.c.provider == provider,
            )).scalar_one_or_none()
        return time.time() - _epoch(value) if value else float("inf")

    def session_prompt(self, psid: str, provider: str) -> str:
        """The fingerprint of the instructions this session was opened under."""
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(agent_sessions.c.prompt_digest).where(
                agent_sessions.c.psid == psid, agent_sessions.c.provider == provider,
            )).scalar_one_or_none() or ""

    def set_session(self, psid: str, provider: str, session_id: str,
                    prompt_digest: str = "") -> None:
        with self.database.transaction() as connection:
            connection.execute(pg_insert(agent_sessions).values(
                psid=psid, provider=provider, session_id=session_id,
                last_seen_at=dt.datetime.now(dt.UTC), prompt_digest=prompt_digest,
            ).on_conflict_do_update(index_elements=[agent_sessions.c.psid], set_={
                "provider": provider, "session_id": session_id,
                "last_seen_at": dt.datetime.now(dt.UTC), "prompt_digest": prompt_digest,
            }))

    def clear_session(self, psid: str, provider: str | None = None) -> None:
        where = [agent_sessions.c.psid == psid]
        if provider:
            where.append(agent_sessions.c.provider == provider)
        with self.database.transaction() as connection:
            connection.execute(agent_sessions.delete().where(*where))

    def handoff(self, psid: str) -> str:
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(handoffs.c.body).where(
                handoffs.c.psid == psid)).scalar_one_or_none() or ""

    def set_handoff(self, psid: str, text: str) -> None:
        with self.database.transaction() as connection:
            previous = connection.execute(sa.select(handoffs.c.body).where(
                handoffs.c.psid == psid).with_for_update()).scalar_one_or_none() or ""
            joined = f"{previous}\n\n{text}".strip() if previous else text.strip()
            connection.execute(pg_insert(handoffs).values(
                psid=psid, body=joined[-20_000:], created_at=dt.datetime.now(dt.UTC),
            ).on_conflict_do_update(index_elements=[handoffs.c.psid], set_={
                "body": joined[-20_000:], "created_at": dt.datetime.now(dt.UTC)}))

    def clear_handoff(self, psid: str) -> None:
        with self.database.transaction() as connection:
            connection.execute(handoffs.delete().where(handoffs.c.psid == psid))

    def mark_inbound(self, psid: str) -> None:
        now = dt.datetime.now(dt.UTC)
        with self.database.transaction() as connection:
            connection.execute(pg_insert(inbound_activity_states).values(
                psid=psid, last_inbound_at=now,
            ).on_conflict_do_update(index_elements=[inbound_activity_states.c.psid],
                                    set_={"last_inbound_at": now}))

    def claim_inbound(self, message_id: str, psid: str, kind: str, body: str, *,
                      reply_to_message_id: str = "") -> bool:
        """Durably reserve a Meta event before queueing it."""
        with self.database.transaction() as connection:
            claimed = connection.execute(pg_insert(inbound_messages).values(
                message_id=message_id, psid=psid, kind=kind, body=body,
                reply_to_message_id=reply_to_message_id or None,
            ).on_conflict_do_nothing().returning(
                inbound_messages.c.message_id)).scalar_one_or_none()
            conversation_body = (safe_conversation_label(body)
                                 if kind == "attachment" else body.strip())
            if claimed is not None and conversation_body:
                conversation_id = connection.execute(pg_insert(conversation_messages).values(
                    id=uuid.uuid4(), psid=psid, role="athlete", body=conversation_body,
                    source_key=f"inbound:{message_id}").on_conflict_do_nothing().returning(
                        conversation_messages.c.id)).scalar_one_or_none()
                if conversation_id is not None:
                    connection.execute(pg_insert(messenger_message_refs).values(
                        message_id=message_id, conversation_message_id=conversation_id,
                        body=conversation_body).on_conflict_do_nothing())
        return claimed is not None

    def transcribe_inbound(self, message_id: str, text: str, *, trace: str) -> None:
        """A voice note becomes the text it says, before its turn runs.

        A restart then replays the text and never downloads the audio again, and the
        conversation keeps what was said (`trace`) instead of an attachment label.
        """
        with self.database.transaction() as connection:
            connection.execute(inbound_messages.update().where(
                inbound_messages.c.message_id == message_id,
                inbound_messages.c.kind == "attachment",
            ).values(kind="text", body=text))
            connection.execute(conversation_messages.update().where(
                conversation_messages.c.source_key == f"inbound:{message_id}",
                conversation_messages.c.role == "athlete",
            ).values(body=trace))
            connection.execute(messenger_message_refs.update().where(
                messenger_message_refs.c.message_id == message_id).values(body=trace))

    def record_outbound(self, psid: str, text: str, *, source_key: str,
                        proactive: bool = False,
                        resolve_questions: bool = True,
                        platform_messages: tuple[tuple[str, str], ...] = (),
                        turn_id: str = "",
                        questions: tuple[str, ...] = ()) -> None:
        body = text.strip()
        if not body:
            return
        with self.database.transaction() as connection:
            # A turn whose identity could not be recorded still leaves its message.
            written_by = None
            if turn_id:
                written_by = connection.execute(sa.select(agent_turns.c.turn_id).where(
                    agent_turns.c.turn_id == uuid.UUID(turn_id))).scalar_one_or_none()
            message_id = connection.execute(pg_insert(conversation_messages).values(
                id=uuid.uuid4(), psid=psid,
                role="proactive" if proactive else "coach", body=body,
                source_key=source_key, turn_id=written_by).on_conflict_do_nothing().returning(
                    conversation_messages.c.id)).scalar_one_or_none()
            created = message_id is not None
            if message_id is None:
                message_id = connection.execute(sa.select(conversation_messages.c.id).where(
                    conversation_messages.c.psid == psid,
                    conversation_messages.c.source_key == source_key,
                )).scalar_one_or_none()
            if message_id is None:
                return
            question_platform_ids: dict[str, str] = {}
            for platform_id, platform_body in platform_messages:
                clean_id, clean_body = platform_id.strip(), platform_body.strip()
                if clean_id and clean_body:
                    connection.execute(pg_insert(messenger_message_refs).values(
                        message_id=clean_id, conversation_message_id=message_id,
                        body=clean_body).on_conflict_do_nothing())
            if not created:
                return
            # A delivery is never proof that the athlete answered. An open question
            # comes from a typed declaration of the turn (`redline fact-write ask`) found in
            # the text actually delivered, never from a "?" in prose: a rhetorical
            # question is not an agenda to follow. A closed rendering has no turn: the
            # service names the information it awaits itself (`questions`), subject to
            # the same presence check in the delivered text. Otherwise a fixed reminder
            # would stay invisible to question memory and could be asked again.
            declared = [{"text": item} for item in questions if item.strip()]
            if turn_id and resolve_questions:
                declared += list(connection.execute(sa.select(turn_commands.c.payload).where(
                    turn_commands.c.turn_id == uuid.UUID(turn_id),
                    turn_commands.c.kind == commands.QUESTION_ASK,
                    turn_commands.c.applied_at.is_not(None),
                )).scalars())
            for item in declared:
                asked_text = item["text"].strip()
                if asked_text not in body:
                    continue
                fingerprint = question_fingerprint(asked_text)
                for platform_id, platform_body in platform_messages:
                    if asked_text in platform_body and platform_id.strip():
                        question_platform_ids[fingerprint] = platform_id.strip()
                for key in item.get("cells", []):
                    connection.execute(pg_insert(proactive_markers).values(
                        marker_key="asked:" + key).on_conflict_do_nothing())
                connection.execute(pg_insert(conversation_questions).values(
                    id=uuid.uuid4(), psid=psid, fingerprint=fingerprint,
                    question=asked_text, source_message_id=message_id,
                    source_platform_message_id=question_platform_ids.get(fingerprint),
                ).on_conflict_do_nothing(
                    index_elements=[conversation_questions.c.psid,
                                    conversation_questions.c.fingerprint],
                    index_where=conversation_questions.c.status.in_(("open", "deferred"))))

    def question_known(self, psid: str, text: str) -> bool:
        """Is this exact question already waiting, or was it just settled?

        Open or deferred: asking it again would be a reminder, and resuming a deferral
        belongs to the coach, who has the context; a template does not. Settled less
        than three days ago (answered, declined, impossible to specify): same fact,
        same answer. Beyond that, the same text may designate a NEW fact (an "easy run
        7 km" recurs every week): a template's text is not a fact's identity.
        """
        recent = dt.datetime.now(dt.UTC) - dt.timedelta(days=3)
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(conversation_questions.c.id).where(
                conversation_questions.c.psid == psid,
                conversation_questions.c.fingerprint == question_fingerprint(text),
                sa.or_(conversation_questions.c.status.in_(("open", "deferred")),
                       conversation_questions.c.resolved_at >= recent),
            ).limit(1)).first() is not None

    def expire_stale_questions(self, psid: str, *, older_than_days: int = 14) -> int:
        """Close open questions left unexamined: a context, not a debt."""
        limit = dt.datetime.now(dt.UTC) - dt.timedelta(days=older_than_days)
        with self.database.transaction() as connection:
            return connection.execute(conversation_questions.update().where(
                conversation_questions.c.psid == psid,
                conversation_questions.c.status == "open",
                conversation_questions.c.asked_at < limit,
            ).values(status="expired", resolved_at=dt.datetime.now(dt.UTC),
                     review_note=wording.EXPIRED_UNREVIEWED.format(days=older_than_days)
                     )).rowcount

    def begin_outbound_delivery(self, source_key: str, psid: str,
                                payload_digest: str, payload: dict | None = None) -> Disposition:
        """Reserve the network boundary; `uncertain` forbids a blind replay.

        A ``failed`` or ``prepared`` envelope delivered no fragment: it may go out, even
        recomputed. An already delivered envelope is never resent, even if the proposed
        content differs: the inbound message already got its answer.
        """
        now = dt.datetime.now(dt.UTC)
        with self.database.transaction() as connection:
            connection.execute(outbound_deliveries.delete().where(
                outbound_deliveries.c.status != voc.DeliveryStatus.SENDING,
                outbound_deliveries.c.updated_at < now - dt.timedelta(days=90)))
            row = connection.execute(sa.select(outbound_deliveries).where(
                outbound_deliveries.c.source_key == source_key
            ).with_for_update()).mappings().one_or_none()
            if row is None:
                connection.execute(outbound_deliveries.insert().values(
                    source_key=source_key, psid=psid, payload_digest=payload_digest,
                    payload=payload, status=voc.DeliveryStatus.SENDING, attempts=1, updated_at=now))
                return Disposition.SEND
            if row["psid"] != psid:
                raise StorageError(f"outbound envelope {source_key} already belongs to another conversation")
            if row["status"] == voc.DeliveryStatus.DELIVERED:
                return Disposition.DELIVERED
            if row["status"] == voc.DeliveryStatus.SENDING:
                return Disposition.UNCERTAIN
            attempts = row["attempts"] + (0 if row["status"] == voc.DeliveryStatus.PREPARED else 1)
            connection.execute(outbound_deliveries.update().where(
                outbound_deliveries.c.source_key == source_key).values(
                    payload_digest=payload_digest, payload=payload,
                    status=voc.DeliveryStatus.SENDING, attempts=attempts,
                    last_error="", updated_at=now))
            return Disposition.SEND

    def prepare_outbound_delivery(self, source_key: str, psid: str,
                                  payload_digest: str, payload: dict) -> bool:
        """Keep a computed but withheld output; False if it already went out."""
        now = dt.datetime.now(dt.UTC)
        with self.database.transaction() as connection:
            row = connection.execute(sa.select(outbound_deliveries).where(
                outbound_deliveries.c.source_key == source_key
            ).with_for_update()).mappings().one_or_none()
            if row is None:
                connection.execute(outbound_deliveries.insert().values(
                    source_key=source_key, psid=psid, payload_digest=payload_digest,
                    payload=payload, status=voc.DeliveryStatus.PREPARED, attempts=1, updated_at=now))
                return True
            if row["psid"] != psid:
                raise StorageError(f"outbound envelope {source_key} already belongs to another conversation")
            if row["status"] not in voc.RESENDABLE_DELIVERIES:
                return False
            connection.execute(outbound_deliveries.update().where(
                outbound_deliveries.c.source_key == source_key).values(
                    payload_digest=payload_digest, payload=payload, status=voc.DeliveryStatus.PREPARED,
                    updated_at=now))
            return True

    def stored_outbound_delivery(self, source_key: str) -> dict | None:
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(
                outbound_deliveries.c.psid, outbound_deliveries.c.status,
                outbound_deliveries.c.payload,
            ).where(outbound_deliveries.c.source_key == source_key)).mappings().one_or_none()
        return dict(row) if row else None

    def discard_outbound_delivery(self, source_key: str) -> None:
        with self.database.transaction() as connection:
            connection.execute(outbound_deliveries.delete().where(
                outbound_deliveries.c.source_key == source_key,
                outbound_deliveries.c.status.in_(voc.RESENDABLE_DELIVERIES)))

    def finish_outbound_delivery(self, source_key: str, *, delivered: bool,
                                 error: str = "") -> None:
        with self.database.transaction() as connection:
            changed = connection.execute(outbound_deliveries.update().where(
                outbound_deliveries.c.source_key == source_key,
                outbound_deliveries.c.status == voc.DeliveryStatus.SENDING,
            ).values(status=voc.DeliveryStatus.DELIVERED if delivered else voc.DeliveryStatus.FAILED,
                     last_error="" if delivered else error[:500],
                     updated_at=dt.datetime.now(dt.UTC))).rowcount
            if changed != 1:
                raise KeyError(f"outbound envelope cannot be finalized: {source_key}")

    def reply_context(self, message_ids: tuple[str, ...]) -> str:
        """Render the Meta reply relation, without confusing the quote and the present.

        An unknown reference stays useful (it proves the intent to reply), but its
        content is never reconstructed by guesswork.
        """
        if not message_ids:
            return ""
        target = conversation_messages.alias("reply_target")
        with self.database.engine.connect() as connection:
            rows = list(connection.execute(sa.select(
                inbound_messages.c.message_id,
                inbound_messages.c.reply_to_message_id,
                sa.case(
                    (target.c.id.is_not(None), messenger_message_refs.c.body),
                    else_=None,
                ).label("reply_body"),
                target.c.role.label("reply_role"),
            ).select_from(inbound_messages.outerjoin(
                messenger_message_refs,
                messenger_message_refs.c.message_id == inbound_messages.c.reply_to_message_id,
            ).outerjoin(
                target,
                sa.and_(target.c.id == messenger_message_refs.c.conversation_message_id,
                        target.c.psid == inbound_messages.c.psid),
            )).where(
                inbound_messages.c.message_id.in_(message_ids),
                inbound_messages.c.reply_to_message_id.is_not(None),
            ).order_by(inbound_messages.c.received_at)).mappings())
        if not rows:
            return ""
        references = []
        for row in rows:
            if row["reply_body"]:
                owner = (wording.REPLY_TO_COACH if row["reply_role"] in {"coach", "proactive"}
                         else wording.REPLY_TO_ATHLETE)
                references.append(wording.REPLY_QUOTED.format(owner=owner,
                                                              body=row["reply_body"]))
            else:
                references.append(wording.REPLY_LOST)
        return wording.REPLY_HEADER + "\n\n".join(references) + wording.REPLY_RULE

    def issue_strength_link(self, psid: str, session: Mapping[str, Any]) -> str:
        """Persist the immutable prescription and return its short-lived raw capability."""
        now = dt.datetime.now(dt.UTC)
        snapshot = strength.expiring_snapshot(session, now=int(now.timestamp()))
        expires_at = dt.datetime.fromtimestamp(snapshot["expires_at"], tz=dt.UTC)
        for _ in range(3):
            token = strength.new_token()
            with self.database.transaction() as connection:
                inserted = connection.execute(pg_insert(strength_session_links).values(
                    token_hash=strength.token_digest(token), psid=psid,
                    session_key=snapshot["sid"], snapshot=snapshot,
                    expires_at=expires_at, created_at=now,
                ).on_conflict_do_nothing().returning(
                    strength_session_links.c.token_hash)).scalar_one_or_none()
            if inserted is not None:
                return token
        raise RuntimeError("repeated session token collision")

    def resolve_strength_link(self, psid: str, token: str) -> dict:
        digest = strength.token_digest(token)
        if not digest:
            return {"status": "missing"}
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(strength_session_links).where(
                strength_session_links.c.token_hash == digest,
                strength_session_links.c.psid == psid,
            )).mappings().one_or_none()
        if row is None:
            return {"status": "missing"}
        if row["revoked_at"] is not None:
            return {"status": "revoked"}
        if row["expires_at"] <= dt.datetime.now(dt.UTC):
            return {"status": "expired"}
        return {"status": "active", "session": dict(row["snapshot"])}

    def relationship_context(self, psid: str, *, threads: bool = True) -> str:
        """`threads=False` when the turn's business packet already carries the open threads."""
        with self.database.engine.connect() as connection:
            # A holding or limit sentence is a delivered message, not a substantive
            # turn: counted among the eight, it would push out the real subject.
            rows = list(connection.execute(sa.select(conversation_messages).where(
                conversation_messages.c.psid == psid,
                sa.not_(sa.or_(*(
                    conversation_messages.c.source_key.like(prefix + ":%")
                    for prefix in SERVICE_LINE_PREFIXES)))).order_by(
                    conversation_messages.c.created_at.desc()).limit(8)).mappings())
            rows.reverse()
            open_rows = list(connection.execute(sa.select(conversation_questions).where(
                conversation_questions.c.psid == psid,
                conversation_questions.c.status.in_(("open", "deferred"))).order_by(
                conversation_questions.c.asked_at)).mappings())
            resolved_rows = list(connection.execute(sa.select(conversation_questions).where(
                conversation_questions.c.psid == psid,
                conversation_questions.c.status.in_(("answered", "expired"))).order_by(
                conversation_questions.c.resolved_at.desc()).limit(12)).mappings())
            thread_rows = list(connection.execute(sa.select(conversation_threads).where(
                conversation_threads.c.athlete_id == ATHLETE,
                conversation_threads.c.status == ThreadStatus.OPEN).order_by(
                    conversation_threads.c.opened_on.desc())).mappings()) if threads else []
        return render_memory([dict(row) for row in rows], [dict(row) for row in open_rows],
                             [dict(row) for row in thread_rows],
                             [dict(row) for row in resolved_rows])

    def correction_context(self, text: str) -> str:
        """The three past corrections closest to `text`.

        Words are weighted by how rare they are among the corrections, so the words
        every sentence uses count for almost nothing, in any language. A correction is
        kept when it shares at least the weight of a word found in half of them.
        """
        tokens = _words(text)
        if not tokens:
            return ""
        with self.database.engine.connect() as connection:
            rows = list(connection.execute(sa.select(correction_deliveries).where(
                correction_deliveries.c.athlete_id == ATHLETE).order_by(
                    correction_deliveries.c.registered_at.desc()).limit(50)).mappings())
        summaries = [(row["summary"], _words(row["summary"])) for row in rows]
        frequency = Counter(word for _, words in summaries for word in words)
        scored = []
        for summary, words in summaries:
            score = sum(math.log((len(summaries) + 1) / frequency[word])
                        for word in tokens & words)
            if score >= math.log(2):
                scored.append((score, summary))
        if not scored:
            return ""
        selected = [summary for _, summary in sorted(scored, reverse=True)[:3]]
        return wording.CORRECTIONS + "\n- ".join(selected)

    def pending_inbound(self) -> list[dict]:
        with self.database.engine.connect() as connection:
            rows = connection.execute(sa.select(
                inbound_messages.c.message_id, inbound_messages.c.psid,
                inbound_messages.c.kind, inbound_messages.c.body,
            ).where(inbound_messages.c.status == voc.InboundStatus.PENDING).order_by(
                inbound_messages.c.received_at)).mappings()
            return [dict(row) for row in rows]

    def inbound_received_at(self, message_ids: tuple[str, ...]) -> float | None:
        """Receipt time of the oldest message of a batch, None if unknown."""
        if not message_ids:
            return None
        with self.database.engine.connect() as connection:
            value = connection.execute(sa.select(
                sa.func.min(inbound_messages.c.received_at)).where(
                inbound_messages.c.message_id.in_(message_ids))).scalar_one_or_none()
        return _epoch(value) or None

    def complete_inbound(self, message_ids: tuple[str, ...]) -> None:
        if not message_ids:
            return
        with self.database.transaction() as connection:
            connection.execute(inbound_messages.update().where(
                inbound_messages.c.message_id.in_(message_ids)
            ).values(
                status=voc.InboundStatus.DONE, completed_at=dt.datetime.now(dt.UTC),
                body=sa.case((inbound_messages.c.kind == "attachment", ""),
                             else_=inbound_messages.c.body)))

    def last_inbound(self, psid: str) -> float:
        with self.database.engine.connect() as connection:
            value = connection.execute(sa.select(
                inbound_activity_states.c.last_inbound_at).where(
                inbound_activity_states.c.psid == psid)).scalar_one_or_none()
        return _epoch(value)

    def within_24h(self, psid: str) -> bool:
        return time.time() - self.last_inbound(psid) < 24 * 3600

    def claim_patience(self, min_gap_seconds: float) -> bool:
        now = dt.datetime.now(dt.UTC)
        with self.database.transaction() as connection:
            connection.execute(sa.text(
                "SELECT pg_advisory_xact_lock(hashtext('redline:patience'))"))
            last_sent = connection.execute(sa.select(
                patience_notifications.c.last_sent_at).where(
                    patience_notifications.c.singleton.is_(True)
                ).with_for_update()).scalar_one_or_none()
            if last_sent and now.timestamp() - _epoch(last_sent) < min_gap_seconds:
                return False
            connection.execute(pg_insert(patience_notifications).values(
                singleton=True, last_sent_at=now,
            ).on_conflict_do_update(index_elements=[patience_notifications.c.singleton],
                                    set_={"last_sent_at": now}))
            return True

    def owe_plan(self, psid: str, week: str, revision: int) -> None:
        with self.database.transaction() as connection:
            connection.execute(pg_insert(delivery_debts).values(
                psid=psid, iso_week=week, revision=revision,
            ).on_conflict_do_update(index_elements=[delivery_debts.c.psid], set_={
                "iso_week": week, "revision": revision, "created_at": sa.func.now()}))

    def plan_owed(self, psid: str) -> tuple[str, int]:
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(delivery_debts).where(
                delivery_debts.c.psid == psid)).mappings().one_or_none()
        return (row["iso_week"], row["revision"]) if row else ("", 0)

    def settle_plan(self, psid: str) -> None:
        with self.database.transaction() as connection:
            connection.execute(delivery_debts.delete().where(delivery_debts.c.psid == psid))

    def missed_session_is_current(self, job_id: str) -> bool:
        """A reminder waiting in the queue may have lost its cause since."""
        if not job_id.startswith("missed-session:"):
            return False
        try:
            cycle_id = uuid.UUID(job_id.removeprefix("missed-session:"))
        except ValueError:
            return False
        store = OperationalStore(self.database)
        with self.database.transaction() as connection:
            store.reconcile_strength_cycles_in(connection)
            row = connection.execute(sa.select(
                session_cycles.c.state, planned_sessions.c.scheduled_on,
                planned_sessions.c.routine,
            ).join(planned_sessions,
                   planned_sessions.c.id == session_cycles.c.source_session_id).where(
                session_cycles.c.id == cycle_id, session_cycles.c.athlete_id == ATHLETE,
            )).mappings().one_or_none()
            return bool(row and row["state"] == CycleState.MISSED and not store.strength_evidence_in(
                connection, row["scheduled_on"], row["routine"]))

    def take_cycle(self, version_id: uuid.UUID) -> tuple[dt.date, tuple[str, ...]] | None:
        """The athlete takes a proposal still open: its first Monday, and the weeks of it
        already written, which the next review reads within it. None when it is no longer
        open."""
        store = OperationalStore(self.database)
        with self.database.transaction() as connection:
            taken = store.take_cycle_in(connection, version_id, dt.datetime.now(dt.UTC),
                                        actor="athlete")
            if taken is None:
                return None
            written = tuple(week.label for week in taken.trame.weeks
                            if store._load_plan_connection(connection, week.label) is not None)
        return iso_week.monday(taken.trame.weeks[0].label), written

    def materialize_intelligence(self, now: dt.datetime) -> int:
        """Turn typed facts into durable jobs, once per cause.

        One transaction, one method per cause, each in its own savepoint: a cause that
        fails is logged and rolled back alone, and the others are still written, so that
        no single fault stops the planner. Each returns the number of jobs created.
        """
        if now.tzinfo is None:
            now = now.replace(tzinfo=local_time.zone())
        local = now.astimezone(local_time.zone())
        utc = now.astimezone(dt.UTC)
        with self.database.transaction() as connection:
            store = OperationalStore(self.database)

            def settle() -> int:
                store.reconcile_strength_cycles_in(connection)
                # An attached prediction whose date passed with no observation was not
                # tested: it leaves the debt as `void`, never as false.
                store.settle_unobserved_predictions_in(connection, local.date(),
                                                       actor="intelligence")
                return 0

            def challenges() -> int:
                predictions = connection.execute(sa.select(coach_predictions).where(
                    coach_predictions.c.athlete_id == ATHLETE,
                    coach_predictions.c.status == "open")).mappings().all()
                return self._materialize_challenges(connection, predictions, utc)

            causes: tuple[tuple[str, Callable[[], int]], ...] = (
                ("settlement", settle),
                ("session cycles", lambda: self._materialize_cycles(
                    connection, store, local, utc)),
                ("races", lambda: self._materialize_races(connection, utc)),
                ("corrections", lambda: self._materialize_corrections(connection, utc)),
                ("challenges", challenges),
                ("gear", lambda: self._materialize_gear(connection, utc)),
                ("calibration", lambda: self._materialize_calibration(
                    connection, store, local)),
                ("cycle", lambda: self._materialize_cycle(connection, store, local, utc)),
                ("week", lambda: self._materialize_week(connection, store, local)),
            )
            return sum(self._isolated(connection, name, cause) for name, cause in causes)

    @staticmethod
    def _isolated(connection, name: str, cause: Callable[[], int]) -> int:
        """One cause in its own savepoint: what it wrote is rolled back if it fails, and
        the failure is logged, never raised into the causes after it."""
        try:
            with connection.begin_nested():
                return cause()
        except Exception:
            log.exception("the planner's %s pass failed", name)
            return 0

    @staticmethod
    def _materialize_cycles(connection, store: OperationalStore, local: dt.datetime,
                            utc: dt.datetime) -> int:
        """Missed session, digestive follow-up."""
        created = 0
        cycles = connection.execute(sa.select(
            session_cycles, weekly_plans.c.iso_week, planned_sessions.c.title,
            planned_sessions.c.scheduled_on, planned_sessions.c.kind,
            planned_sessions.c.workout, planned_sessions.c.routine,
            planned_sessions.c.carbs_target_g_h,
        ).join(weekly_plans, weekly_plans.c.id == session_cycles.c.plan_id).join(
            planned_sessions,
            planned_sessions.c.id == session_cycles.c.source_session_id).where(
                session_cycles.c.athlete_id == ATHLETE,
                session_cycles.c.state.in_((CycleState.PLANNED, CycleState.STARTED, CycleState.COMPLETED, CycleState.CLOSED)),
        ).with_for_update(of=session_cycles)).mappings().all()
        for row in cycles:
            detail = {"session_key": f"{row['iso_week']}:{row['logical_key']}",
                      "title": row["title"], "workout": row["workout"]}
            if row["state"] == CycleState.PLANNED and row["kind"] != "rest":
                if store.strength_evidence_in(
                        connection, row["scheduled_on"], row["routine"]):
                    continue
                parameters = rulebook.current().parameters
                missed_at = ((row["planned_for"]
                              + dt.timedelta(hours=parameters.missed_after_hours))
                             if row["planned_for"] else dt.datetime.combine(
                                 row["scheduled_on"], parameters.missed_cutoff,
                                 tzinfo=local_time.zone()))
                if local >= missed_at:
                    connection.execute(session_cycles.update().where(
                        session_cycles.c.id == row["id"]).values(
                            state=CycleState.MISSED, updated_at=utc))
                    if PostgresProactiveState._enqueue(
                            connection, f"missed-session:{row['id']}", "missed_session",
                            json.dumps(detail, ensure_ascii=False), utc.timestamp()):
                        created += 1
                    continue
            if row["carbs_target_g_h"] is not None and row["observation_id"]:
                pending = connection.execute(sa.select(
                    observation_metrics.c.gut_symptoms_state).where(
                        observation_metrics.c.observation_id == row["observation_id"]
                    )).scalar_one()
                if pending == MeasurementState.PENDING and PostgresProactiveState._enqueue(
                        connection, f"gut-review:{row['id']}", "gut_review",
                        json.dumps({**detail, "target_g_h": row["carbs_target_g_h"]},
                                   ensure_ascii=False), utc.timestamp()):
                    created += 1
        return created

    @staticmethod
    def _materialize_races(connection, utc: dt.datetime) -> int:
        """The roadmap of each race, rescheduled when its date moves."""
        created = 0
        races = connection.execute(sa.select(deadlines).where(
            deadlines.c.athlete_id == ATHLETE, deadlines.c.kind == "race")).mappings()
        for race in races:
            prefix = f"race:{race['id']}:"
            # A moved date or a closed race cancels the old wake-up: the race identity
            # stays, the calendar identity changes.
            obsolete = proactive_jobs.c.job_key.startswith(prefix, autoescape=True)
            if race["status"] != DeadlineStatus.DONE:
                obsolete = sa.and_(obsolete, ~proactive_jobs.c.job_key.startswith(
                    f"{prefix}{race['due_on'].isoformat()}:", autoescape=True))
            connection.execute(proactive_jobs.update().where(
                obsolete, proactive_jobs.c.status.in_(voc.LIVE_JOBS)
            ).values(status=voc.JobStatus.DONE, completed_at=utc))
            if race["status"] == DeadlineStatus.DONE:
                continue
            for checkpoint in compile_deadline(dict(race)):
                if checkpoint.expires_at >= utc:
                    created += int(PostgresProactiveState._enqueue(
                        connection, checkpoint.key, checkpoint.kind,
                        json.dumps(checkpoint.detail, ensure_ascii=False,
                                   sort_keys=True, separators=(",", ":")),
                        checkpoint.due_at.timestamp(),
                        expire_at=checkpoint.expires_at.timestamp()))
        return created

    @staticmethod
    def _materialize_corrections(connection, utc: dt.datetime) -> int:
        """A coach error that was corrected and not yet announced, within its week."""
        created = 0
        corrections = connection.execute(sa.select(correction_deliveries).where(
            correction_deliveries.c.athlete_id == ATHLETE,
            correction_deliveries.c.delivered_at.is_(None))).mappings().all()
        for correction in corrections:
            expires = correction["registered_at"] + CORRECTION_ANNOUNCE_WINDOW
            if expires <= utc:
                # An announcement already queued expires too once its window has passed,
                # as `_expire_in` does for any overdue deadline.
                connection.execute(proactive_jobs.update().where(
                    sa.or_(proactive_jobs.c.job_key == f"correction:{correction['correction_key']}",
                           proactive_jobs.c.job_key.like(f"correction-id:{correction['id']}:%")),
                    proactive_jobs.c.status == voc.JobStatus.PENDING).values(
                        status=voc.JobStatus.FAILED, completed_at=utc, last_error="expired before delivery"))
                continue
            created += int(PostgresProactiveState._enqueue(
                connection, f"correction:{correction['correction_key']}", "correction",
                correction["summary"], utc.timestamp(), expire_at=expires.timestamp(),
                priority=True))
        return created

    @staticmethod
    def _materialize_challenges(connection, predictions: Sequence[RowMapping],
                                utc: dt.datetime) -> int:
        """An open load increase awaits its challenge."""
        created = 0
        for prediction in predictions:
            if prediction["direction"] == "increase" and not prediction["challenge"]:
                created += int(PostgresProactiveState._enqueue(
                    connection, f"challenge:{prediction['prediction_key']}",
                    "decision_challenge", json.dumps({
                        "key": prediction["prediction_key"],
                        "statement": prediction["statement"],
                        "probability": float(prediction["probability"]),
                        "due_on": prediction["due_on"].isoformat()}, ensure_ascii=False),
                    utc.timestamp(), priority=True))
        return created

    def daily_signals(self, now: dt.datetime) -> list[str]:
        """The sentinel: weak signals, motivation, due predictions, missed sessions, a
        deload starting today. The morning message reads them; nothing is queued."""
        if now.tzinfo is None:
            now = now.replace(tzinfo=local_time.zone())
        local = now.astimezone(local_time.zone())
        utc = now.astimezone(dt.UTC)
        store = OperationalStore(self.database)
        with self.database.engine.connect() as connection:
            predictions = connection.execute(sa.select(coach_predictions).where(
                coach_predictions.c.athlete_id == ATHLETE,
                coach_predictions.c.status == "open")).mappings().all()
            return self._sentinel(connection, store, predictions, local, utc)

    @staticmethod
    def _sentinel(connection, store: OperationalStore, predictions: Sequence[RowMapping],
                  local: dt.datetime, utc: dt.datetime) -> list[str]:
        # Same read as the CLI and the review dossier: typed ledger and deliberately
        # worked cadence, on a single definition (`signals.current`).
        signals = [str(signal) for signal in signal_model.current(store)]
        parameters = rulebook.current().parameters
        window = dt.timedelta(days=parameters.signal_window_days)
        recent_daily = list(connection.execute(sa.select(daily_checkins).where(
            daily_checkins.c.athlete_id == ATHLETE,
            daily_checkins.c.checked_on >= local.date() - window,
        ).order_by(daily_checkins.c.checked_on.desc()).limit(
            parameters.low_desire_checkins)).mappings())
        if (len(recent_daily) == parameters.low_desire_checkins
                and all(row["desire"] == Desire.LOW for row in recent_daily)):
            signals.append(signal_wording.DESIRE_LOW)
        due_predictions = [row for row in predictions if row["due_on"] <= local.date()]
        if due_predictions:
            signals.append(signal_wording.PREDICTIONS_DUE.format(count=len(due_predictions)))
        missed_count = connection.execute(sa.select(sa.func.count()).select_from(
            session_cycles).join(planned_sessions,
                planned_sessions.c.id == session_cycles.c.source_session_id).where(
                session_cycles.c.athlete_id == ATHLETE,
                session_cycles.c.state == CycleState.MISSED,
                session_cycles.c.updated_at >= utc - window,
                ~sa.exists().where(
                    strength_sessions.c.athlete_id == ATHLETE,
                    strength_sessions.c.performed_on == planned_sessions.c.scheduled_on,
                    planned_sessions.c.routine == strength_sessions.c.workout,
                ))).scalar_one()
        if missed_count >= parameters.missed_sessions_signal:
            signals.append(signal_wording.SESSIONS_MISSED.format(count=missed_count))
        signals += [signal_wording.DELOAD_TRIGGERED.format(start=deload.start, end=deload.end)
                    for deload in PostgresStateStore._deloads(store, local.date())
                    if deload.start == local.date()]
        return signals

    @staticmethod
    def _deloads(store: OperationalStore, today: dt.date) -> list[triggered_deload.Deload]:
        """The general block's triggered deloads up to `today`; none outside one."""
        rows = [row for row in ledger.parse_ledger(store) if row.date <= today]
        zones = [zone.slug for zone in ledger.pain_zones(store)]
        return triggered_deload.current(store, rows, zones, today)[0]

    @staticmethod
    def _materialize_week(connection, store: OperationalStore, local: dt.datetime) -> int:
        """The week that starts without a revision gets the engine's draft as its first
        one, decided `by` engine: a week is never left without a plan, nor written by hand
        outside its cycle version. The coach amends it like any revision. It creates no
        job.

        The draft is written and read back in a savepoint, as a turn's revision is. A
        draft refused there (a rise no challenged prediction allows, a plan that does not
        read back) leaves the week without a plan, logged once per week: its owner is the
        week repair job, and the rest of the planner's pass goes on."""
        week = iso_week.of(local.date())
        if store.load_plan(week) is not None:
            return 0
        found = weekly_draft.frame(store, week, local.date())
        if found is None:
            return 0
        stamp = local.isoformat(timespec="seconds")
        drafted = {**weekly_draft.without_past(weekly_draft.draft(found, stamp), local.date()),
                   "decision": {"by": voc.Decider.ENGINE, "alternatives": []}}
        try:
            _, revision = plan_revision.checked(store, week, drafted, None, stamp=stamp,
                                                warn=log.warning, engine=True)
            with connection.begin_nested():
                store.append_plan_revision_in(connection, week, revision, actor="engine")
                store.validate_revised_in(connection, [week])
        except (SchemaError, RedlineError) as exc:
            if PostgresStateStore._mark(connection, ENGINE_DRAFT_PREFIX + week):
                log.error("the engine's draft of %s was refused: %s", week, exc)
        return 0

    @staticmethod
    def _materialize_calibration(connection, store: OperationalStore, local: dt.datetime) -> int:
        """A calibration adopted by rule on a declared effort newer than its evidence. It
        creates no job: the coach reads it in the dossier."""
        config = calibration.settings()
        if config is None:
            return 0
        found = calibration.adoption(calibration_model.in_force(store.calibration_rows()),
                                     effort_model.efforts(store.effort_rows()), local.date(),
                                     config)
        if found is not None:
            store.adopt_calibration_in(connection, found, actor="intelligence")
        return 0

    @staticmethod
    def _materialize_cycle(connection, store: OperationalStore, local: dt.datetime,
                           utc: dt.datetime) -> int:
        """One cycle in force: the takeover of an instance without one, then the transition
        due, written and announced in the same transaction; the takeover is not announced.
        Then the plan review due: a goal's window that opens, a rebuild that ends while it
        is open, or a preparation whose hypotheses fell (`redline.model.hypotheses`)."""
        today = local.date()
        templates = cycle_templates.load(paths.vault_root())
        store.expire_cycle_proposals_in(connection, utc)
        created = 0
        before = store.active_cycle_in(connection)
        planned_low = store.planned_low_weeks_in(connection)
        rows = [row for row in ledger.parse_ledger(store) if row.date <= today]
        daily, zones = store.daily_rows(), [zone.slug for zone in ledger.pain_zones(store)]
        transition = cycle_transitions.next_cycle(
            before, race_model.typed(store), effort_model.breaks(store.break_rows()),
            cycle_inputs.standing(store, templates, today, planned_low),
            today, templates, first=not store.has_cycle_in(connection),
            sore=pain_rules.sore(rows, daily, zones, today),
            clean=pain_rules.clean(rows, daily, zones, today))
        if transition is None and before is not None and cycle_choice.ended(store, before,
                                                                             today):
            transition = cycle_transitions.general_after(templates)
        if transition is not None:
            try:
                inputs = cycle_inputs.inputs(store, templates, today)
            except cycle_inputs.NoStart:
                return created
            trame = cycle_transitions.trame(transition, templates, inputs,
                                            session_types.load(paths.vault_root()))
            version = store.apply_transition_in(
                connection, trame, transition.cause, level=transition.level,
                race_key=transition.race.key if transition.race is not None else None,
                actor="intelligence")
            if transition.cause != voc.CycleCause.MIGRATION:
                created += int(store.announce_cycle_in(
                    connection, version, utc,
                    PostgresStateStore._preparation_from(store, templates, today)))
        elif before is not None and cycle_choice.stale(before):
            created += PostgresStateStore._regenerate(connection, store, before, today, utc)
        goal = race_model.active_goal(store)
        prefix = f"{hypotheses.REVIEW_PREFIX}{goal.key}:" if goal is not None else ""
        reviewed = bool(prefix) and PostgresStateStore._reviewed(connection, prefix)
        returned = (transition is not None and before is not None
                    and before.kind == voc.CycleKind.REBUILD)
        active = store.active_cycle_in(connection)
        proposal_open = store.open_cycle_proposal(utc) is not None
        week = cycle_transitions.review_week(
            active, goal, templates, today, proposal_open=proposal_open, reviewed=reviewed,
            returned=returned,
            deferred=PostgresStateStore._deferred(connection, goal.key) if goal else None)
        if week is not None and goal is not None:
            key = prefix + week + (f":{before.id}" if returned and before is not None else "")
            created += int(PostgresProactiveState._enqueue(
                connection, key, voc.ProactiveKind.PLAN_REVIEW, goal.name or goal.key,
                utc.timestamp()))
            PostgresStateStore._remember_review(connection, key)
        if (transition is None and active is not None and goal is not None
                and active.race_key == goal.key and not proposal_open):
            created += PostgresStateStore._ask_replan(connection, store, templates, active,
                                                      goal, today, planned_low, utc)
        PostgresStateStore._materialize_forecast(connection, store, templates, today, utc)
        return created

    @staticmethod
    def _materialize_forecast(connection, store: OperationalStore, templates, today: dt.date,
                              utc: dt.datetime) -> None:
        """The cycles to come after the one in force, written ahead whenever what they
        follow moves (`plan_horizon.anchor`), and kept otherwise: a marker remembers each
        anchor written, so that the same forecast is never generated twice. None while a
        proposal is open: it stands for the preparation. A forecast the engine cannot write
        is logged once, and none is kept until what it follows moves. A forecast only looks
        ahead: whatever fails in it leaves the cycle pass, and the transition written in it,
        whole."""
        active = store.active_cycle_in(connection)
        proposal = store.open_cycle_proposal(utc)
        goal = race_model.active_goal(store)
        anchor = plan_horizon.anchor(active, proposal, goal)
        if not PostgresStateStore._mark(connection, FORECAST_PREFIX + anchor):
            return
        chain: list = []
        if proposal is None:
            try:
                chain = plan_horizon.chain(store, templates,
                                           session_types.load(paths.vault_root()), today,
                                           active, goal)
            except Exception:
                log.exception("the forecast of the cycles to come failed")
                chain = []
        try:
            with connection.begin_nested():
                store.forecast_cycles_in(connection, chain, anchor, actor="intelligence")
        except Exception:
            log.exception("the forecast of the cycles to come could not be written")

    @staticmethod
    def _preparation_from(store: OperationalStore, templates, today: dt.date) -> str | None:
        """The earliest week a preparation for the goal may start, or None without a goal
        ahead whose distance a template serves."""
        goal = race_model.active_goal(store)
        if goal is None or goal.goal is None or goal.on < today:
            return None
        template = templates.preparation_for(goal.goal.distance_km, goal.goal.terrain)
        if template is None:
            return None
        return max(generator.window_start(template, goal.on),
                   iso_week.shift(iso_week.of(today), 1))

    @staticmethod
    def _regenerate(connection, store: OperationalStore, active, today: dt.date,
                    utc: dt.datetime) -> int:
        """A version older than the engine holds, or a recovery or a rebuild an older engine
        wrote, written anew from the week after today with its levers and level, in force
        at once and announced: the athlete's consent stays with the version it replaces,
        and the weeks already run never change."""
        trame = cycle_choice.regenerated(store, active, today)
        if trame is None:
            return 0
        version = store.apply_transition_in(
            connection, trame, voc.CycleCause.REPLAN, level=active.level,
            race_key=active.race_key, fallen=(str(voc.HypothesisKind.PLAN_GENERATION),),
            actor="intelligence")
        return int(store.announce_cycle_in(connection, version, utc))

    @staticmethod
    def _mark(connection, key: str) -> bool:
        """A marker the purge never removes; False when it was already set."""
        return connection.execute(pg_insert(proactive_markers).values(
            marker_key=key).on_conflict_do_nothing().returning(
            proactive_markers.c.marker_key)).scalar_one_or_none() is not None

    @staticmethod
    def _remember_review(connection, key: str) -> bool:
        """A plan review asked, kept in a marker the purge never removes: finished jobs
        are purged, the fact that the review was asked is not. False when it already was."""
        return PostgresStateStore._mark(connection, key)

    @staticmethod
    def _deferred(connection, goal_key: str) -> str | None:
        """The first week of the candidate the coach last retained for the goal, or None."""
        prefix = cycle_transitions.deferral_key(goal_key, "")
        latest = connection.execute(sa.select(proactive_markers.c.marker_key).where(
            proactive_markers.c.marker_key.startswith(prefix, autoescape=True)).order_by(
            proactive_markers.c.created_at.desc()).limit(1)).scalar_one_or_none()
        return None if latest is None else latest.removeprefix(prefix)

    @staticmethod
    def _reviewed(connection, prefix: str) -> bool:
        """Whether a plan review was ever asked under `prefix`. The jobs still kept are
        remembered first, so a review asked before the markers is not asked again once
        its job is purged."""
        for key in connection.execute(sa.select(proactive_jobs.c.job_key).where(
                proactive_jobs.c.job_key.startswith(prefix, autoescape=True))).scalars():
            PostgresStateStore._remember_review(connection, key)
        return connection.execute(sa.select(sa.exists().where(
            proactive_markers.c.marker_key.startswith(prefix, autoescape=True)))).scalar_one()

    @staticmethod
    def _ask_replan(connection, store: OperationalStore, templates, active, goal,
                    today: dt.date, planned_low: set[str], utc: dt.datetime) -> int:
        """The plan review a preparation's fallen hypotheses ask for: one per version and
        set of fallen kinds, none while a review of the version is still to run. A marker
        remembers each set asked, as finished jobs are purged: a replan left untaken is
        never asked again for the same set."""
        key = hypotheses.review_key(active.id, cycle_review.review(
            store, active, today, planned_low))
        if key is None:
            return 0
        running = connection.execute(sa.select(sa.exists().where(
            proactive_jobs.c.job_key.startswith(f"{hypotheses.REVIEW_PREFIX}{active.id}:",
                                                autoescape=True),
            proactive_jobs.c.status.in_(voc.LIVE_JOBS)))).scalar_one()
        if running:
            return 0
        if not PostgresStateStore._remember_review(connection, key):
            return 0
        return int(PostgresProactiveState._enqueue(
            connection, key, voc.ProactiveKind.PLAN_REVIEW, goal.name or goal.key,
            utc.timestamp()))

    @staticmethod
    def _materialize_gear(connection, utc: dt.datetime) -> int:
        """An active pair past the rulebook's share of its inspection distance."""
        created = 0
        distance = sa.case((observation_metrics.c.distance_km_state == "known",
                            observation_metrics.c.distance_km), else_=0)
        local_gear_distance = sa.func.coalesce(sa.func.sum(distance), 0)
        gear_rows = list(connection.execute(sa.select(
            gear_items.c.gear_id, gear_items.c.name, gear_items.c.role,
            gear_items.c.retire_at_km,
            sa.func.greatest(
                local_gear_distance,
                sa.func.coalesce(gear_items.c.strava_distance_km, 0)).label("km"),
            gear_items.c.distance_synced_at,
        ).outerjoin(observations, sa.and_(
            observations.c.gear_id == gear_items.c.gear_id,
            observations.c.athlete_id == gear_items.c.athlete_id,
        )).outerjoin(observation_metrics,
                    observation_metrics.c.observation_id == observations.c.id).where(
            gear_items.c.athlete_id == ATHLETE, gear_items.c.status == "active"
        ).group_by(gear_items.c.gear_id)).mappings())
        for gear in gear_rows:
            km, limit = float(gear["km"]), float(gear["retire_at_km"])
            if km >= limit * rulebook.current().parameters.gear_alert_pct / 100:
                created += int(PostgresProactiveState._enqueue(
                    connection, f"gear-alert:{gear['gear_id']}:{int(limit)}", "gear_alert",
                    json.dumps({"name": gear["name"], "km": round(km, 1),
                                "limit": limit,
                                "synced_at": (gear["distance_synced_at"].isoformat()
                                              if gear["distance_synced_at"] else None)},
                               ensure_ascii=False), utc.timestamp()))
        return created

    def ingest_strava_activity(self, activity_id: int, *, fresh_words: bool = False) -> dict:
        """Capture and enrich the objective facts before waking the agent."""
        from redline.storage.repository import OperationalStore

        from .activity_pipeline import ActivityPipeline

        store = OperationalStore(self.database)
        try:
            return ActivityPipeline(store).run(activity_id, fresh_words=fresh_words)
        except Exception as exc:
            store.record_strava_failure(activity_id, str(exc))
            raise

class PostgresProactiveState(ProactiveState):
    def __init__(self, store: PostgresStateStore) -> None:
        self.store = store

    @property
    def database(self) -> Database:
        return self.store.database

    def record_activity(self, activity_id: str, due: float) -> None:
        with self.database.transaction() as connection:
            connection.execute(pg_insert(athlete_activity_states).values(
                athlete_id=ATHLETE, last_activity_at=dt.datetime.now(dt.UTC),
            ).on_conflict_do_update(index_elements=[athlete_activity_states.c.athlete_id],
                                    set_={"last_activity_at": dt.datetime.now(dt.UTC)}))
            self._enqueue(connection, f"strava:{activity_id}", "strava_debrief",
                          str(activity_id), due, priority=True)

    def last_activity(self) -> float:
        with self.database.engine.connect() as connection:
            value = connection.execute(sa.select(
                athlete_activity_states.c.last_activity_at).where(
                athlete_activity_states.c.athlete_id == ATHLETE)).scalar_one_or_none()
        return _epoch(value)

    @staticmethod
    def _enqueue(connection, job_id: str, kind: str, detail: str, due: float,
                 *, expire_at: float = 0.0, priority: bool = False) -> bool:
        return connection.execute(pg_insert(proactive_jobs).values(
            job_key=job_id, kind=kind, detail=detail, due_at=_at(due),
            expires_at=_at(expire_at) if expire_at else None, priority=priority,
        ).on_conflict_do_nothing().returning(proactive_jobs.c.job_key)).scalar_one_or_none() is not None

    def enqueue_job(self, job_id: str, kind: str, detail: str, due: float,
                    *, expire_at: float = 0.0, priority: bool = False) -> bool:
        with self.database.transaction() as connection:
            return self._enqueue(connection, job_id, kind, detail, due,
                                 expire_at=expire_at, priority=priority)

    def claim_due_job(self, now: float, *, allow_ordinary: bool = True) -> dict | None:
        current = _at(now)
        with self.database.transaction() as connection:
            self._expire_in(connection, current)
            query = sa.select(proactive_jobs).where(
                proactive_jobs.c.status == voc.JobStatus.PENDING, proactive_jobs.c.due_at <= current)
            if not allow_ordinary:
                query = query.where(proactive_jobs.c.priority.is_(True))
            rows = connection.execute(query.order_by(
                proactive_jobs.c.priority.desc(), proactive_jobs.c.due_at
            ).with_for_update(skip_locked=True)).mappings()
            for row in rows:
                attempts = row["attempts"] + 1
                connection.execute(proactive_jobs.update().where(
                    proactive_jobs.c.job_key == row["job_key"]
                ).values(status=voc.JobStatus.RUNNING, attempts=attempts))
                return self._job(dict(row), attempts=attempts, status=voc.JobStatus.RUNNING)
            return None

    def claim_job(self, job_id: str) -> dict | None:
        """Claim ONE pending job, due or not: the turn that absorbs it carries it."""
        with self.database.transaction() as connection:
            row = connection.execute(sa.select(proactive_jobs).where(
                proactive_jobs.c.job_key == job_id, proactive_jobs.c.status == voc.JobStatus.PENDING,
            ).with_for_update(skip_locked=True)).mappings().one_or_none()
            if row is None:
                return None
            attempts = row["attempts"] + 1
            connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id
            ).values(status=voc.JobStatus.RUNNING, attempts=attempts))
            return self._job(dict(row), attempts=attempts, status=voc.JobStatus.RUNNING)

    def hasten_job(self, job_id: str, due: float) -> bool:
        """Advance the due time of a still pending job; never push it back."""
        with self.database.transaction() as connection:
            return connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id, proactive_jobs.c.status == voc.JobStatus.PENDING,
                proactive_jobs.c.due_at > _at(due),
            ).values(due_at=_at(due))).rowcount == 1

    def drop_job(self, job_id: str, cause: str) -> bool:
        """Settle a still pending job that has nothing left to do, keeping its cause.

        A running job is left alone: the turn that claimed it settles it.
        """
        with self.database.transaction() as connection:
            return connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id, proactive_jobs.c.status == voc.JobStatus.PENDING,
            ).values(status=voc.JobStatus.FAILED, completed_at=dt.datetime.now(dt.UTC),
                     last_error=cause[:500])).rowcount == 1

    @staticmethod
    def _expire_in(connection, current: dt.datetime) -> int:
        rows = connection.execute(sa.select(proactive_jobs).where(
            proactive_jobs.c.status == voc.JobStatus.PENDING,
            proactive_jobs.c.expires_at.is_not(None),
            proactive_jobs.c.expires_at < current,
        ).with_for_update(skip_locked=True)).mappings().all()
        for row in rows:
            connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == row["job_key"]
            ).values(status=voc.JobStatus.FAILED, completed_at=current,
                     last_error="expired before delivery"))
        return len(rows)

    def expire_jobs(self, now: float) -> int:
        with self.database.transaction() as connection:
            return self._expire_in(connection, _at(now))

    @staticmethod
    def _job(row: dict, **updates) -> dict:
        data = {"id": row["job_key"], "kind": row["kind"], "detail": row["detail"],
                "due": _epoch(row["due_at"]), "expire_at": _epoch(row["expires_at"]),
                "priority": row["priority"], "status": row["status"],
                "attempts": row["attempts"], "last_error": row.get("last_error", "")}
        data.update(updates)
        return data

    def complete_job(self, job_id: str) -> None:
        with self.database.transaction() as connection:
            connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id
            ).values(status=voc.JobStatus.DONE, completed_at=dt.datetime.now(dt.UTC)))
            self._purge_old_jobs(connection)

    @staticmethod
    def _purge_old_jobs(connection) -> None:
        done = connection.execute(sa.select(proactive_jobs.c.job_key).where(
            proactive_jobs.c.status.in_(voc.FINISHED_JOBS)).order_by(
                proactive_jobs.c.completed_at.desc()).offset(JOB_KEEP)).scalars().all()
        if done:
            connection.execute(proactive_jobs.delete().where(
                proactive_jobs.c.job_key.in_(done)))

    def retry_job(self, job_id: str, due: float, expire_at: float) -> None:
        with self.database.transaction() as connection:
            result = connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id,
                proactive_jobs.c.status.in_(voc.LIVE_JOBS),
            ).values(status=voc.JobStatus.PENDING, due_at=_at(due), expires_at=_at(expire_at)))
            if result.rowcount != 1:
                raise KeyError(f"proactive job unknown or already settled: {job_id}")

    def reopen_job(self, job_id: str, due: float, expire_at: float) -> None:
        """Explicitly reopen a finished job after an operator repair.

        Not `retry_job`: a manual resume clears the old acknowledgement, otherwise a
        `pending` row would paradoxically keep its `completed_at`.
        """
        with self.database.transaction() as connection:
            result = connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id,
                proactive_jobs.c.status.in_(voc.FINISHED_JOBS),
            ).values(status=voc.JobStatus.PENDING, due_at=_at(due), expires_at=_at(expire_at),
                     completed_at=None, attempts=0, last_error=""))
            if result.rowcount != 1:
                raise KeyError(f"unknown finished proactive job: {job_id}")

    def release_job(self, job_id: str, delay: float = 60.0, *,
                    expire_at: float = 0.0) -> bool:
        """Put a claimed job back in the queue, always with a due time.

        Returns False when the new due time already exceeds the expiry: the job is then
        settled as `failed`, never released endlessly.
        """
        due = _at(time.time() + delay)
        fallback = _at(expire_at) if expire_at else None
        with self.database.transaction() as connection:
            row = connection.execute(sa.select(proactive_jobs.c.expires_at).where(
                proactive_jobs.c.job_key == job_id, proactive_jobs.c.status == voc.JobStatus.RUNNING,
            ).with_for_update()).one_or_none()
            if row is None:
                return False
            expires = row.expires_at or fallback
            if expires is not None and due > expires:
                connection.execute(proactive_jobs.update().where(
                    proactive_jobs.c.job_key == job_id).values(
                        status=voc.JobStatus.FAILED, completed_at=dt.datetime.now(dt.UTC),
                        last_error="expired before delivery"))
                return False
            # A deferral is not an attempt: only a failure consumes the cap.
            connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id).values(
                    status=voc.JobStatus.PENDING, due_at=due, expires_at=expires,
                    attempts=sa.func.greatest(proactive_jobs.c.attempts - 1, 0)))
            return True

    def fail_job(self, job_id: str, cause: str) -> None:
        """Settle an undelivered job, keeping its cause, distinct from a success."""
        with self.database.transaction() as connection:
            connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.job_key == job_id,
                proactive_jobs.c.status.in_(voc.LIVE_JOBS),
            ).values(status=voc.JobStatus.FAILED, completed_at=dt.datetime.now(dt.UTC),
                     last_error=cause[:500]))
            self._purge_old_jobs(connection)

    def recover_running_jobs(self) -> int:
        """Take over the previous process's claims at service startup."""
        with self.database.transaction() as connection:
            return connection.execute(proactive_jobs.update().where(
                proactive_jobs.c.status == voc.JobStatus.RUNNING
            ).values(status=voc.JobStatus.PENDING, due_at=sa.func.least(
                proactive_jobs.c.due_at, dt.datetime.now(dt.UTC)))).rowcount

    def jobs(self, *, active_only: bool = False) -> list[dict]:
        query = sa.select(proactive_jobs).order_by(proactive_jobs.c.due_at)
        if active_only:
            query = query.where(proactive_jobs.c.status.in_(voc.LIVE_JOBS))
        with self.database.engine.connect() as connection:
            return [self._job(dict(row)) for row in connection.execute(query).mappings()]

    def marked(self, name: str) -> bool:
        """Has this marker already been set? A marker is the PRESENCE of a row.

        It takes no value: a parameter with a single acceptable value documents nothing
        and invites trying another.
        """
        with self.database.engine.connect() as connection:
            return bool(connection.execute(sa.select(sa.exists().where(
                proactive_markers.c.marker_key == name))).scalar())

    def mark(self, name: str) -> None:
        with self.database.transaction() as connection:
            connection.execute(pg_insert(proactive_markers).values(
                marker_key=name).on_conflict_do_nothing())

    def _budget(self, connection, now: dt.datetime, *, mutate: bool) -> dict:
        query = sa.select(proactive_delivery_budgets).where(
            proactive_delivery_budgets.c.budget_on == now.date())
        if mutate:
            query = query.with_for_update()
        row = connection.execute(query).mappings().one_or_none()
        if not row:
            return {"budget_on": now.date(), "sent_count": 0, "last_sent_at": None}
        return dict(row)

    def would_pass(self, now: dt.datetime, config: Config, ignore_gap: bool = False) -> bool:
        with self.database.engine.connect() as connection:
            budget = self._budget(connection, now, mutate=False)
        if not config.in_active_window(now.time()):
            return False
        return ignore_gap or now.timestamp() - _epoch(budget["last_sent_at"]) >= \
            config.proactive_min_gap_hours * 3600

    def finish_delivery(self, job_id: str, now: dt.datetime) -> None:
        """Atomically acknowledge the budget and the job whose message went out."""
        with self.database.transaction() as connection:
            connection.execute(sa.text(
                "SELECT pg_advisory_xact_lock(hashtext('redline:proactive-budget'))"))
            budget = self._budget(connection, now, mutate=True)
            connection.execute(pg_insert(proactive_delivery_budgets).values(
                budget_on=now.date(), sent_count=budget["sent_count"] + 1,
                last_sent_at=now,
            ).on_conflict_do_update(
                index_elements=[proactive_delivery_budgets.c.budget_on], set_={
                    "sent_count": budget["sent_count"] + 1, "last_sent_at": now}))
            if job_id:
                result = connection.execute(proactive_jobs.update().where(
                    proactive_jobs.c.job_key == job_id,
                    proactive_jobs.c.status == voc.JobStatus.RUNNING,
                ).values(status=voc.JobStatus.DONE, completed_at=now))
                if result.rowcount != 1:
                    raise KeyError(f"proactive job cannot be acknowledged: {job_id}")
                if job_id.startswith("correction-id:"):
                    correction_id = uuid.UUID(job_id.split(":", 2)[1])
                    connection.execute(correction_deliveries.update().where(
                        correction_deliveries.c.athlete_id == ATHLETE,
                        correction_deliveries.c.id == correction_id).values(
                            delivered_at=now))
                elif job_id.startswith("correction:"):
                    connection.execute(correction_deliveries.update().where(
                        correction_deliveries.c.athlete_id == ATHLETE,
                        correction_deliveries.c.correction_key == job_id.removeprefix(
                            "correction:")).values(delivered_at=now))
                self._purge_old_jobs(connection)
