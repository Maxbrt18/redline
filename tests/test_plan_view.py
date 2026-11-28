"""What the Plan screen says of a week against its trame."""

from __future__ import annotations

import pytest

from redline.service import plan_view


@pytest.mark.parametrize(("planned", "done", "tolerance", "held"), [
    (30.0, 29.4, 10, True),
    (31.5, 27.6, 10, False),
    (33.0, 36.3, 10, True),
    (33.0, 36.4, 10, False),
    (31.5, 27.6, None, None),
    (0.0, 5.0, 10, None),
])
def test_a_closed_week_is_on_its_trame_within_the_tolerance_either_way(planned, done,
                                                                       tolerance, held):
    assert plan_view._on_trame(planned, done, tolerance) is held
