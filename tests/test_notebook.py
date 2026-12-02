"""The notebook files reviews and strength sessions without reading their prose, and
re-reads the plan first."""

import datetime as dt
from unittest.mock import MagicMock

import pytest
from conftest import ENGINE_ROOT

from redline.service import clock
from redline.service.delivery import EnvelopeBuilder
from redline.service.notebook import NotebookService, period_day, review_period
from redline.service.plans import PlanStatus


def test_periods_belong_to_the_job_even_when_it_retries_next_month():
    assert review_period('proactive:weekly:2026-W39') == ('weekly', '2026-W39')
    assert review_period('proactive:monthly:2027-01') == ('monthly', '2026-12')
    assert period_day('weekly', '2026-W39', dt.date(2030, 1, 1)) == dt.date(2026, 9, 27)
    assert review_period('reactive:weekly:2026-W39') == ('other', '')
    with pytest.raises(ValueError):
        period_day('weekly', '2026-W99', dt.date.today())


def test_capture_files_the_review_text_under_the_jobs_period():
    store = MagicMock()
    store.source_entries.return_value = []
    notebook = NotebookService(store, MagicMock(), MagicMock(), ENGINE_ROOT, 'https://coach.test')
    envelope = EnvelopeBuilder('4242', 'proactive:weekly:2026-W39').text('Le bilan exact').build()
    notebook.capture(envelope)
    [saved] = store.save_many.call_args.args[2]
    assert saved['kind'] == 'weekly'
    assert saved['body'] == 'Le bilan exact'
    assert saved['period'] == '2026-W39'
    assert saved['occurred_on'] == dt.date(2026, 9, 27)
    store.source_entries.return_value = ['id-existant']
    assert notebook.capture(envelope) == ['id-existant']


def test_capture_files_the_announced_strength_session_with_its_snapshot():
    store = MagicMock()
    store.source_entries.return_value = []
    notebook = NotebookService(store, MagicMock(), MagicMock(), ENGINE_ROOT, 'https://coach.test')
    session = {'sid': 'w36-renfo-a-2026-09-06', 'date': '2026-09-06', 'title': 'Renfo A'}
    envelope = (EnvelopeBuilder('4242', 'proactive:strength-card:x').text('Ton renfo du jour')
                .strength_session(session).build())
    notebook.capture(envelope)
    [saved] = store.save_many.call_args.args[2]
    assert saved['kind'] == 'strength'
    assert saved['snapshot'] == session
    assert saved['occurred_on'] == dt.date(2026, 9, 6)


def test_an_ordinary_reply_leaves_nothing_in_the_notebook():
    store = MagicMock()
    store.source_entries.return_value = []
    notebook = NotebookService(store, MagicMock(), MagicMock(), ENGINE_ROOT, 'https://coach.test')
    assert notebook.capture(EnvelopeBuilder('4242', 'reactive:1').text('Oui').build()) == []
    store.save_many.assert_not_called()


def test_current_never_launches_a_stale_or_held_plan(monkeypatch):
    repo, state, store = MagicMock(), MagicMock(), MagicMock()
    service = NotebookService(store, repo, state, ENGINE_ROOT, 'https://coach.test')
    repo.validate_weekly_plan.return_value = PlanStatus.STALE
    assert service.launch('4242', 'old') is None
    state.issue_strength_link.assert_not_called()
    monkeypatch.setattr(clock, 'today', lambda: dt.date(2026, 10, 2))
    repo.validate_weekly_plan.return_value = PlanStatus.AWAITING
    repo.active_revision.return_value = {'revision': 1, 'sessions': [{
        'id': 'a', 'date': '2026-10-02', 'kind': 'strength', 'workout': 'strength', 'routine': 'a',
        'status': 'planned', 'strength': {}}], 'gates': [{
            'id':'hold', 'due':'2026-10-02', 'when':'before', 'holds':['a'],
            'question':'Comment va la blessure ?', 'on_fail':'Repos'}]}
    assert service.current()['status'] == 'blocked'
    assert service.launch('4242', 'old') is None


def test_launch_checks_the_exact_version_shown_to_the_user(monkeypatch):
    service = NotebookService(MagicMock(), MagicMock(), MagicMock(), ENGINE_ROOT, 'https://coach.test')
    monkeypatch.setattr(service, 'current', lambda: {'status':'ready', 'signature':'new', 'session':{'sid':'a'}})
    assert service.launch('4242', 'old') is None
    service.state.issue_strength_link.assert_not_called()
