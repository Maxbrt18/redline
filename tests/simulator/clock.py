"""The database's clock, moved with the simulated day.

Columns stamped by the default `timezone('utc', now())` would carry the wall clock while
the simulation lives in 2031, and the engine reads one of them back:
`CycleVersion.created_on` comes from `cycle_versions.created_at`. For the length of a
simulation those defaults call `simclock.now()`, which reads the simulated instant; they
are put back afterwards, and a run interrupted midway is repaired by the next install.
"""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa

SCHEMA = "simclock"
REAL = "now()"
SIMULATED = f"{SCHEMA}.now()"


def _stamped(connection: sa.Connection, call: str) -> list[tuple[str, str, str]]:
    """The columns of the store whose default calls `call`, with that default."""
    rows = connection.execute(sa.text(
        "SELECT table_name, column_name, column_default FROM information_schema.columns "
        "WHERE table_schema = 'redline' AND column_default LIKE :pattern"),
        {"pattern": f"%{call}%"}).all()
    if call == REAL:
        rows = [row for row in rows if SIMULATED not in row.column_default]
    return [(row.table_name, row.column_name, row.column_default) for row in rows]


def _set_defaults(connection: sa.Connection, columns: list[tuple[str, str, str]],
                  old: str, new: str) -> None:
    for table, column, default in columns:
        connection.execute(sa.text(
            f'ALTER TABLE redline."{table}" ALTER COLUMN "{column}" '
            f"SET DEFAULT {default.replace(old, new)}"))


def uninstall(engine: sa.Engine) -> None:
    """The real clock back: the defaults first, since dropping the function would drop
    them with it."""
    with engine.begin() as connection:
        _set_defaults(connection, _stamped(connection, SIMULATED), SIMULATED, REAL)
        connection.execute(sa.text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))


def install(engine: sa.Engine) -> None:
    """The simulated clock in place of `now()` in every default of the store. Readable by
    any role: the service role inserts the rows whose defaults call it."""
    uninstall(engine)
    with engine.begin() as connection:
        connection.execute(sa.text(f"CREATE SCHEMA {SCHEMA}"))
        connection.execute(sa.text(f"CREATE TABLE {SCHEMA}.clock (at timestamptz)"))
        connection.execute(sa.text(f"INSERT INTO {SCHEMA}.clock VALUES (NULL)"))
        connection.execute(sa.text(
            f"CREATE FUNCTION {SCHEMA}.now() RETURNS timestamptz LANGUAGE sql STABLE AS "
            f"$$ SELECT coalesce((SELECT at FROM {SCHEMA}.clock), pg_catalog.now()) $$"))
        connection.execute(sa.text(f"GRANT USAGE ON SCHEMA {SCHEMA} TO PUBLIC"))
        connection.execute(sa.text(f"GRANT SELECT ON {SCHEMA}.clock TO PUBLIC"))
        connection.execute(sa.text(f"GRANT EXECUTE ON FUNCTION {SCHEMA}.now() TO PUBLIC"))
        _set_defaults(connection, _stamped(connection, REAL), REAL, SIMULATED)


def move(engine: sa.Engine, at: dt.datetime) -> None:
    with engine.begin() as connection:
        connection.execute(sa.text(f"UPDATE {SCHEMA}.clock SET at = :at"), {"at": at})
