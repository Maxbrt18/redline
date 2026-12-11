"""`redline evidence-check`: Crossref's notices on the register's sources, offline."""

from __future__ import annotations

import io
import json
import sys
import urllib.error

import pytest

from redline.cli import evidence_check
from redline.integrations import crossref
from redline.model.errors import ExternalError

DOI = "10.1000/test.1"


def _answer(items: list[dict]):
    def opener(request, timeout):
        assert "filter=updates%3A10.1000%2Ftest.1" in request.full_url
        assert "redline" in request.get_header("User-agent")
        return io.BytesIO(json.dumps({"message": {"items": items}}).encode())
    return opener


def test_a_notice_is_read_from_the_work_that_updates_the_doi():
    items = [{"DOI": "10.1000/notice", "update-to": [
        {"DOI": DOI.upper(), "type": "retraction", "updated": {"date-parts": [[2024, 3, 1]]}},
        {"DOI": "10.1000/other", "type": "correction"}]}]
    found = crossref.notices(DOI, opener=_answer(items), sleep=lambda _: None)
    assert found == [crossref.Notice("retraction", "10.1000/notice", "2024-03-01")]


def test_an_unreachable_crossref_is_an_external_error():
    def opener(request, timeout):
        raise urllib.error.URLError("down")
    with pytest.raises(ExternalError, match="Crossref unavailable"):
        crossref.notices(DOI, opener=opener, sleep=lambda _: None)


def test_a_retraction_fails_the_check_and_a_correction_does_not(monkeypatch, capsys):
    kinds = {"wang-2023": "correction", "bosquet-2007": "retraction"}
    monkeypatch.setattr(crossref, "notices", lambda doi: [
        crossref.Notice(kind, "10.1000/n", "") for source, kind in kinds.items()
        if doi == evidence_check.evidence.load().sources[source].doi])
    monkeypatch.setattr(sys, "argv", ["redline evidence-check", "--source", "wang-2023"])
    assert evidence_check.main() == 0
    monkeypatch.setattr(sys, "argv", ["redline evidence-check", "--source", "bosquet-2007",
                                      "--source", "riegel-1981"])
    assert evidence_check.main() == 1
    out = capsys.readouterr().out
    assert "bosquet-2007 (10.1249/mss.0b013e31806010e0): retraction" in out
    assert "not checked: riegel-1981" in out
