"""The versions the planner writes anew: a recovery or a rebuild an older engine wrote keeps
its place in its cycle, from its own first week and the inputs frozen with it."""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

import pytest
from conftest import VAULT_ROOT

from redline.analysis import cycle_choice
from redline.model import cycle_templates
from redline.model import plan_generator as generator
from redline.model.cycles import CycleVersion
from redline.model.vocabulary import CycleCause, CycleVersionState, GeneralLevel

#: The templates the planner reads: the fictional vault's.
TEMPLATES = cycle_templates.load(VAULT_ROOT)
#: The race the recoveries follow: beyond the vault's last anchor, two weeks.
RACE_KEY, RACE_KM = "race-long", 150
RECOVERY = TEMPLATES.recovery_after(RACE_KM)
#: A Wednesday of 2030-W11: the week after starts in 2030-W12.
TODAY = dt.date(2030, 3, 13)


def _inputs(origin: str) -> generator.Inputs:
    return generator.Inputs(origin, 40, 14, 50, 10, 10)


def _older(trame: generator.Trame) -> generator.Trame:
    """The trame as generation 6 wrote it: no strength on its weeks."""
    return dataclasses.replace(trame, generation=6, weeks=tuple(
        dataclasses.replace(week, strength=None) for week in trame.weeks))


def _version(trame: generator.Trame, cause: CycleCause = CycleCause.TRANSITION,
             level: GeneralLevel | None = None) -> CycleVersion:
    return CycleVersion(uuid.uuid4(), uuid.uuid4(), 1, CycleVersionState.ACTIVE, trame, cause,
                        race_key=RACE_KEY, level=level)


class _Races:
    """The deadlines the planner reads: the race the recoveries follow."""

    def __init__(self, distance_km: float = RACE_KM) -> None:
        self.distance_km = distance_km

    def deadline_rows(self) -> list[dict]:
        return [{"deadline_key": RACE_KEY, "kind": "race", "priority": "a",
                 "race_state": "run", "status": "done", "due_on": dt.date(2030, 3, 9),
                 "context": {"distance_km": self.distance_km}}]


STORE = _Races()


@pytest.fixture(autouse=True)
def next_week(monkeypatch):
    monkeypatch.setattr(cycle_choice.cycle_inputs, "inputs",
                        lambda _store, _templates, _today: _inputs("2030-W12"))


def test_a_recovery_or_a_rebuild_an_older_engine_wrote_is_stale_a_preparation_is_not():
    recovery = generator.recovery(RECOVERY, _inputs("2030-W10"))
    rebuild = generator.rebuild(TEMPLATES.rebuild, _inputs("2030-W10"))
    general = generator.general(TEMPLATES.general_at(GeneralLevel.MAINTAIN),
                                _inputs("2030-W10"), cycle_choice.session_types.load(
                                    cycle_choice.paths.vault_root()))
    assert cycle_choice.stale(_version(_older(recovery)))
    assert cycle_choice.stale(_version(_older(rebuild)))
    assert not cycle_choice.stale(_version(recovery)), "written by the running engine"
    assert not cycle_choice.stale(_version(_older(general))), "the athlete decides a replan"
    assert cycle_choice.stale(_version(dataclasses.replace(general, generation=0)))


def test_a_recovery_written_anew_keeps_each_week_s_place_and_gains_its_strength():
    old = _version(_older(generator.recovery(RECOVERY, _inputs("2030-W11"))))
    assert [week.label for week in old.trame.weeks] == ["2030-W11", "2030-W12"]
    found = cycle_choice.regenerated(STORE, old, TODAY)
    assert found is not None and found.generation == generator.PLAN_GENERATION
    [week] = found.weeks
    before = old.trame.weeks[-1]
    assert (week.label, week.volume_km, week.long_run_km) == (
        before.label, before.volume_km, before.long_run_km), "the second week, not a first"
    assert week.strength == generator.strength_week(RECOVERY.strength_of(1))
    assert found.hypotheses.origin == "2030-W11", "the cycle still starts where it did"


def test_a_recovery_lengthened_by_a_week_stays_one_week_at_the_top_of_its_band():
    lengthened = _older(generator.recovery_extension(RECOVERY, _inputs("2030-W12")))
    for cause in (CycleCause.EXTENSION, CycleCause.REPLAN):
        found = cycle_choice.regenerated(STORE, _version(lengthened, cause), TODAY)
        assert found is not None
        assert [(week.label, week.volume_km) for week in found.weeks] == [
            (week.label, week.volume_km) for week in lengthened.weeks]


def test_a_rebuild_written_anew_keeps_its_weeks_from_the_week_after_today():
    old = _version(_older(generator.rebuild(TEMPLATES.rebuild, _inputs("2030-W10"))))
    found = cycle_choice.regenerated(STORE, old, TODAY)
    assert found is not None
    assert [(week.label, week.volume_km) for week in found.weeks] == [
        (week.label, week.volume_km) for week in old.trame.weeks if week.label >= "2030-W12"]
    assert all(week.strength is not None for week in found.weeks)


def test_a_recovery_without_its_race_is_left_as_it_is():
    old = _older(generator.recovery(RECOVERY, _inputs("2030-W11")))
    unknown = dataclasses.replace(_version(old), race_key="race-gone")
    assert cycle_choice.regenerated(STORE, unknown, TODAY) is None, "no race to follow"
    assert not cycle_choice.ended(STORE, unknown, TODAY)


def test_a_recovery_of_another_length_takes_the_weeks_the_running_engine_writes():
    longer = dataclasses.replace(RECOVERY, weeks=cycle_templates.Range(4, 4))
    old = _version(_older(generator.recovery(longer, _inputs("2030-W11"))))
    assert old.last_week == "2030-W14"
    found = cycle_choice.regenerated(STORE, old, TODAY)
    assert found is not None
    assert [week.label for week in found.weeks] == ["2030-W12"], "two weeks now, from W11"
    assert not cycle_choice.ended(STORE, old, TODAY)


def test_a_recovery_the_running_engine_has_already_closed_gives_way_to_the_general():
    old = _version(_older(generator.recovery(RECOVERY, _inputs("2030-W10"))))
    assert [week.label for week in old.trame.weeks] == ["2030-W10", "2030-W11"]
    longer = dataclasses.replace(old, trame=dataclasses.replace(
        old.trame, weeks=(*old.trame.weeks, dataclasses.replace(old.trame.weeks[-1],
                                                                label="2030-W12"))))
    assert cycle_choice.regenerated(STORE, longer, TODAY) is None, "no week after today"
    assert cycle_choice.ended(STORE, longer, TODAY)
    current = _version(generator.recovery(RECOVERY, _inputs("2030-W10")))
    assert not cycle_choice.ended(STORE, current, TODAY), "written by the running engine"
