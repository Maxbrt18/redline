"""The plan to the horizon: the cycles to come after the one in force, as the engine alone
writes them ahead, so that the athlete sees a whole first version of their training.

The horizon runs to the week of the active goal's race, else `HORIZON_WEEKS` after the
current week. The chain follows the transitions the planner makes on a cycle's last day,
without what no one can know ahead (a recovery ended early or lengthened, a break): a
recovery or a rebuild gives way to the general preparation at the default level, a general
block to the next block at its level. A preparation in force reaches its race: nothing is
forecast after it.

The goal's preparation is the engine's candidate `CANDIDATE`, fixed, never a choice: it
starts at its window's first week, or as soon after as the cycle in force lets it (a
general block gives way to it from the week after today, any other cycle once it ends),
and the general block before it ends the week before. A proposal still open stands for it:
nothing is forecast while one is.

Each cycle is generated from the inputs it would read when it opens
(`cycle_inputs.projected`), the weeks between today and then at their planned volume. The
forecast is deterministic: the same store on the same day writes the same chain. The
planner writes it anew when its `anchor` moves, and keeps it otherwise.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from typing import Any

from redline.model import iso_week
from redline.model import plan_generator as generator
from redline.model.cycle_templates import CycleTemplates, General
from redline.model.cycles import CycleVersion, Forecast
from redline.model.errors import ConfigError
from redline.model.plan_generator import Trame, Week
from redline.model.race import Race
from redline.model.session_types import SessionTypes
from redline.model.vocabulary import CycleCause, CycleKind, GeneralLevel

from . import cycle_inputs

#: The weeks after the current one the horizon reaches without a goal.
HORIZON_WEEKS = 8
#: The candidate of the goal's preparation the forecast holds.
CANDIDATE = "balanced"


def anchor(active: CycleVersion | None, proposal: CycleVersion | None,
           goal: Race | None) -> str:
    """What the forecast follows: the version in force, the proposal open, the goal's race
    and the engine's generation."""
    race = ("" if goal is None or goal.goal is None else
            f"{goal.key}:{goal.on.isoformat()}:{goal.goal.distance_km:g}:{goal.goal.terrain}")
    return "|".join((str(active.id) if active is not None else "",
                     str(proposal.id) if proposal is not None else "", race,
                     str(generator.PLAN_GENERATION)))


def _until(trame: Trame, last: str) -> Trame:
    """`trame`'s weeks up to `last`, and their key sessions."""
    return replace(trame, weeks=tuple(week for week in trame.weeks if week.label <= last),
                   keys=tuple(key for key in trame.keys if key.week <= last))


def _general(templates: CycleTemplates, level: GeneralLevel) -> General:
    found = templates.general_at(level)
    if found is None:
        raise ConfigError(f"no general template at the level {level}")
    return found


def chain(store: Any, templates: CycleTemplates, catalogue: SessionTypes, today: dt.date,
          active: CycleVersion | None, goal: Race | None) -> list[Forecast]:
    """The cycles to come after `active`, in their order, to the horizon."""
    if active is None or active.kind == CycleKind.PREPARATION:
        return []
    current = iso_week.of(today)
    template = (templates.preparation_for(goal.goal.distance_km, goal.goal.terrain)
                if goal is not None and goal.goal is not None and goal.on >= today else None)
    end = iso_week.shift(current, HORIZON_WEEKS)
    opens: str | None = None
    if template is not None and goal is not None:
        end = iso_week.of(goal.on)
        starts = generator.candidate_starts(template, goal.on)
        earliest = (iso_week.shift(current, 1) if active.kind == CycleKind.GENERAL
                    else iso_week.shift(active.last_week, 1))
        opens = max(starts.get(CANDIDATE, min(starts.values())), earliest)
    last = active.last_week if opens is None else min(active.last_week,
                                                      iso_week.shift(opens, -1))
    planned: list[Week] = [week for week in active.trame.weeks if current <= week.label <= last]
    level = active.level or templates.default_level
    cause = (CycleCause.BLOCK_END if active.kind == CycleKind.GENERAL
             else CycleCause.TRANSITION)
    found: list[Forecast] = []
    while True:
        origin = iso_week.shift(last, 1)
        inputs = cycle_inputs.projected(store, templates, today, planned, origin)
        if opens is not None and origin >= opens and template is not None and goal is not None:
            levers = generator.candidate_levers(template)
            slug = CANDIDATE if CANDIDATE in levers else next(iter(levers))
            trame = generator.preparation(template, cycle_inputs.goal(goal), levers[slug],
                                          inputs, catalogue, candidate=slug)
            # A preparation with no week left before its race is not forecast.
            if trame.weeks:
                found.append(Forecast(trame, CycleCause.CREATE, race_key=goal.key))
            return found
        if origin > end:
            return found
        trame = generator.general(_general(templates, level), inputs, catalogue,
                                  resumes=not found and active.kind == CycleKind.RECOVERY)
        if opens is not None:
            trame = _until(trame, iso_week.shift(opens, -1))
        found.append(Forecast(trame, cause, level))
        planned += trame.weeks
        last, cause = trame.weeks[-1].label, CycleCause.BLOCK_END
