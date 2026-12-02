"""Counts, purge and projection token."""

from __future__ import annotations

import datetime as dt
from typing import ClassVar

import sqlalchemy as sa

from redline.model import vocabulary as voc
from redline.model.hypotheses import REVIEW_PREFIX as REPLAN_MARKER

from ..schema import (
    agent_calls,
    agent_sessions,
    agent_turns,
    all_out_efforts,
    athlete_activity_states,
    athletes,
    capability_evaluations,
    coach_predictions,
    conversation_messages,
    conversation_questions,
    conversation_threads,
    correction_deliveries,
    daily_checkins,
    day_habits,
    deadlines,
    delivery_debts,
    gear_items,
    handoffs,
    inbound_activity_states,
    inbound_messages,
    messenger_message_refs,
    observation_metrics,
    observations,
    patience_notifications,
    plan_gates,
    plan_proposals,
    plan_revisions,
    planned_sessions,
    proactive_delivery_budgets,
    proactive_jobs,
    proactive_markers,
    proactive_messages,
    projection_states,
    review_records,
    session_cycles,
    session_exposures,
    session_followups,
    session_predictions,
    stated_days,
    strength_report_claims,
    strength_report_daily_quotas,
    strength_results,
    strength_session_links,
    strength_sessions,
    strength_sets,
    training_breaks,
    turn_commands,
    weekly_instruments,
    weekly_plans,
)
from ._common import StoreBase


class Maintenance(StoreBase):
    def counts(self) -> dict[str, int]:
        tables = {
            "athletes": athletes, "observations": observations,
            "observation_metrics": observation_metrics,
            "session_exposures": session_exposures,
            "daily_checkins": daily_checkins, "weekly_instruments": weekly_instruments,
            "day_habits": day_habits, "stated_days": stated_days,
            "plan_proposals": plan_proposals,
            "strength_sessions": strength_sessions,
            "strength_results": strength_results, "strength_sets": strength_sets,
            "weekly_plans": weekly_plans, "plan_revisions": plan_revisions,
            "planned_sessions": planned_sessions, "plan_gates": plan_gates,
            "session_cycles": session_cycles,
            "session_predictions": session_predictions,
            "session_followups": session_followups,
            "capability_evaluations": capability_evaluations,
            "conversation_threads": conversation_threads, "deadlines": deadlines,
            "all_out_efforts": all_out_efforts, "training_breaks": training_breaks,
            "conversation_messages": conversation_messages,
            "conversation_questions": conversation_questions,
            "gear_items": gear_items, "coach_predictions": coach_predictions,
            "correction_deliveries": correction_deliveries,
            "agent_sessions": agent_sessions, "agent_turns": agent_turns,
            "agent_calls": agent_calls, "review_records": review_records,
            "handoffs": handoffs,
            "inbound_activity_states": inbound_activity_states,
            "inbound_messages": inbound_messages,
            "messenger_message_refs": messenger_message_refs,
            "patience_notifications": patience_notifications,
            "athlete_activity_states": athlete_activity_states,
            "strength_report_daily_quotas": strength_report_daily_quotas,
            "proactive_delivery_budgets": proactive_delivery_budgets,
            "proactive_jobs": proactive_jobs, "proactive_markers": proactive_markers,
            "proactive_messages": proactive_messages,
            "strength_report_claims": strength_report_claims,
            "strength_session_links": strength_session_links,
            "delivery_debts": delivery_debts,
            "turn_commands": turn_commands,
        }
        with self.database.engine.connect() as connection:
            return {name: connection.execute(sa.select(sa.func.count()).select_from(table)).scalar_one()
                    for name, table in tables.items()}

    #: What EXPIRES, and after how many days. Nothing that carries a FACT: markers are
    #: mechanism traces consulted the same day and never afterwards.
    #:
    #: `turn_commands` does NOT expire: `command_key` is the idempotence barrier.
    #: Deleting it would let an old command be queued again, even when a business
    #: constraint later blocked its second effect.
    #:
    #: The markers of the plan reviews asked (`REPLAN_MARKER`), for a goal's window or
    #: for a version's fallen hypotheses, do not expire either: they keep a review already
    #: asked, or a replan left untaken, from being asked again, however long the
    #: preparation lasts.
    #:
    #: The audit log does not expire: the application can neither modify nor erase it.
    #: `projection_states` is not a log, only a durable bit.
    EXPIRY_DAYS: ClassVar[dict[str, int]] = {
        "proactive_markers": 90,   # "already reported today", "already claimed"
        "inbound_messages": 90,    # well beyond the platform's replay window
        "strength_session_links": 30,  # delay after expiry, for diagnosis
    }

    def purge_expired(self, now: dt.datetime | None = None) -> dict[str, int]:
        """Delete expired mechanism traces and return what was removed.

        Called at startup, before any turn is in flight.
        """
        moment = now or dt.datetime.now(dt.UTC)
        removed: dict[str, int] = {}
        with self.database.transaction() as connection:
            for table, column, days, guards in (
                (proactive_markers, proactive_markers.c.created_at,
                 self.EXPIRY_DAYS["proactive_markers"],
                 (~proactive_markers.c.marker_key.startswith(REPLAN_MARKER,
                                                             autoescape=True),)),
                (inbound_messages, inbound_messages.c.received_at,
                 self.EXPIRY_DAYS["inbound_messages"],
                 (inbound_messages.c.status == voc.InboundStatus.DONE,)),
                (strength_session_links, strength_session_links.c.expires_at,
                 self.EXPIRY_DAYS["strength_session_links"], ()),
            ):
                count = connection.execute(table.delete().where(
                    column < moment - dt.timedelta(days=days), *guards)).rowcount
                if count:
                    removed[table.name] = count
        return removed

    def projection_pending(self) -> bool:
        return self.projection_token() is not None

    def projection_token(self) -> dt.datetime | None:
        with self.database.engine.connect() as connection:
            return connection.execute(sa.select(projection_states.c.dirty_since).where(
                projection_states.c.singleton.is_(True))).scalar_one_or_none()

    def mark_projected(self, token: dt.datetime | None) -> bool:
        if token is None:
            return False
        with self.database.transaction() as connection:
            result = connection.execute(projection_states.update().where(
                projection_states.c.singleton.is_(True),
                projection_states.c.dirty_since == token,
            ).values(dirty_since=None, last_projected_at=sa.func.now()))
            return result.rowcount == 1
