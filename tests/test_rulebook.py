"""The rulebook: the instance's own, or the engine default; short, without history,
and what the coach reads is what the code applies."""

import datetime as dt
import os
import re
import tomllib
from pathlib import Path

import pytest
from conftest import VAULT_ROOT

from redline.analysis import permit_report
from redline.model import permit, rulebook, transitions, typography
from redline.model.errors import ConfigError

DEFAULT_TEXT = rulebook.DEFAULT.read_text(encoding="utf-8")


def _variant(tmp_path: Path, text: str) -> Path:
    (tmp_path / rulebook.FILENAME).write_text(text, encoding="utf-8")
    return tmp_path


def test_without_its_own_rulebook_a_vault_gets_the_engine_default(tmp_path):
    assert rulebook.load(tmp_path).source == rulebook.DEFAULT


def test_an_instance_rulebook_replaces_the_default_entirely(tmp_path):
    vault = _variant(tmp_path, DEFAULT_TEXT.replace("transitions_per_week = 1",
                                                    "transitions_per_week = 2"))
    book = rulebook.load(vault)
    assert book.source == vault / rulebook.FILENAME
    assert book.parameters.transitions_per_week == 2
    assert "2 par semaine au plus" in next(r.text for r in book.rules if r.id == "n8")


def test_the_current_rulebook_follows_vault_path(tmp_path, monkeypatch):
    vault = _variant(tmp_path, DEFAULT_TEXT.replace('slug = "terrain"', 'slug = "piste"'))
    monkeypatch.setenv("VAULT_PATH", str(vault))
    assert "piste" in transitions.kinds() and "terrain" not in transitions.kinds()
    assert transitions.label("piste") == "terrain neuf"


def test_an_edited_rulebook_is_read_again_without_restart(tmp_path):
    vault = _variant(tmp_path, DEFAULT_TEXT)
    assert rulebook.load(vault).parameters.gate_trend_weeks == 2
    path = vault / rulebook.FILENAME
    path.write_text(DEFAULT_TEXT.replace("gate_trend_weeks = 2", "gate_trend_weeks = 3"), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert rulebook.load(vault).parameters.gate_trend_weeks == 3


def test_a_cited_threshold_is_the_applied_value_said_in_french():
    book = rulebook.current()
    gate = next(rule for rule in book.rules if rule.id == "po")
    pain = next(rule for rule in book.rules if rule.id == "n3")
    assert "1,5/10" in gate.text and "{" not in book.render()
    assert pain.text.startswith("plafond 2/10")


def test_the_wake_trace_cutoff_is_a_local_time():
    book = rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT)
    assert book.parameters.wake_trace_until.isoformat() == "14:00:00"
    assert book.parameters.spoken()["wake_trace_until"] == "14:00"


@pytest.mark.parametrize("change, message", [
    (("gate_effort_peak = 2", "gate_effort_peak = 2\ncap_douleur = 3"), "unknown"),
    (("plafond {pain_cap}/10", "plafond {douleur_max}/10"), "unknown threshold douleur_max"),
    (('id = "n8"', 'id = "n9"'), "missing from the rulebook: n8"),
    (('slug = "terrain"', 'slug = "descent"'), "duplicate transition: descent"),
    (("gear_alert_pct = 90\n", "gear_alert_pct = 90\nassimilation_weeks = []\n"), "unknown"),
    (('slug = "terrain"', 'slug = "Terrain neuf"'), "slug"),
    (('wake_trace_until = "14:00"', 'wake_trace_until = "14h"'), "HH:MM"),
    (("gear_alert_pct = 90\n", ""), "gear_alert_pct"),
    (('missed_cutoff = "22:00"', 'missed_cutoff = "22h"'), "HH:MM"),
    (("permit_min_runs = 5\n", ""), "permit thresholds go together, missing permit_min_runs"),
    (("permit_minor_pct = 15\n", ""), "graded permit thresholds go together"),
])
def test_a_malformed_rulebook_is_refused_with_its_reason(tmp_path, change, message):
    old, new = change
    assert old in DEFAULT_TEXT
    with pytest.raises(rulebook.RulebookError, match=message):
        rulebook.load(_variant(tmp_path, DEFAULT_TEXT.replace(old, new, 1)))


BASE_LEVEL = '{ slug = "2", value = 2, label = "2", role = "base" }'
BELOW_LEVEL = '{ slug = "1", value = 1, label = "1", role = "below_base" }'
CAP_LEVEL = 'label = "Zone acceptable : jusqu’à 5, calmée le lendemain matin.", role = "cap"'
SEVERE_LEVEL = 'label = "Au-delà de 5 : zone à risque élevé.", role = "severe"'


@pytest.mark.parametrize("change, message", [
    ((BASE_LEVEL, BASE_LEVEL.replace('"base"', '"below_base"')),
     "exactly one level has role base"),
    ((BELOW_LEVEL, BELOW_LEVEL.replace('"below_base"', '"above_base"')), "roles out of order"),
    ((BELOW_LEVEL, BELOW_LEVEL.replace('"below_base"', '"top"')), "unknown"),
    ((BELOW_LEVEL, BELOW_LEVEL.replace('value = 1', 'value = 3')), "strictly increase"),
    ((BELOW_LEVEL, BELOW_LEVEL.replace('slug = "1"', 'slug = "0"')), "duplicate slug 0"),
    ((SEVERE_LEVEL, SEVERE_LEVEL.replace(', role = "severe"', '')),
     "exactly one level has role severe"),
    ((CAP_LEVEL + " },\n  { value = 6, " + SEVERE_LEVEL,
      CAP_LEVEL.replace('"cap"', '"severe"') + " },\n  { value = 6, "
      + SEVERE_LEVEL.replace('"severe"', '"cap"')), "roles out of order"),
    (("step = 1", "step = 0.4"), "not a multiple of step"),
    (("gate_effort_peak = 2", "gate_effort_peak = 6"), "above the effort-pain cap 5"),
    (("[scales.effort_pain]", "[scales.effort]"), "unknown"),
])
def test_a_pain_scale_without_its_roles_in_order_is_refused(tmp_path, change, message):
    old, new = change
    assert old in DEFAULT_TEXT
    with pytest.raises(rulebook.RulebookError, match=message):
        rulebook.load(_variant(tmp_path, DEFAULT_TEXT.replace(old, new, 1)))


def test_the_default_scales_follow_the_pain_monitoring_zones():
    """Silbernagel & Crossley 2015: 0-2 safe, 2-5 acceptable, above 5 high risk."""
    scales = rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT).scales
    effort, trace = scales.effort_pain, scales.morning_trace
    assert (effort.lowest, effort.cap, effort.severe, effort.highest) == (0, 5, 6, 10)
    assert trace.base.value == 2 and trace.above_base(3) and not trace.above_base(2)
    assert not effort.above_cap(5) and effort.above_cap(5.5)


def test_the_rules_read_a_pain_on_its_own_scale_by_role():
    """The same morning value is the base on one scale and above it on another."""
    sam = rulebook.current().scales.morning_trace
    generic = rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT).scales.morning_trace
    assert sam.reaches_base(1) and not generic.reaches_base(1)
    assert sam.above_base(2) and not generic.above_base(2)
    assert sam.level("very-light").value == 0.5 and generic.level("very-light") is None


def test_the_default_rulebook_declares_every_rule_the_engine_enforces():
    ids = {entry["id"] for entry in tomllib.loads(DEFAULT_TEXT)["rules"]}
    assert set(rulebook.ENFORCED) <= ids


def test_the_rulebook_is_short_enough_to_travel_with_every_packet():
    # It is injected on every N1+ turn: a rulebook that grows becomes a palimpsest
    # again. Raising this cap requires removing a rule, not adding one.
    assert len(rulebook.render().split()) <= 400


def test_the_rulebook_uses_only_phone_friendly_signs():
    assert [glyph for glyph in typography.BANNED_GLYPHS if glyph in rulebook.render()] == []


def test_the_default_carries_no_history():
    """The rule in force, never its history: no date in the engine default."""
    assert not re.search(r"20\d\d-\d\d-\d\d|\bW\d\d\b", rulebook.render())


def test_no_fixed_percentage_bounds_the_long_run():
    """The progression of the long run is judged, no fixed percentage bounds it.
        The only percentages left are those of assimilation (n2) and of the pain
        reduction (n3)."""
    for rule in rulebook.current().rules:
        if rule.id in {"n2", "n3"}:
            continue
        assert not re.search(r"\d+\s?%", rule.text), rule.id
    assert "sans pourcentage fixe" in rulebook.render()


def test_every_rule_names_an_owner_that_exists():
    for rule in rulebook.current().rules:
        for owner in rule.owner.split(" ; "):
            path = owner.split(" §")[0].split(" 20")[0].strip()
            assert (VAULT_ROOT / path).exists(), f"{rule.id}: owner missing {path}"


def test_a_rulebook_without_fuelling_thresholds_states_no_ceiling(tmp_path):
    """An instance rulebook written before the thresholds stays valid; none applies."""
    text = "\n".join(line for line in DEFAULT_TEXT.splitlines()
                     if not line.startswith(("carbs_cap_g_h", "carbs_mix_above_g_h")))
    rules = text.split("\n[[rules]]\nid = \"f1\"")[0]
    book = rulebook.load(_variant(tmp_path, rules + "\n"))
    assert book.parameters.carbs_cap_g_h is None
    assert book.parameters.carbs_mix_above_g_h is None
    assert "carbs_cap_g_h" not in book.parameters.spoken()


def test_the_fuelling_rule_cites_the_thresholds_it_applies():
    book = rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT)
    rule = next(rule for rule in book.rules if rule.id == "f1")
    assert f"au plus {book.parameters.carbs_cap_g_h} g/h" in rule.text
    assert f"au-delà de {book.parameters.carbs_mix_above_g_h} g/h" in rule.text


def test_the_default_quality_rule_states_its_parameter_not_an_athletes_choice():
    """How many qualities a week, and which kinds, belong to an instance: the default rule
    cites the applied value and names no session kind it forbids."""
    book = rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT)
    rule = next(rule for rule in book.rules if rule.id == "n1")
    assert rule.text.startswith(f"{book.parameters.quality_sessions_per_week} par semaine au plus")
    assert "VMA" not in rule.text


def test_a_rulebook_without_permit_thresholds_judges_no_permit(tmp_path, monkeypatch):
    """An instance rulebook written before the thresholds stays valid; no permit is read."""
    text = "\n".join(line for line in DEFAULT_TEXT.splitlines()
                     if not line.startswith("permit_"))  # base and graded alike
    monkeypatch.setenv("VAULT_PATH", str(_variant(tmp_path, text + "\n")))
    assert permit.declared() is None
    with pytest.raises(ConfigError, match="permit thresholds"):
        permit.thresholds()
    assert permit_report.report(store=None, today=dt.date(2030, 10, 1)) == []


def test_the_raw_duration_guard_needs_the_graded_thresholds(tmp_path):
    text = "\n".join(line for line in DEFAULT_TEXT.splitlines()
                     if not line.startswith(rulebook.PERMIT_GRADED_PARAMETERS))
    with pytest.raises(rulebook.RulebookError, match="permit_raw_guard_pct needs the graded"):
        rulebook.load(_variant(tmp_path, text + "\n"))


def test_graded_permit_thresholds_need_the_permit_itself(tmp_path):
    text = "\n".join(line for line in DEFAULT_TEXT.splitlines()
                     if not line.startswith(rulebook.PERMIT_PARAMETERS))
    with pytest.raises(rulebook.RulebookError, match="need the permit thresholds"):
        rulebook.load(_variant(tmp_path, text + "\n"))


@pytest.mark.parametrize("key", ["cycle_ramp_max_pct", "cycle_long_step_max_pct",
                                 "cycle_held_weeks", "cycle_start_weeks", "cycle_floor_pct",
                                 "cycle_proposal_days", "cycle_week_tolerance_pct"])
def test_every_week_is_planned_so_the_cycle_thresholds_are_required(tmp_path, key):
    lines = [line for line in DEFAULT_TEXT.splitlines() if not line.startswith(f"{key} =")]
    with pytest.raises(rulebook.RulebookError, match=f"{key}' missing"):
        rulebook.load(_variant(tmp_path, "\n".join(lines) + "\n"))


def test_the_retired_skeleton_keys_are_refused(tmp_path):
    text = DEFAULT_TEXT.replace("cycle_ramp_max_pct", "skeleton_ramp_max_pct")
    with pytest.raises(rulebook.RulebookError, match="skeleton_ramp_max_pct"):
        rulebook.load(_variant(tmp_path, text))


def _grades(book: rulebook.Rulebook) -> dict[str, str]:
    return {rule.id: rule.grade for rule in book.rules}


def test_a_default_rule_takes_its_grade_from_the_evidence_register():
    grades = _grades(rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT))
    assert grades["f1"] == "preuve modérée"
    assert grades["n8"] == "convention"
    assert "(preuve modérée)" in rulebook.parse(DEFAULT_TEXT, rulebook.DEFAULT).render()


def test_a_cited_value_outside_its_published_range_makes_the_rule_the_instances(tmp_path):
    inside = DEFAULT_TEXT.replace("carbs_cap_g_h = 90", "carbs_cap_g_h = 60")
    outside = DEFAULT_TEXT.replace("carbs_cap_g_h = 90", "carbs_cap_g_h = 120")
    assert _grades(rulebook.parse(inside, rulebook.DEFAULT))["f1"] == "preuve modérée"
    assert _grades(rulebook.parse(outside, rulebook.DEFAULT))["f1"] == "convention de l'instance"


def test_a_declared_grade_and_an_unknown_rule_keep_working_without_migration():
    declared = DEFAULT_TEXT.replace('id = "n5"\ntitle = "Pas de rattrapage"',
                                    'id = "n5"\ntitle = "Pas de rattrapage"\ngrade = "pari"')
    added = DEFAULT_TEXT.replace('id = "n5"', 'id = "n9"')
    assert _grades(rulebook.parse(declared, rulebook.DEFAULT))["n5"] == "pari"
    assert _grades(rulebook.parse(added, rulebook.DEFAULT))["n9"] == "convention de l'instance"
    assert rulebook.current().rules, "the fictional vault still declares its own grades"
