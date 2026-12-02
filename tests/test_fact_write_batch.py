"""`fact-write batch` writes several facts in one call, with the checks of single commands.

A weekly review settles every due prediction: one command each made one model request
each, and every request rereads the whole context. A batch takes them in one request. It
must accept exactly what single commands accept, and refuse before writing anything when
one entry is unreadable, so a half-parsed batch never leaves half its facts behind.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from conftest import load_script

from redline.model.errors import InputError, StorageError

fact_write = load_script("fact-write")

PREDICTION = "prediction --key sl-w49 --outcome true"
BREAK = ["break", "--key", "flu-w50", "--starts-on", "2030-12-09", "--ends-on", "2030-12-11"]


class _Store:
    def __init__(self, refuse_from: int | None = None):
        self.submitted: list[tuple[str, dict]] = []
        self.refuse_from = refuse_from

    def submit(self, kind, payload, *, command_key, turn_id, actor):
        if self.refuse_from is not None and len(self.submitted) + 1 >= self.refuse_from:
            raise StorageError("conflict")
        self.submitted.append((kind, payload))
        return SimpleNamespace(staged=bool(turn_id), result=True)


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.delenv("REDLINE_TURN_ID", raising=False)

    def invoke(entries, store):
        batch = tmp_path / "batch.json"
        batch.write_text(json.dumps(entries), encoding="utf-8")
        monkeypatch.setattr("redline.storage.open_store", lambda _actor: store)
        monkeypatch.setattr("sys.argv", ["fact-write", "batch", "--input", str(batch)])
        return fact_write.main()

    return invoke


def test_a_batch_reads_command_lines_and_argument_lists_with_the_single_parser():
    line, listed = fact_write.batch_entries(json.dumps([PREDICTION, BREAK]))

    assert line == fact_write.parser().parse_args(PREDICTION.split())
    assert listed == fact_write.parser().parse_args(BREAK)


def test_every_entry_is_written_in_order(run, capsys):
    store = _Store()

    assert run([PREDICTION, BREAK], store) == 0

    assert [payload.get("prediction_key") or payload.get("break_key")
            for _, payload in store.submitted] == ["sl-w49", "flu-w50"]
    assert capsys.readouterr().out.count("\n") == 2


def test_one_unreadable_entry_refuses_the_batch_before_any_write(run):
    store = _Store()

    with pytest.raises(InputError, match="entry 2"):
        run([PREDICTION, "prediction --key sl-w50 --outcome maybe", BREAK], store)

    assert store.submitted == []


def test_a_batch_inside_a_batch_is_refused():
    with pytest.raises(InputError, match="itself a batch"):
        fact_write.batch_entries(json.dumps([PREDICTION, "batch --input other.json"]))


def test_an_empty_or_malformed_batch_is_refused():
    for text in ("[]", "{}", json.dumps([3])):
        with pytest.raises(InputError):
            fact_write.batch_entries(text)


def test_a_store_refusal_says_where_the_batch_stopped(run):
    store = _Store(refuse_from=2)

    with pytest.raises(StorageError, match="stopped at entry 2, the 1 before it went through"):
        run([PREDICTION, BREAK], store)

    assert len(store.submitted) == 1
