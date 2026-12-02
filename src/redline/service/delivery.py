"""Composition and delivery of Messenger outputs.

The transport knows how to send a text. This module carries the business unit: a
complete, ordered output. The bot can thus acknowledge a job from what actually crossed
the transport, without re-coding partial successes for each trigger.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from redline.model.vocabulary import RESENDABLE_DELIVERIES, DeliveryStatus

from .messenger import DeliveredMessage, DeliveryResult, MessengerClient
from .notebook import NotebookService
from .state import Disposition, StateStore

log = logging.getLogger("redline")


@dataclass(frozen=True)
class TextPart:
    text: str
    mode: Literal["text", "burst"] = "burst"
    pause_before: bool = False
    #: The answers the athlete may tap under the text, each a (title, payload).
    replies: tuple[tuple[str, str], ...] = ()


OutboundPart = TextPart


@dataclass(frozen=True)
class OutboundEnvelope:
    psid: str
    source_key: str
    parts: tuple[OutboundPart, ...]
    messaging_type: str = "RESPONSE"
    tag: str | None = None
    # What the bot needs to acknowledge the send if it is replayed later (turn, text to
    # remember, revision shown). Excluded from the digest: it is not content.
    meta: Mapping[str, Any] = field(default_factory=dict, compare=False)
    #: The strength session this output announces, as the notebook files it; nothing is
    #: sent from it.
    strength: Mapping[str, Any] | None = field(default=None, compare=False)


@dataclass(frozen=True)
class StoredDelivery:
    """An already computed envelope, as PostgreSQL stores it."""

    source_key: str
    psid: str
    status: str
    payload: dict | None

    @property
    def meta(self) -> dict:
        return dict((self.payload or {}).get("meta") or {})

    @property
    def resendable(self) -> bool:
        """Computed and never accepted by Meta: it can be resent as is."""
        return self.status in RESENDABLE_DELIVERIES and bool(
            (self.payload or {}).get("parts"))


def envelope_payload(envelope: OutboundEnvelope) -> dict:
    """The durable form of an envelope; the notebook files its strength session before
    sending, so a transport retry only resends the text."""
    parts = [{"kind": "text", "text": part.text, "mode": part.mode,
              "pause_before": part.pause_before,
              "replies": [list(reply) for reply in part.replies]}
             for part in envelope.parts]
    return {"messaging_type": envelope.messaging_type, "tag": envelope.tag,
            "parts": parts, "meta": dict(envelope.meta)}


def envelope_from_payload(stored: StoredDelivery) -> OutboundEnvelope:
    payload = stored.payload or {}
    parts: list[OutboundPart] = []
    for item in payload.get("parts", ()):
        if item.get("kind") == "text":
            parts.append(TextPart(str(item["text"]), item.get("mode", "burst"),
                                  bool(item.get("pause_before")),
                                  tuple((str(title), str(payload))
                                        for title, payload in item.get("replies") or ())))
        elif item.get("kind") == "notebook_button":
            # A stored envelope may still carry the retired notebook button: its text goes
            # out alone.
            parts.append(TextPart(str(item["text"]), "text"))
    if not parts:
        raise ValueError(f"stored envelope without content: {stored.source_key}")
    return OutboundEnvelope(stored.psid, stored.source_key, tuple(parts),
                            str(payload.get("messaging_type") or "RESPONSE"),
                            payload.get("tag"), dict(payload.get("meta") or {}))


@dataclass(frozen=True)
class DeliveryReceipt:
    text_ok: bool
    delivered: int = 0
    detail: str = ""
    messages: tuple[DeliveredMessage, ...] = ()
    replayed: bool = False
    uncertain: bool = False

    @property
    def delivered_any(self) -> bool:
        return self.delivered > 0


@dataclass
class EnvelopeBuilder:
    """Small mutable assembler; the envelope it produces stays immutable."""

    psid: str
    source_key: str
    messaging_type: str = "RESPONSE"
    tag: str | None = None
    parts: list[OutboundPart] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    strength: Mapping[str, Any] | None = None

    def meta(self, **values: Any) -> EnvelopeBuilder:
        self.metadata.update(values)
        return self

    def text(self, value: str, *, burst: bool = True, pause_before: bool = False,
             replies: tuple[tuple[str, str], ...] = ()) -> EnvelopeBuilder:
        if value.strip():
            self.parts.append(TextPart(value, "text" if replies else "burst" if burst
                                       else "text", pause_before, replies))
        return self

    def strength_session(self, snapshot: Mapping[str, Any]) -> EnvelopeBuilder:
        """File the announced strength session in the notebook with this output."""
        self.strength = snapshot
        return self

    def build(self) -> OutboundEnvelope:
        if not self.parts:
            raise ValueError("an outbound envelope cannot be empty")
        return OutboundEnvelope(
            self.psid, self.source_key, tuple(self.parts), self.messaging_type, self.tag,
            dict(self.metadata), self.strength)


class DeliveryService:
    def __init__(self, client: MessengerClient, state: StateStore, coach_base_url: str,
                 notebook: NotebookService | None = None) -> None:
        self.client = client
        self.state = state
        self.coach_base_url = coach_base_url
        self.notebook = notebook

    def stored(self, source_key: str) -> StoredDelivery | None:
        row = self.state.stored_outbound_delivery(source_key)
        if row is None:
            return None
        return StoredDelivery(source_key, row["psid"], row["status"], row["payload"])

    def prepare(self, envelope: OutboundEnvelope) -> bool:
        """Store a computed output without sending it; False if it already went out."""
        if self.notebook:
            self.notebook.capture(envelope)
        return self.state.prepare_outbound_delivery(
            envelope.source_key, envelope.psid, self._digest(envelope),
            envelope_payload(envelope))

    def discard(self, source_key: str) -> None:
        """Forget a prepared output that became obsolete (never a delivered one)."""
        self.state.discard_outbound_delivery(source_key)

    def redeliver(self, stored: StoredDelivery) -> DeliveryReceipt:
        """Resend the stored envelope: no computation, no model call."""
        return self.deliver(envelope_from_payload(stored))

    def resume(self, stored: StoredDelivery) -> DeliveryReceipt:
        """Resume an already computed output where it stopped."""
        if stored.status in {DeliveryStatus.DELIVERED, DeliveryStatus.SENDING}:
            # Already accepted by Meta, or possibly so: never resent (at-most-once).
            return DeliveryReceipt(text_ok=True, delivered=1, replayed=True, uncertain=stored.status == DeliveryStatus.SENDING)
        return self.redeliver(stored)

    def deliver(self, envelope: OutboundEnvelope) -> DeliveryReceipt:
        if self.notebook:
            self.notebook.capture(envelope)
        disposition = self.state.begin_outbound_delivery(
            envelope.source_key, envelope.psid, self._digest(envelope),
            envelope_payload(envelope))
        if disposition is not Disposition.SEND:
            # The Send API offers no idempotency key. After a crash in the middle of
            # the call, replaying would almost surely create a duplicate; we therefore
            # choose at-most-once and let `uncertain` trigger an internal trace.
            return DeliveryReceipt(
                text_ok=True, delivered=1, replayed=True,
                uncertain=disposition is Disposition.UNCERTAIN)
        delivered = 0
        messages: list[DeliveredMessage] = []
        text_ok = True
        detail = ""
        for part in envelope.parts:
            result = self._deliver_part(envelope, part)
            delivered += result.delivered
            messages.extend(result.messages)
            if not result.ok:
                # A text failure stops the following texts: they would form a truncated
                # reply in the wrong order.
                text_ok = False
                detail = result.detail
                break
        receipt = DeliveryReceipt(
            text_ok=text_ok, delivered=delivered, detail=detail, messages=tuple(messages))
        # `failed` must mean that no fragment crossed the transport.
        self.state.finish_outbound_delivery(
            envelope.source_key, delivered=text_ok or delivered > 0, error=detail)
        return receipt

    def _deliver_part(self, envelope: OutboundEnvelope,
                      part: OutboundPart) -> DeliveryResult:
        if part.pause_before:
            self.client.pause_before(envelope.psid, part.text)
        if part.replies:
            return self.client.send_quick_replies(
                envelope.psid, part.text, part.replies,
                messaging_type=envelope.messaging_type, tag=envelope.tag)
        sender = self.client.send_burst if part.mode == "burst" else self.client.send_text
        return sender(
            envelope.psid, part.text, messaging_type=envelope.messaging_type,
            tag=envelope.tag)

    @staticmethod
    def _digest(envelope: OutboundEnvelope) -> str:
        def payload(part: OutboundPart) -> dict:
            # Replies count only when there are: a text without them keeps the digest it
            # always had.
            return {"kind": "text", "text": part.text, "mode": part.mode,
                    "pause_before": part.pause_before,
                    **({"replies": [list(reply) for reply in part.replies]}
                       if part.replies else {})}

        canonical = json.dumps({
            "psid": envelope.psid, "messaging_type": envelope.messaging_type,
            "tag": envelope.tag, "parts": [payload(part) for part in envelope.parts],
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
