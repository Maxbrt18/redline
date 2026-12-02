"""`week-plan revise --patch` writes only what changes onto the active revision.

Writing a revision meant reading the whole week (`show`), rewriting it in a file and
fixing it until it passed: each step a model request that rereads the whole context. A
patch names what changes; the engine rebuilds the full revision and checks it as one.
What a revision says about itself (reason, evidence, changes, decision) is never
inherited: a revision that kept the previous one's reason would explain the wrong change.
"""

from __future__ import annotations

import pytest
from test_weekly_plan import revision, session

from redline.model.schema import SchemaError
from redline.model.weekly_plan import OWN_FIELDS, patched

MONDAY = session("w32-lun-ef", date="2026-08-03")
THURSDAY = session("w32-jeu-ef", date="2026-08-06")
BASE = {**revision(number=2, sessions=[MONDAY, THURSDAY], gates=[{"id": "g"}],
                   changes=[{"session_id": "w32-lun-ef"}]),
        "decision": {"by": "judgment"}, "volume_target_km": 30.0}


def test_a_patch_merges_a_session_field_by_field_and_keeps_the_others():
    result = patched(BASE, {"sessions": [{"id": "w32-jeu-ef", "status": "cancelled"}]}, 3)

    monday, thursday = result["sessions"]
    assert monday == MONDAY
    assert thursday == {**THURSDAY, "status": "cancelled"}
    assert result["revision"] == 3


def test_a_patch_keeps_the_week_and_never_inherits_what_a_revision_says_of_itself():
    result = patched(BASE, {"reason": "réveil à 3/10", "evidence": ["observation:x"]}, 3)

    assert (result["volume_target_km"], result["gates"]) == (30.0, [{"id": "g"}])
    assert (result["reason"], result["evidence"]) == ("réveil à 3/10", ["observation:x"])
    assert not {"changes", "decision", "computed_at"} & result.keys()
    assert {"reason", "evidence", "changes", "decision"} <= OWN_FIELDS


def test_a_patch_adds_an_unknown_session_and_removes_a_named_one():
    friday = session("w32-ven-ef", date="2026-08-07")

    result = patched(BASE, {"sessions": [friday, {"id": "w32-lun-ef", "remove": True}]}, 3)

    assert [item["id"] for item in result["sessions"]] == ["w32-jeu-ef", "w32-ven-ef"]
    assert all("remove" not in item for item in result["sessions"])


def test_a_patch_refuses_a_session_without_id_or_a_missing_removal():
    with pytest.raises(SchemaError, match="names its `id`"):
        patched(BASE, {"sessions": [{"status": "cancelled"}]}, 3)
    with pytest.raises(SchemaError, match="no session w32-mar-ef"):
        patched(BASE, {"sessions": [{"id": "w32-mar-ef", "remove": True}]}, 3)
    with pytest.raises(SchemaError, match="JSON object"):
        patched(BASE, [], 3)
