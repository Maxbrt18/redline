"""The one path a trame's intensities are rendered through, at reading time.

A key session, or the part of a long run at an intensity, carries its band
(`cycle_templates.Intensity`), never a pace. Its pace is rendered from the calibration in
force (`intensity.render`), the band first moved by the templates' tables
(`cycle_templates.PaceTables`):
- a critical-speed band, the threshold domain, holds for a repetition of 4 to 5 minutes:
  a shorter one runs faster, a longer one slower;
- a goal-pace band runs at the share of the goal speed its week's distance to the race
  calls for (`Preparation.goal_pace_pct`);
- a first-threshold band, an effort and heart-rate zones are rendered as declared.

The effort a key session's type aims at is rendered next to its pace. A segment of a
session served in blocks is rendered by its domain: run by its duration
(`PaceDomain.BY_DURATION`), the band of critical speed its duration calls for; any other
but the sprint, the intensity the templates declare for it (`PaceTables.domain`), moved
like a key session's. Nothing here is stored: the same trame renders anew from the next
calibration.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import intensity, iso_week
from .cycle_templates import CycleTemplates, Intensity, Range
from .intensity import References, Rendered
from .plan_generator import Key, Trame
from .session_types import SessionTypes
from .vocabulary import CycleKind, IntensityRef, PaceDomain


def scaled(band: Range, pct: float) -> Range:
    """A speed band at `pct` % of itself."""
    return Range(band.low * pct / 100, band.high * pct / 100)


@dataclass(frozen=True)
class Pacing:
    """What a trame's intensities are rendered against: the calibration's references, the
    templates' tables and the efforts the catalogue's types aim at."""

    refs: References
    templates: CycleTemplates
    catalogue: SessionTypes

    def moved(self, found: Intensity, trame: Trame, week: str,
              seconds: float | None = None) -> Intensity:
        """An intensity of `week`, its band moved by the length of its repetitions,
        `seconds`, and by the week's distance to the race."""
        if found.ref == IntensityRef.CRITICAL_SPEED and seconds:
            return replace(found, band=scaled(found.band,
                                              self.templates.pace.threshold_pct(seconds)))
        template = self.templates.preparation_named(trame.template)
        if (found.ref == IntensityRef.GOAL_PACE and trame.kind == CycleKind.PREPARATION
                and trame.goal is not None and template is not None):
            days = (trame.goal.on - iso_week.monday(week)).days
            return replace(found, band=scaled(found.band, template.goal_pace_pct(days)))
        return found

    def render(self, found: Intensity, trame: Trame, week: str,
               seconds: float | None = None) -> Rendered:
        """An intensity of `week` rendered, its band moved."""
        moved = self.moved(found, trame, week, seconds)
        return intensity.render(moved.ref, moved.band, self.refs)

    def key(self, key: Key, trame: Trame, seconds: float | None = None) -> Rendered | None:
        """A key session's intensity rendered, at the length of its repetitions, its
        dose's unless `seconds` says the one a session runs, with the effort its type aims
        at next to its pace; None without an intensity."""
        if key.intensity is None:
            return None
        if seconds is None and key.dose is not None:
            seconds = key.dose.get("rep_seconds")
        rendered = self.render(key.intensity, trame, key.week, seconds)
        kind = self.catalogue.named(key.session_type or "")
        if rendered.pace_s is not None and kind is not None and kind.rpe is not None:
            return replace(rendered, rpe=kind.rpe)
        return rendered

    def segment(self, domain: PaceDomain, trame: Trame, week: str,
                seconds: float | None = None) -> Rendered | None:
        """A segment of a session served in blocks, or a floated recovery, rendered from its
        domain: by its duration, `seconds`, for a by_duration one, else from the intensity
        the templates declare; None for a sprint or a by_duration one given in metres."""
        if domain == PaceDomain.BY_DURATION:
            if seconds is None:
                return None
            return intensity.render(IntensityRef.CRITICAL_SPEED,
                                    self.templates.pace.by_duration(seconds), self.refs)
        found = self.templates.pace.domain(domain)
        return None if found is None else self.render(found, trame, week)
