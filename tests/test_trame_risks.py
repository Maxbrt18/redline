"""Every risk a trame may carry is told to the coach and known to the app."""

from __future__ import annotations

import datetime as dt
import typing

from conftest import CATALOGUE

from redline.analysis import cycle_report
from redline.coach.fr import cycle as text
from redline.model import cycle_templates
from redline.model import notebook_views as views
from redline.model import plan_generator as generator
from redline.model.plan_generator import TrameRisk
from redline.model.vocabulary import RaceTerrain

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)


def test_every_risk_has_its_words_for_the_coach_and_its_place_in_the_app_contract():
    assert set(text.RISK_TEXT) == {str(kind) for kind in TrameRisk}
    [kind] = [value for name, value in typing.get_type_hints(views.PlanRisk).items()
              if name == "kind"]
    assert set(typing.get_args(kind)) == {str(kind) for kind in TrameRisk}


def test_a_trame_under_the_method_s_runs_is_told_to_the_coach_not_dropped():
    inputs = generator.Inputs("2030-W30", 30, 10, 35, 10, 10, easy_pace_s=330,
                              runs_per_week=2, days_open=6)
    trame = generator.candidates(TEMPLATES.preparation_for(21.1, RaceTerrain.ROAD),
                                 generator.Goal(dt.date(2031, 1, 5), 21.1), inputs,
                                 CATALOGUE)[0]
    assert TrameRisk.FEW_RUNS in {risk.kind for risk in trame.risks}
    assert "2 sorties par semaine" in cycle_report._risks(trame)
