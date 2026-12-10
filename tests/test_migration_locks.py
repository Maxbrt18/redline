"""A migration that meets a lock fails within a bound instead of queueing the service."""

import os
import subprocess
import sys
import time

import pytest
import sqlalchemy as sa
from conftest import ADMIN_URL, ENGINE_ROOT

# The lock and the migration need the owner's rights, not the service role's.
URL = ADMIN_URL
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absent")


def test_a_migration_blocked_by_a_lock_gives_up_and_leaves_the_revision():
    engine = sa.create_engine(URL)
    try:
        with engine.connect() as holder:
            before = holder.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
            holder.execute(sa.text("LOCK TABLE alembic_version IN ACCESS EXCLUSIVE MODE"))
            started = time.monotonic()
            migrated = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ENGINE_ROOT,
                env={**os.environ, "DATABASE_URL": URL}, text=True, capture_output=True,
                timeout=120, check=False)
            elapsed = time.monotonic() - started
            holder.rollback()
        with engine.connect() as reader:
            after = reader.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()
    assert migrated.returncode != 0
    assert "lock timeout" in migrated.stderr
    assert elapsed < 60
    assert after == before
