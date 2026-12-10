"""A trame written to its three tables and read back is the same trame."""

from __future__ import annotations

import datetime as dt
import json
import uuid

import pytest
from conftest import CATALOGUE

from redline.model import cycle_templates, cycles, iso_week
from redline.model import plan_generator as generator
from redline.model.vocabulary import (
    CycleCause,
    CycleVersionState,
    GeneralLevel,
    KeyRole,
    RaceTerrain,
)

TEMPLATES = cycle_templates.parse(cycle_templates.DEFAULT.read_text(encoding="utf-8"),
                                  cycle_templates.DEFAULT)
INPUTS = generator.Inputs("2030-W49", 42.3, 15.2, 55.0, 10, 10, minutes_per_week=300,
                          easy_pace_s=331.5, calibrated=False,
                          calibration_on=dt.date(2030, 9, 1),
                          lineages=(("threshold", 4),), types_run=("threshold-5min",))


def _trames():
    template = TEMPLATES.preparation_for(42.2, RaceTerrain.ROAD)
    goal = generator.Goal(dt.date(2031, 4, 13), 42.2, RaceTerrain.ROAD, 12600,
                          ("night",))
    return {
        "preparation": generator.candidates(template, goal, INPUTS, CATALOGUE)[1],
        "general": generator.general(TEMPLATES.general_at(GeneralLevel.PROGRESS), INPUTS,
                                     CATALOGUE),
        "recovery": generator.recovery(TEMPLATES.recovery_after(42.2), INPUTS),
        "rebuild": generator.rebuild(TEMPLATES.rebuild, INPUTS),
    }


def _stored(rows):
    """What JSONB and NUMERIC give back: JSON values, numbers as they were sent."""
    return json.loads(json.dumps(rows, default=str))


@pytest.mark.parametrize("kind", ["preparation", "general", "recovery", "rebuild"])
def test_a_trame_read_back_from_its_rows_is_the_same_trame(kind):
    trame = _trames()[kind]
    values = cycles.version_values(trame)
    row = {**{key: _stored(value) if key in ("levers", "goal", "hypotheses", "risks") else value
              for key, value in values.items()},
           "id": uuid.uuid4(), "cycle_key": uuid.uuid4(), "version": 1, "state": "active",
           "cause": {"kind": "transition"}, "race_key": None, "level": None,
           "created_at": dt.datetime(2030, 11, 27, 20, tzinfo=dt.UTC)}
    found = cycles.from_rows(row, _stored(cycles.week_values(trame)),
                             _stored(cycles.key_values(trame)))
    assert found.trame == trame
    assert (found.state, found.cause, found.created_on) == (
        CycleVersionState.ACTIVE, CycleCause.TRANSITION, dt.date(2030, 11, 27))
    assert found.last_week == trame.weeks[-1].label


def test_a_week_written_before_its_strength_reads_back_without_it():
    trame = _trames()["general"]
    rows = [{**row, "strength_sessions": None, "strength_dose": None,
             "strength_drop_traits": None, "strength_last_days": None}
            for row in _stored(cycles.week_values(trame))]
    values = cycles.version_values(trame)
    row = {**{key: _stored(value) if key in ("levers", "goal", "hypotheses", "risks") else value
              for key, value in values.items()},
           "id": uuid.uuid4(), "cycle_key": uuid.uuid4(), "version": 1, "state": "active",
           "cause": {"kind": "transition"}, "race_key": None, "level": None}
    found = cycles.from_rows(row, rows, _stored(cycles.key_values(trame))).trame
    assert all(week.strength is None for week in found.weeks)


def test_a_version_written_before_the_session_types_reads_back_as_history():
    trame = _trames()["preparation"]
    values = cycles.version_values(trame)
    values["hypotheses"] = {**values["hypotheses"], "types_run": None,
                            "lineages": [["threshold", [["reps", 4], ["rep_seconds", 540]]]]}
    values["risks"] = [{"kind": "arrival_unreached", "value": 1.0, "reference": 0.0,
                        "workout": "threshold", "phase": "specific"}]
    keys = [{**row, "intent": None, "session_type": None, "level": None, "size": None}
            for row in cycles.key_values(trame)]
    row = {**_stored(values), "starts_on": values["starts_on"], "ends_on": values["ends_on"],
           "id": uuid.uuid4(), "cycle_key": uuid.uuid4(), "version": 1, "state": "active",
           "cause": {"kind": "transition"}, "race_key": None, "level": None}
    found = cycles.from_rows(row, _stored(cycles.week_values(trame)), _stored(keys)).trame
    assert found.hypotheses.lineages == () and found.hypotheses.types_run == ()
    assert found.risks == (), "a risk the engine no longer writes is not read"
    key = next(key for key in found.keys if key.dose is not None)
    assert (key.session_type, key.level) == (None, None) and key.dose.get("reps")


def test_a_version_spans_whole_weeks():
    trame = _trames()["general"]
    values = cycles.version_values(trame)
    assert values["starts_on"] == iso_week.monday("2030-W49")
    assert values["ends_on"].isoweekday() == 7
    assert values["hypotheses"]["calibration_on"] == "2030-09-01"
    assert values["hypotheses"]["lineages"] == [["threshold", 4]]
    assert values["hypotheses"]["types_run"] == ["threshold-5min"]


def test_a_week_carries_its_own_first_times_then_the_ones_missed_while_it_has_room():
    trame = _trames()["preparation"]
    firsts = [key for key in trame.keys if key.role == KeyRole.FIRST]
    assert firsts, "the preparation places its race's first time"
    first = firsts[0]
    assert cycles.firsts_due(trame, first.week, frozenset()) == ("night",)
    assert cycles.firsts_due(trame, first.week, frozenset({"night"})) == ()
    later = [week for week in trame.weeks if week.label > first.week]
    build = next(week for week in later if week.phase in generator.BUILD_PHASES
                 and not week.deload)
    assert cycles.firsts_due(trame, build.label, frozenset()) == ("night",), \
        "missed, it slides to the next build week"
    deload = next((week for week in later if week.deload), None)
    if deload is not None:
        assert cycles.firsts_due(trame, deload.label, frozenset()) == ()
    assert cycles.firsts_due(trame, trame.weeks[-1].label, frozenset()) == (), "never in taper"


def test_a_trame_carries_the_engine_s_generation_and_a_payload_without_one_reads_zero():
    trame = _trames()["preparation"]
    payload = _stored(cycles.payload_of(trame))
    assert cycles.from_payload(payload).generation == generator.PLAN_GENERATION
    del payload["version"]["generation"]
    assert cycles.from_payload(payload).generation == 0


def test_a_proposal_expires_on_the_eve_of_its_first_week_at_the_latest():
    today = dt.date(2030, 12, 21)
    assert cycles.proposal_expires_on(today, dt.date(2031, 1, 13), 7) == dt.date(2030, 12, 28)
    assert cycles.proposal_expires_on(today, dt.date(2030, 12, 28), 7) == dt.date(2030, 12, 27)
    assert cycles.proposal_expires_on(today, dt.date(2030, 12, 21), 7) == today


def test_a_general_block_a_preparation_may_cut_is_announced_up_to_its_earliest_start():
    trame = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN),
                              generator.Inputs("2030-W49", 30, 12, 40, 10, 10), CATALOGUE)
    version = cycles.CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE,
                                  trame, CycleCause.TRANSITION, None, None, None)
    whole = cycles.announcement(version)
    assert (whole["weeks"], whole["preparation_from"]) == (len(trame.weeks), None)
    cut = cycles.announcement(version, "2030-W51")
    assert (cut["weeks"], cut["preparation_from"]) == (2, "2030-W51")
    assert cut["volume_km"] == max(week.volume_km for week in trame.weeks[:2])
    assert cycles.announcement(version, "2031-W10")["preparation_from"] is None, "past its end"
    first = cycles.announcement(version, "2030-W49")
    assert (first["weeks"], first["preparation_from"]) == (len(trame.weeks), "2030-W49"), \
        "a preparation that may start in the block's first week leaves its length a ceiling"
    assert first["volume_km"] == max(week.volume_km for week in trame.weeks)
