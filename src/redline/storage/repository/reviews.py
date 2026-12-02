"""The weekly and monthly reviews the engine applied or refused."""

from __future__ import annotations

import datetime as dt
import uuid

import sqlalchemy as sa

from ..schema import review_records
from ._common import StoreBase


class Reviews(StoreBase):
    def record_review(self, *, turn_id: str, kind: str, period: str, dossier: str,
                      output: dict | None, refusals: list[list[str]], outcome: str) -> None:
        with self.database.engine.begin() as connection:
            connection.execute(review_records.insert().values(
                id=uuid.uuid4(), athlete_id=self.athlete_id, turn_id=uuid.UUID(turn_id),
                kind=kind, period=period, dossier=dossier, output=output,
                refusals=refusals, outcome=outcome))

    def review_rows(self, kind: str, since: dt.datetime) -> list[dict]:
        """The reviews of `kind` recorded since `since`, oldest first."""
        with self.database.engine.connect() as connection:
            return [dict(row) for row in connection.execute(sa.select(review_records).where(
                review_records.c.athlete_id == self.athlete_id,
                review_records.c.kind == kind,
                review_records.c.created_at >= since,
            ).order_by(review_records.c.created_at)).mappings()]
