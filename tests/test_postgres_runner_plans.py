"""The invitations of runners the instance does not follow, in PostgreSQL: a link reaches
one plan, only its hash is kept, a renewed or revoked link reaches nothing."""

from __future__ import annotations

import datetime as dt
import os

import pytest
import sqlalchemy as sa
from conftest import reset_database

from redline.model.errors import InputError
from redline.storage import Database, OperationalStore
from redline.storage.schema import runner_plans

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")

LINK = "0123456789abcdef01234567"
OTHER = "76543210fedcba9876543210"
ANSWERS = {"race": {"date": "2031-04-13"}}
PAGE = {"weeks": []}


@pytest.fixture
def store():
    reset_database()
    return OperationalStore(Database(URL, application_name="pytest"))


def test_an_invitation_keeps_its_link_s_hash_and_one_plan_rewritten(store):
    store.invite_runner("alex", LINK)
    with pytest.raises(InputError, match="already holds"):
        store.invite_runner("alex", OTHER)
    assert store.runner_plan(LINK) == {**store.runner_plan(LINK), "answers": None, "page": None}
    with store.database.engine.connect() as connection:
        kept = connection.execute(sa.select(runner_plans.c.link_hash)).scalar_one()
    assert LINK not in kept and len(kept) == 64
    store.write_runner_plan(LINK, ANSWERS, PAGE, dt.date(2030, 12, 18))
    store.write_runner_plan(LINK, {**ANSWERS, "name": "Alex"}, PAGE, dt.date(2031, 1, 8))
    found = store.runner_plan(LINK)
    assert found["answers"]["name"] == "Alex" and found["written_on"] == dt.date(2031, 1, 8)
    [listed] = store.runner_plans()
    assert (listed["label"], listed["race_on"], listed["revoked_at"]) == (
        "alex", "2031-04-13", None)


def test_a_renewed_link_replaces_the_old_and_a_revoked_one_reaches_nothing(store):
    store.invite_runner("alex", LINK)
    store.renew_runner_plan("alex", OTHER)
    assert store.runner_plan(LINK) is None and store.runner_plan(OTHER) is not None
    store.revoke_runner_plan("alex")
    assert store.runner_plan(OTHER) is None
    with pytest.raises(InputError):
        store.write_runner_plan(OTHER, ANSWERS, PAGE, dt.date(2030, 12, 18))
    with pytest.raises(InputError):
        store.revoke_runner_plan("alex")
    store.renew_runner_plan("alex", LINK)
    assert store.runner_plan(LINK) is not None
