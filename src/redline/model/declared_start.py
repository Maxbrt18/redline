"""The volume a cycle starts from when the athlete has run nothing to start from.

A trame grows by percentages from its start, so from nothing it stays at nothing; and only
the coach knows whether the athlete runs for the first time or arrives with a history the
ledger does not hold. The coach declares the start from a day on, with its typed decision;
the engine never invents it, and reads it only while no volume run gives a start.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class DeclaredStart:
    declared_on: dt.date
    #: The weekly volume and the longest run the cycle starts from, in km.
    km: float
    long_km: float


def in_force(rows: Sequence[dict], on: dt.date) -> DeclaredStart | None:
    """The latest start declared on or before `on`; None without one."""
    held = [row for row in rows if row["declared_on"] <= on]
    if not held:
        return None
    row = max(held, key=lambda item: item["declared_on"])
    return DeclaredStart(row["declared_on"], float(row["start_km"]),
                         float(row["start_long_km"]))
