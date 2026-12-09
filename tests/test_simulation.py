"""Fictional athletes lived week after week against the real planner (`simulator`).

The short scenarios run with the suite. Each known defect has its own scenario, marked
`xfail(strict=True)` until its fix lands: the fix makes it pass, and the strict marker
then asks for the mark to go. The campaign lives every profile a year: `pytest -m
campaign`, with `SIMULATION_OUT` naming a folder to keep each profile's log and findings.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
import sqlalchemy as sa
from conftest import ADMIN_URL, TEST_VAULT, reset_database
from simulator import clock
from simulator.driver import Simulation
from simulator.profiles import PROFILES, YEAR_WEEKS, by_slug

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")

#: The invariants every life holds, short or long: a violation is a regression.
HELD = frozenset({"I1", "I3", "I4", "I6", "I7", "I10", "I18", "I20"})
#: Weeks lived by the short scenarios: up to the defect each one shows.
PAIN_WEEKS = 12
ILLNESS_WEEKS = 17
RACE_WEEKS = 23


@pytest.fixture(scope="module")
def simulated(tmp_path_factory):
    """Lives a profile, once per module for each (slug, weeks): with the engine's own
    rulebook and cycle templates, the simulated clock in the database's defaults, and an
    empty store."""
    vault = tmp_path_factory.mktemp("simulation") / "vault"
    shutil.copytree(TEST_VAULT, vault)
    for name in ("rulebook.toml", "cycle_templates.toml"):
        (vault / name).unlink(missing_ok=True)
    admin = sa.create_engine(ADMIN_URL, poolclass=sa.pool.NullPool)
    lived: dict[tuple[str, int], Simulation] = {}

    def live(slug: str, weeks: int, again: bool = False) -> Simulation:
        if again or (slug, weeks) not in lived:
            reset_database()
            with pytest.MonkeyPatch.context() as patch:
                patch.setenv("VAULT_PATH", str(vault))
                lived[slug, weeks] = Simulation(by_slug(slug), URL, admin, weeks).run()
        return lived[slug, weeks]

    clock.install(admin)
    try:
        yield live
    finally:
        clock.uninstall(admin)
        admin.dispose()
        reset_database()


def _report(sim: Simulation, codes) -> str:
    return "\n".join(f"{found.day} [{found.invariant}] {found.detail}"
                     for found in sim.findings if found.invariant in codes)


@pytest.mark.parametrize(("slug", "weeks"), [("half-4", PAIN_WEEKS),
                                             ("marathon-6", ILLNESS_WEEKS),
                                             ("beginner-3", RACE_WEEKS)])
def test_a_short_life_holds_the_invariants_every_life_holds(simulated, slug, weeks):
    sim = simulated(slug, weeks)
    assert not sim.violated() & HELD, _report(sim, HELD)


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="the engine's draft ignores the n3 hold its own gate applies: no "
                          "plan on Monday, then a quality written in the past")
def test_a_persistent_pain_leaves_no_week_without_a_plan(simulated):
    sim = simulated("half-4", PAIN_WEEKS)
    shown = {"I2", "I15", "I16"}
    assert not sim.violated() & shown, _report(sim, shown)


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="a rebuild ending the week before the race asks a forecast "
                          "preparation without a week: the cycle pass fails and rolls the "
                          "rebuild back")
def test_an_illness_in_a_preparation_leaves_the_planner_s_cycle_pass_whole(simulated):
    sim = simulated("marathon-6", ILLNESS_WEEKS)
    assert "I21" not in sim.violated(), _report(sim, {"I21"})


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="the week after a race is stored without the race, so the engine's "
                          "draft of the next week is an increase its own gate blocks: no plan "
                          "on Monday")
def test_the_week_after_a_race_has_a_plan_on_monday(simulated):
    sim = simulated("beginner-3", RACE_WEEKS)
    shown = {"I2", "I21"}
    assert not sim.violated() & shown, _report(sim, shown)


@pytest.mark.campaign
@pytest.mark.parametrize("slug", [profile.slug for profile in PROFILES])
def test_a_year_holds_the_invariants_every_life_holds(simulated, slug):
    sim = simulated(slug, YEAR_WEEKS)
    out = os.environ.get("SIMULATION_OUT")
    if out:
        sim.write(Path(out) / slug)
    assert not sim.violated() & HELD, _report(sim, HELD)


@pytest.mark.campaign
def test_the_same_year_lived_twice_writes_the_same_plans(simulated):
    first = simulated("half-4", YEAR_WEEKS).digest
    assert first == simulated("half-4", YEAR_WEEKS, again=True).digest
