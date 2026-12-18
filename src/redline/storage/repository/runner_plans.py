"""The plans written for runners the instance does not follow: one invitation each.

A runner reaches their plan through a link of which only the SHA-256 is kept: the link
cannot be read back from the database, only replaced (`renew_runner_plan`). Revoking an
invitation keeps its row and makes its link answer nothing.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid

import sqlalchemy as sa

from redline.model.errors import InputError

from ..schema import runner_plans
from ._common import StoreBase, _audit

ACTOR = "operator"


def link_hash(link: str) -> str:
    return hashlib.sha256(link.encode()).hexdigest()


class RunnerPlans(StoreBase):
    def invite_runner(self, label: str, link: str) -> None:
        """A new invitation under `label`, reached by `link`; InputError when an
        invitation already holds the label."""
        with self.database.transaction() as connection:
            if connection.execute(sa.select(runner_plans.c.id).where(
                    runner_plans.c.athlete_id == self.athlete_id,
                    runner_plans.c.label == label)).first() is not None:
                raise InputError(f"an invitation already holds the label {label!r}")
            key = uuid.uuid4()
            connection.execute(runner_plans.insert().values(
                id=key, athlete_id=self.athlete_id, label=label, link_hash=link_hash(link)))
            _audit(connection, ACTOR, "runner_plan.invited", "runner_plan", key,
                   {"label": label})

    def renew_runner_plan(self, label: str, link: str) -> None:
        """`label`'s invitation reached by `link` from now on, revoked or not; the old
        link answers nothing."""
        with self.database.transaction() as connection:
            key = connection.execute(runner_plans.update().where(
                runner_plans.c.athlete_id == self.athlete_id, runner_plans.c.label == label,
            ).values(link_hash=link_hash(link), revoked_at=None).returning(
                runner_plans.c.id)).scalar()
            if key is None:
                raise InputError(f"no invitation holds the label {label!r}")
            _audit(connection, ACTOR, "runner_plan.renewed", "runner_plan", key,
                   {"label": label})

    def revoke_runner_plan(self, label: str) -> None:
        with self.database.transaction() as connection:
            key = connection.execute(runner_plans.update().where(
                runner_plans.c.athlete_id == self.athlete_id, runner_plans.c.label == label,
                runner_plans.c.revoked_at.is_(None),
            ).values(revoked_at=sa.func.now()).returning(runner_plans.c.id)).scalar()
            if key is None:
                raise InputError(f"no live invitation holds the label {label!r}")
            _audit(connection, ACTOR, "runner_plan.revoked", "runner_plan", key,
                   {"label": label})

    def runner_plans(self) -> list[dict]:
        """Every invitation, the oldest first, without its answers and page."""
        with self.database.engine.connect() as connection:
            return [dict(row) for row in connection.execute(sa.select(
                runner_plans.c.label, runner_plans.c.written_on, runner_plans.c.created_at,
                runner_plans.c.revoked_at,
                runner_plans.c.answers["race"]["date"].astext.label("race_on"),
            ).where(runner_plans.c.athlete_id == self.athlete_id).order_by(
                runner_plans.c.created_at)).mappings()]

    def runner_plan(self, link: str) -> dict | None:
        """The live invitation `link` reaches, its answers and page; None for any other."""
        with self.database.engine.connect() as connection:
            row = connection.execute(sa.select(
                runner_plans.c.id, runner_plans.c.answers, runner_plans.c.page,
                runner_plans.c.written_on,
            ).where(runner_plans.c.link_hash == link_hash(link),
                    runner_plans.c.revoked_at.is_(None))).mappings().first()
            return dict(row) if row is not None else None

    def write_runner_plan(self, link: str, answers: dict, page: dict,
                          written_on: dt.date) -> None:
        """The answers and the page `link`'s invitation holds from now on; InputError when
        the link reaches no live invitation."""
        with self.database.transaction() as connection:
            key = connection.execute(runner_plans.update().where(
                runner_plans.c.link_hash == link_hash(link),
                runner_plans.c.revoked_at.is_(None),
            ).values(answers=answers, page=page, written_on=written_on,
                     updated_at=sa.func.now()).returning(runner_plans.c.id)).scalar()
            if key is None:
                raise InputError("the link reaches no live invitation")
            _audit(connection, "runner", "runner_plan.written", "runner_plan", key,
                   {"written_on": written_on.isoformat()})
