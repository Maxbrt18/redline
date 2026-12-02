"""A typed review turn: its own schema reaches the provider, its output is applied inside
the turn, and a refused output is corrected once from a blank state, never twice.

The weekly review used to run sixty model requests, each rereading the whole context.
One typed output the engine writes itself is one request; the correction is the only
second one, and a second refusal hands the job back to the tool-driven review.
"""

from __future__ import annotations

import json
from functools import partial
from unittest.mock import MagicMock

import pytest
from conftest import TEST_VAULT

from redline.service.agent import (
    PROACTIVE_REPLY_SCHEMA,
    FailureKind,
    RunResult,
    reply_schema,
    typed_reply,
)
from redline.service.claude import ClaudeCodeRunner
from redline.service.routing import Route, RoutingConfig
from redline.service.turns import TurnExecutor
from redline.service.vault import PersistenceResult

SCHEMA = {"type": "object", "properties": {"send": {"type": "boolean"}, "text": {"type": "string"},
                                          "facts": {"type": "array", "items": {"type": "string"}}},
          "required": ["send", "text", "facts"], "additionalProperties": False}


@pytest.fixture
def make_config(make_config):
    return partial(make_config, agent_provider="claude")


def _plan():
    return RoutingConfig.default("claude").plan(Route.HEAVY).with_output_schema(SCHEMA)


def test_a_route_given_a_schema_hands_it_to_every_attempt():
    plan = _plan()
    assert all(reply_schema(spec) == SCHEMA for spec in plan.attempts)
    assert reply_schema(RoutingConfig.default("claude").plan(Route.HEAVY)
                        .with_structured_reply().primary) == PROACTIVE_REPLY_SCHEMA


def test_claude_receives_the_review_schema(make_config):
    runner = ClaudeCodeRunner(make_config(), state=None)
    command = runner._command("bilan", None, schema=SCHEMA)
    assert json.loads(command[command.index("--json-schema") + 1]) == SCHEMA


def test_a_typed_output_keeps_its_whole_object_and_reads_send_and_text():
    spec = _plan().primary
    raw = {"send": True, "text": " Bonne semaine. ", "facts": []}
    assert typed_reply(spec, raw) == (True, "Bonne semaine.", raw)
    assert typed_reply(spec, {"send": False, "text": "brouillon"})[:2] == (False, "")
    with pytest.raises(ValueError, match="send"):
        typed_reply(spec, {"text": "sans send"})


class _Check:
    def __init__(self, *verdicts):
        self.verdicts = list(verdicts)
        self.applied: list[dict | None] = []

    def apply(self, result, turn_id):
        self.applied.append(result.structured)
        return self.verdicts.pop(0)

    def correction(self, prompt, result, refusals):
        return f"{prompt}\nCORRECTION {' | '.join(refusals)}"


def _executor(*results):
    agent = MagicMock(provider="claude")
    agent.run.side_effect = list(results)
    repo = MagicMock()
    repo.head.return_value = "base"
    repo.is_clean.return_value = False
    repo.persist_turn.return_value = PersistenceResult(True)
    return TurnExecutor(agent, repo, MagicMock(), vault_path=TEST_VAULT), agent, repo


def _result(text):
    return RunResult(full_text=text, structured={"send": True, "text": text})


def test_an_accepted_output_is_persisted_without_a_second_request():
    executor, agent, repo = _executor(_result("bilan"))
    check = _Check([])
    outcome = executor.execute("4242", "prompt", plan=_plan(), check=check)
    assert outcome.result.full_text == "bilan"
    assert agent.run.call_count == 1
    repo.persist_turn.assert_called_once()


def test_a_refused_output_is_reset_then_corrected_once():
    executor, agent, repo = _executor(_result("premier"), _result("corrigé"))
    check = _Check(["verdicts: k1 has no verdict"], [])
    outcome = executor.execute("4242", "prompt", plan=_plan(), check=check)
    assert outcome.result.full_text == "corrigé"
    assert agent.run.call_count == 2
    assert "CORRECTION verdicts: k1 has no verdict" in agent.run.call_args_list[1].args[1]
    repo.discard_turn.assert_any_call(outcome.turn_id)
    repo.abandon_turn.assert_any_call("base")
    repo.persist_turn.assert_called_once()


def test_a_second_refusal_fails_the_turn_and_writes_nothing():
    executor, agent, repo = _executor(_result("premier"), _result("second"))
    check = _Check(["plan: refused"], ["plan: refused again"])
    outcome = executor.execute("4242", "prompt", plan=_plan(), check=check)
    assert outcome.result.failure is FailureKind.IN_FLIGHT
    assert "plan: refused again" in outcome.result.error
    assert agent.run.call_count == 2
    repo.persist_turn.assert_not_called()
