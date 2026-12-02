"""The worker runs a weekly or monthly review as one typed output when the engine has its
frame, records it, and falls back to the tool-driven review when the output is refused
twice."""

from __future__ import annotations

import json
from types import SimpleNamespace

from conftest import FakeAgent

from redline.analysis.review_frame import Frame
from redline.model import review as review_model
from redline.model.vocabulary import ProactiveKind
from redline.service.agent import RunResult
from redline.service.proactive import ProactiveJob


class _Check:
    def __init__(self, kind, *refusals):
        self.frame = Frame(kind, "2030-W49", "DOSSIER TYPÉ DU MOTEUR")
        self.attempts: list[SimpleNamespace] = []
        self.review = None
        self._refusals = list(refusals)

    def apply(self, result, turn_id):
        refusals = self._refusals.pop(0) if self._refusals else []
        self.attempts.append(SimpleNamespace(output=result.structured, refusals=refusals))
        if not refusals:
            self.review = object()
        return refusals

    def correction(self, prompt, result, refusals):
        return prompt + "\nCORRECTION"


def _bot(make_bot, check):
    agent = FakeAgent(result=RunResult(full_text="Mois tenu.",
                                       structured={"send": True, "text": "Mois tenu."}))
    bot = make_bot(agent=agent)
    bot._repo.review_check.return_value = check
    return bot, agent


def test_a_review_with_a_frame_is_one_typed_request(make_bot):
    check = _Check(ProactiveKind.MONTHLY)
    bot, agent = _bot(make_bot, check)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="monthly", prompt="recul"))
    assert len(agent.calls) == 1
    spec = agent.calls[0]["spec"]
    assert json.loads(spec.output_schema) == review_model.schema(ProactiveKind.MONTHLY)
    message = agent.calls[0]["message"]
    assert "DOSSIER TYPÉ DU MOTEUR" in message and "RECUL DU MOIS" in message
    record = bot._repo.record_review.call_args
    assert record.args[0] is check and record.args[2] == "applied"


def test_a_review_refused_twice_runs_as_the_tool_driven_review(make_bot):
    check = _Check(ProactiveKind.MONTHLY, ["facts: refused"], ["facts: refused again"])
    bot, agent = _bot(make_bot, check)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="monthly", prompt="recul"))
    assert len(agent.calls) == 3
    assert agent.calls[1]["message"].endswith("CORRECTION")
    assert agent.calls[2]["spec"].output_schema is None
    assert agent.calls[2]["spec"].structured_reply
    assert bot._repo.record_review.call_args.args[2] == "refused"
    assert bot._repo.review_check.call_count == 1
