import json
from datetime import datetime
from datetime import time as dtime
from unittest.mock import MagicMock

import pytest
from conftest import FakeAgent

from redline.service.proactive import ProactiveJob
from redline.service.proactive_messages import (
    CLOSED_KINDS,
    compose_closed_proactive,
)


@pytest.mark.parametrize("kind,detail,fragment", [
    ("silence", "4", "4 jours"),
    ("ledger_incomplete", json.dumps({
        "date": "2026-08-22", "type": "easy", "missing": ["rpe", "pain"],
        "markers": ["2026-08-22:easy:rpe", "2026-08-22:easy:pain"],
    }), "pic de douleur"),
    ("missed_session", '{"title":"EF 7 km"}', "EF 7 km"),
    ("gut_review", '{"title":"SL","target_g_h":60}', "glucides par heure"),
    ("gear_alert", '{"name":"Novablast","km":540.2,"limit":600}', "540.2 km"),
    ("operator_message", '{"text":"Bilan W39 : semaine tenue."}', "Bilan W39"),
    ("cycle_transition", json.dumps({"kind": "general", "level": "maintain",
                                     "starts_on": "2030-W49", "weeks": 4, "volume_km": 47.5}),
     "lundi 02/12 : Préparation générale « maintenir », 4 semaines, jusqu’à 47,5 km"),
    ("cycle_transition", json.dumps({"kind": "general", "level": "maintain",
                                     "starts_on": "2030-W49", "weeks": 2, "volume_km": 40,
                                     "preparation_from": "2030-W51"}),
     "« maintenir », jusqu'au début de la préparation (au plus tôt le lundi 16/12), jusqu’à 40"),
    ("cycle_transition", json.dumps({"kind": "general", "level": "maintain",
                                     "starts_on": "2030-W49", "weeks": 4, "volume_km": 47.5,
                                     "preparation_from": "2030-W49"}),
     "4 semaines au plus, jusqu’à 47,5 km par semaine ; la préparation peut commencer dès ce "
     "lundi."),
    ("cycle_transition", json.dumps({"kind": "recovery", "level": None,
                                     "starts_on": "2030-W49", "weeks": 1, "volume_km": 20}),
     "Récupération, 1 semaine, jusqu’à 20 km"),
])
def test_closed_initiatives_are_rendered_from_their_typed_detail(kind, detail, fragment):
    rendered = compose_closed_proactive(kind, detail)

    assert rendered is not None
    assert fragment in rendered.text


def test_only_explicitly_closed_kinds_skip_judgement():
    assert compose_closed_proactive("morning", "{}") is None
    assert "morning" not in CLOSED_KINDS
    assert compose_closed_proactive("calibration_eve", '{"title":"SL"}') is None  # removed
    assert compose_closed_proactive("operator_message", '{"text":"  "}') is None
    assert compose_closed_proactive("cycle_transition", '{"kind":"preparation-x"}') is None


@pytest.mark.parametrize("kind,detail", [
    ("silence", "4"),
    ("missed_session", '{"title":"EF"}'),
    ("gut_review", '{"title":"SL"}'),
    ("gear_alert", '{"name":"Novablast","km":540,"limit":600}'),
    ("operator_message", '{"text":"Bilan W39 : semaine tenue."}'),
])
def test_bot_delivers_closed_initiatives_without_waking_the_agent(
        make_bot, store, kind, detail):
    agent = FakeAgent()
    bot = make_bot(
        agent=agent, proactive_active_start=dtime(0, 0))

    store._session_cycles.append({"id": "test-cycle", "state": "missed"})
    store.proactive.enqueue_job("missed-session:test-cycle", kind, detail, 0)
    bot._respond_proactive(ProactiveJob(psid="4242", kind=kind, prompt="", detail=detail,
                                       job_id="missed-session:test-cycle"))

    assert agent.calls == []
    bot._client.send_burst.assert_called_once()


@pytest.mark.parametrize("state", ["completed", "closed", "cancelled", "planned"])
def test_a_queued_missed_session_is_rechecked_before_delivery(make_bot, store, state):
    bot = make_bot(proactive_active_start=dtime(0, 0))
    store._session_cycles.append({"id": "test-cycle", "state": state})
    job_id = "missed-session:test-cycle"
    store.proactive.enqueue_job(job_id, "missed_session", '{"title":"Renfo A"}', 0)
    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="missed_session", prompt="", detail='{"title":"Renfo A"}',
        job_id=job_id))
    bot._client.send_burst.assert_not_called()
    assert store.proactive.jobs()[0]["status"] == "done"


def test_closed_ledger_claim_marks_exactly_the_cells_that_were_delivered(make_bot, store):
    detail = json.dumps({
        "date": "2026-08-22", "type": "easy", "missing": ["rpe"],
        "markers": ["cell-1"],
    })
    bot = make_bot(
        proactive_active_start=dtime(0, 0))
    bot._repo.pending_ledger_cells.return_value = [
        {"date": "2026-08-22", "type": "easy", "missing": ["rpe"]}]

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="ledger_incomplete", prompt="", detail=detail))

    assert store.proactive.marked("asked:2026-08-22:easy:rpe")


def test_a_closed_claim_asks_one_metric_and_marks_only_that_metric():
    rendered = compose_closed_proactive("ledger_incomplete", json.dumps({
        "date": "2026-09-05", "type": "easy", "missing": ["rpe", "pain", "enjoyment"],
        "markers": ["rpe", "pain", "enjoyment"],
    }))
    assert "pic de douleur" in rendered.text
    assert "RPE" not in rendered.text and "plaisir" not in rendered.text
    assert rendered.markers == ("pain",)




def test_a_queued_wake_claim_is_discarded_without_message_or_agent(make_bot, store):
    bot = make_bot(proactive_active_start=dtime(0, 0))
    detail = json.dumps({
        "date": "2026-09-14", "type": "wake-trace", "missing": ["pain"],
        "markers": ["2026-09-14:wake-trace:pain"],
    })
    job_id = "cells:2026-09-15"
    store.proactive.enqueue_job(job_id, "ledger_incomplete", detail, 0)

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="ledger_incomplete", prompt="", detail=detail,
        job_id=job_id))

    bot._client.send_burst.assert_not_called()
    assert bot._agent.calls == []
    assert store.proactive.jobs()[0]["status"] == "done"


def test_a_queued_claim_does_not_repeat_a_value_received_since_it_was_queued(make_bot, store):
    bot = make_bot(proactive_active_start=dtime(0, 0))
    bot._repo.pending_ledger_cells.return_value = []
    detail = json.dumps({"date": "2026-09-05", "type": "easy", "missing": ["rpe"]})
    store.proactive.enqueue_job("cells:test", "ledger_incomplete", detail, 0)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="ledger_incomplete", prompt="",
                                       detail=detail, job_id="cells:test"))
    bot._client.send_burst.assert_not_called()
    assert store.proactive.jobs()[0]["status"] == "done"


def test_queued_rotation_check_is_discarded_without_message_or_agent(make_bot):
    bot = make_bot()
    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="gear_alert", detail='{"reason":"rotation","name":"Mach 7"}',
        prompt="rotation"))
    bot._client.send_text.assert_not_called()
    bot._client.send_burst.assert_not_called()
    assert bot._agent.calls == []


@pytest.mark.parametrize("kind,detail,tracked", [
    ("missed_session", '{"title":"EF 7 km"}', True),
    ("gut_review", '{"title":"SL"}', True),
    ("gear_alert", '{"name":"Novablast","km":540,"limit":600}', True),
    ("ledger_incomplete", json.dumps({
        "date": "2026-08-22", "type": "easy", "missing": ["rpe"], "markers": ["m"]}), True),
    # Neither debt nor agenda: social check-in, text written outside the service.
    ("silence", "4", False),
    ("operator_message", '{"text":"Bilan W39 : semaine tenue."}', False),
])
def test_a_closed_render_names_the_information_it_expects(kind, detail, tracked):
    rendered = compose_closed_proactive(kind, detail)
    assert bool(rendered.question) is tracked
    # Matching after delivery requires an exact substring of the text that was sent.
    assert rendered.question in rendered.text


def test_a_delivered_closed_question_is_tracked_and_never_asked_twice(make_bot, store):
    """Without `turn_id`, the question of a closed rendering never entered the
        question memory, so nothing prevented asking it again."""
    bot = make_bot(proactive_active_start=dtime(0, 0))
    detail = '{"title":"SL","target_g_h":60}'
    expected = compose_closed_proactive("gut_review", detail).question

    store.proactive.enqueue_job("gut:1", "gut_review", detail, 0)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="gut_review", prompt="",
                                        detail=detail, job_id="gut:1"))
    bot._client.send_burst.assert_called_once()
    assert store._conversation[-1]["questions"] == (expected,)
    assert store.question_known("4242", expected)

    store.proactive.enqueue_job("gut:2", "gut_review", detail, 0)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="gut_review", prompt="",
                                        detail=detail, job_id="gut:2"))
    bot._client.send_burst.assert_called_once()
    assert {job["status"] for job in store.proactive.jobs()} == {"done"}


def test_an_unreadable_question_memory_does_not_swallow_a_collection(make_bot, store,
                                                                      monkeypatch):
    bot = make_bot(proactive_active_start=dtime(0, 0))
    detail = '{"title":"SL"}'

    def broken(psid, text):
        raise RuntimeError("base indisponible")

    monkeypatch.setattr(store, "question_known", broken)
    store.proactive.enqueue_job("gut:1", "gut_review", detail, 0)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="gut_review", prompt="",
                                        detail=detail, job_id="gut:1"))
    bot._client.send_burst.assert_called_once()


def _connected_notebook(bot, connected=True):
    notebook = MagicMock()
    notebook.connected.return_value = connected
    notebook.capture.return_value = []
    bot._delivery.notebook = notebook
    return notebook


def test_with_a_connected_notebook_the_evening_claim_points_to_the_notebook(
        make_bot, store):
    """The reply in Messenger cost a coach turn for a figure the logbook takes in one
        tap. The reminder lists everything and points to the logbook."""
    agent = FakeAgent()
    bot = make_bot(agent=agent, proactive_active_start=dtime(0, 0))
    _connected_notebook(bot)
    bot._repo.pending_ledger_cells.return_value = [
        {"date": "2026-10-08", "type": "easy", "missing": ["rpe", "pain", "enjoyment"]}]

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="ledger_incomplete", prompt="", detail=json.dumps(
            {"date": "2026-10-08", "type": "easy", "missing": ["rpe"]})))

    assert agent.calls == []
    text = bot._client.send_burst.call_args.args[1]
    assert text == ("Ta séance EF du 08/10 attend encore ton pic de douleur, ton RPE et "
                    "ton plaisir : un tap dans le carnet.")
    # One reminder per cell: the next day, the safety net does not ask for it again.
    assert store.proactive.marked("asked:2026-10-08:easy:rpe")
    assert store.proactive.marked("asked:2026-10-08:easy:enjoyment")


def test_without_a_connected_notebook_the_evening_claim_still_asks_in_messenger(
        make_bot, store):
    bot = make_bot(proactive_active_start=dtime(0, 0))
    _connected_notebook(bot, connected=False)
    bot._repo.pending_ledger_cells.return_value = [
        {"date": "2026-10-08", "type": "easy", "missing": ["rpe"]}]

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="ledger_incomplete", prompt="", detail=json.dumps(
            {"date": "2026-10-08", "type": "easy", "missing": ["rpe"]})))

    assert "RPE global sur 10" in bot._client.send_burst.call_args.args[1]




def test_the_notebook_note_reaches_the_turns_that_used_to_ask(make_bot):
    from redline.service.prompts import NOTEBOOK_NOTE

    bot = make_bot()
    _connected_notebook(bot)
    moment = datetime(2026, 10, 9, 7, 30)
    for kind, expected in (("strava_debrief", True), ("morning", True),
                           ("strava_debrief_late", True), ("weekly", False)):
        prompt, _, _ = bot._proactive_prompt(
            ProactiveJob(psid="4242", kind=kind, prompt="", detail=""), "", moment)
        assert (NOTEBOOK_NOTE in prompt) is expected, kind
    _connected_notebook(bot, connected=False)
    prompt, _, _ = bot._proactive_prompt(
        ProactiveJob(psid="4242", kind="morning", prompt="", detail=""), "", moment)
    assert NOTEBOOK_NOTE not in prompt


def test_a_stored_notebook_button_replays_as_its_text_alone():
    from redline.service.delivery import StoredDelivery, TextPart, envelope_from_payload

    payload = {"parts": [{"kind": "notebook_button", "text": "Il manque ton RPE."}]}
    replayed = envelope_from_payload(StoredDelivery("proactive:cells", "4242", "failed", payload))
    assert replayed.parts == (TextPart("Il manque ton RPE.", "text"),)


def test_the_wake_reminder_points_to_the_notebook_and_accepts_a_chat_answer(
        make_bot, store):
    agent = FakeAgent()
    bot = make_bot(agent=agent, proactive_active_start=dtime(0, 0))
    notebook = _connected_notebook(bot)
    notebook.wake_reminder_due.return_value = True
    store.proactive.enqueue_job("wake-trace:1", "wake_trace", "", 0)

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="wake_trace", prompt="", detail="", job_id="wake-trace:1"))

    assert agent.calls == []
    text = bot._client.send_burst.call_args.args[1]
    assert "aucune, très légère, légère ou nette ?" in text and "réponds-moi ici" in text


def test_a_wake_trace_given_before_half_past_ten_cancels_the_reminder(make_bot, store):
    bot = make_bot(proactive_active_start=dtime(0, 0))
    notebook = _connected_notebook(bot)
    notebook.wake_reminder_due.return_value = False
    store.proactive.enqueue_job("wake-trace:1", "wake_trace", "", 0)

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="wake_trace", prompt="", detail="", job_id="wake-trace:1"))

    bot._client.send_burst.assert_not_called()
    assert store.proactive.jobs()[0]["status"] == "done"


def test_the_wake_reminder_follows_the_notebook_wake_ask():
    from redline.service.notebook import NotebookService

    service = NotebookService.__new__(NotebookService)
    board = MagicMock()
    service.board = lambda: board
    board.asks.return_value = [{"id": "wake:2026-10-09", "type": "wake"}]
    assert service.wake_reminder_due() is True
    board.asks.return_value = [{"id": "cell:x:rpe", "type": "cells"}]
    assert service.wake_reminder_due() is False


def test_with_a_connected_notebook_the_gut_review_points_to_the_fuel_registry(
        make_bot, store):
    """Five fuel questions in Messenger would cost a coach turn each answer; the notebook
    takes them one tap each, so the review only points there and awaits no reply."""
    bot = make_bot(proactive_active_start=dtime(0, 0))
    _connected_notebook(bot)
    detail = '{"title":"SL","target_g_h":60}'
    store.proactive.enqueue_job("gut:1", "gut_review", detail, 0)

    bot._respond_proactive(ProactiveJob(psid="4242", kind="gut_review", prompt="",
                                        detail=detail, job_id="gut:1"))

    text = bot._client.send_burst.call_args.args[1]
    assert text.startswith("Ton retour carburant sur SL t’attend dans le carnet")
    assert not store.question_known("4242", text)


def test_the_notebook_command_sends_the_link_to_paste_as_text(make_bot):
    bot = make_bot()
    notebook = _connected_notebook(bot)
    notebook.link.return_value = "https://coach.example/carnet#t=jeton"
    assert bot._run_command("4242", "/carnet")
    psid, text = bot._client.send_text.call_args.args
    assert psid == "4242" and text.endswith("\nhttps://coach.example/carnet#t=jeton")
    bot._client.send_button.assert_not_called()


def test_the_athlete_s_answer_to_a_proposal_is_settled_without_the_agent(make_bot, store):
    import datetime as dt
    import uuid
    agent = FakeAgent()
    bot = make_bot(agent=agent)
    version = uuid.uuid4()
    store.cycles_open[version] = (dt.date(2031, 1, 6), ("2031-W02",))
    bot._client.send_text.return_value = MagicMock(ok=True, messages=())

    def answer(payload, message_id):
        store.claim_inbound(message_id, "4242", "postback", payload)
        bot.submit_event("4242", "postback", payload, message_id=message_id)

    answer(f"cycle-take:{version}", "m-1")
    [taken] = bot._client.send_text.call_args_list
    assert "la préparation commence le lundi 06/01" in taken.args[1]
    assert "2031-W02 déjà écrite" in taken.args[1]
    answer(f"cycle-take:{version}", "m-2")
    assert "n’est plus ouverte" in bot._client.send_text.call_args.args[1]
    answer(f"cycle-later:{version}", "m-3")
    assert "rien ne change" in bot._client.send_text.call_args.args[1]
    answer("cycle-take:not-a-uuid", "m-4")
    assert "n’est plus ouverte" in bot._client.send_text.call_args.args[1]
    assert agent.calls == []
    assert not store.pending_inbound(), "each answer is settled"


def test_a_proposal_goes_out_with_its_two_answers(make_bot, store):
    import uuid
    bot = make_bot(proactive_active_start=dtime(0, 0))
    detail = json.dumps({"version_id": str(uuid.uuid4()), "race": "Semi",
                         "candidate": "balanced", "starts_on": "2031-W02", "weeks": 13,
                         "peak_km": 36.0, "long_run_km": 12.0, "flagships": 0, "risks": 0,
                         "expires_on": "2031-01-11"})
    store.proactive.enqueue_job("cycle-proposal:x", "cycle_proposal", detail, 0)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="cycle_proposal", prompt="",
                                       detail=detail, job_id="cycle-proposal:x"))
    bot._client.send_quick_replies.assert_called_once()
    _, text, replies = bot._client.send_quick_replies.call_args.args[:3]
    assert text.startswith("Je te propose une préparation pour « Semi »")
    assert [title for title, _ in replies] == ["Je la prends", "Pas maintenant"]
