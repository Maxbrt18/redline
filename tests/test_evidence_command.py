"""`redline evidence`: the grade, sources and value in force of a number of the engine."""

from __future__ import annotations

import sys

import pytest
from conftest import VAULT_ROOT

from redline.cli import evidence as command
from redline.model import cycle_templates


def _run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], vault,
         key: str) -> str:
    monkeypatch.setenv("VAULT_PATH", str(vault))
    monkeypatch.setattr(sys, "argv", ["redline evidence", "--key", key])
    assert command.main() == 0
    return capsys.readouterr().out


def test_a_number_shows_its_grade_its_sources_and_the_value_in_force(
        monkeypatch, capsys, tmp_path):
    out = _run(monkeypatch, capsys, tmp_path, "carbs_cap_g_h")
    assert "preuve modérée" in out and "[30 à 90]" in out
    assert "en vigueur : 90\n" in out
    assert "doi:10.1249/mss.0b013e31827205d1" in out and "contre :" in out


def test_an_instance_value_outside_the_range_is_called_its_own_convention(
        monkeypatch, capsys, tmp_path):
    default = cycle_templates.DEFAULT.read_text(encoding="utf-8")
    assert "taper_cut_pct = [41, 60]" in default
    (tmp_path / cycle_templates.INSTANCE_NAME).write_text(
        default.replace("taper_cut_pct = [41, 60]", "taper_cut_pct = [20, 30]", 1),
        encoding="utf-8")
    out = _run(monkeypatch, capsys, tmp_path, "taper_cut_pct")
    assert "= [20, 30] (convention de l'instance)" in out
    assert "= [41, 60] ;" in out or "= [41, 60]\n" in out


def test_a_rule_shows_its_grade_without_a_value(monkeypatch, capsys):
    out = _run(monkeypatch, capsys, VAULT_ROOT, "rules[n8]")
    assert out.startswith("rulebook:rules[n8] : convention") and "en vigueur" not in out


def test_a_vague_key_lists_the_matching_keys_and_an_unknown_one_says_so(
        monkeypatch, capsys, tmp_path):
    assert "précise la clé" in _run(monkeypatch, capsys, tmp_path, "pace")
    assert "Aucune affirmation" in _run(monkeypatch, capsys, tmp_path, "no-such-key")
