"""The plan engine's generation is declared: a change to what a trame contains bumps it.

`PLAN_GENERATION` is never inferred from the code. The fingerprint below is a reminder,
not a detector: it hashes trames of every kind generated from fixed inputs with the
engine's default templates and catalogue, so a change to what they contain fails here
until its author decides whether it is a new generation.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import itertools
import json

from conftest import CATALOGUE

from redline.coach.fr import cycle as text
from redline.model import cycle_templates, cycles
from redline.model import plan_generator as generator
from redline.model.vocabulary import GeneralLevel, RaceTerrain

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
RACE = dt.date(2031, 4, 6)
GOALS = ((10, RaceTerrain.ROAD), (21.1, RaceTerrain.ROAD), (42.2, RaceTerrain.ROAD),
         (30, RaceTerrain.TRAIL), (80, RaceTerrain.TRAIL))
INPUTS = generator.Inputs("2030-W50", start_km=40, start_long_km=15, held_km=50,
                          ramp_max_pct=10, long_step_max_pct=10, minutes_per_week=420,
                          easy_pace_s=345, calibrated=True,
                          lineages=(("threshold", 2), ("vo2max", 1)),
                          types_run=("threshold-3min",), transitions_max=1)
RUNS = (None, 3, 5)
#: The generation the fingerprint was taken at, and the fingerprint.
FINGERPRINT = (10, "0c09c621ca54eb98")


def _trames() -> list[generator.Trame]:
    trames = []
    for (distance, terrain), runs in itertools.product(GOALS, RUNS):
        template = TEMPLATES.preparation_for(distance, terrain)
        assert template is not None
        inputs = dataclasses.replace(INPUTS, runs_per_week=runs)
        trames += generator.candidates(template, generator.Goal(RACE, distance, terrain,
                                                                firsts=("night",)),
                                       inputs, CATALOGUE)
    for level, runs in itertools.product(GeneralLevel, RUNS):
        general = TEMPLATES.general_at(level)
        assert general is not None
        trames.append(generator.general(general, dataclasses.replace(INPUTS, runs_per_week=runs),
                                        CATALOGUE))
    recovery = TEMPLATES.recovery_after(42.2)
    assert recovery is not None
    trames.append(generator.recovery(recovery, INPUTS))
    trames.append(generator.rebuild(TEMPLATES.rebuild, dataclasses.replace(INPUTS, start_km=8)))
    return trames


def _fingerprint() -> str:
    payloads = [cycles.payload_of(trame) for trame in _trames()]
    return hashlib.sha256(json.dumps(payloads, sort_keys=True).encode()).hexdigest()[:16]


def test_what_a_trame_contains_changes_only_with_a_new_generation():
    assert (generator.PLAN_GENERATION, _fingerprint()) == FINGERPRINT, (
        "the generated trames changed: if the same inputs now give another trame, bump "
        "PLAN_GENERATION and write its line in redline.coach.fr.cycle.GENERATIONS; either "
        "way, update FINGERPRINT")


def test_every_generation_says_what_it_changes():
    assert set(text.GENERATIONS) == set(range(1, generator.PLAN_GENERATION + 1))
    assert all(line.strip() for line in text.GENERATIONS.values())


def test_every_trame_is_written_by_the_running_generation():
    assert {trame.generation for trame in _trames()} == {generator.PLAN_GENERATION}


def test_the_changes_since_a_generation_are_each_newer_generation_in_order():
    assert text.generation_changes(0, 1) == text.GENERATIONS[1]
    assert text.generation_changes(1, 1) == ""
