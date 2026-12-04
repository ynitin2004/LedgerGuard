"""Which database errors mean "unavailable, retry later" (503 / consumer pause, ADR-039)."""

from __future__ import annotations

import asyncpg
from sqlalchemy import exc as sa_exc

from ledgerguard.infrastructure.db.errors import is_database_unavailable


def wrapped(driver_error: Exception) -> sa_exc.DBAPIError:
    """As SQLAlchemy's asyncpg dialect raises it: DBAPIError -> adapter error -> asyncpg."""
    adapter = Exception(str(driver_error))
    adapter.__cause__ = driver_error
    return sa_exc.DBAPIError("SELECT 1", {}, adapter)


def test_connection_limit_and_startup_errors_are_unavailability() -> None:
    # The M6 scale test dead-lettered 280 healthy events with exactly these errors.
    assert is_database_unavailable(
        wrapped(asyncpg.exceptions.TooManyConnectionsError("sorry, too many clients already"))
    )
    assert is_database_unavailable(
        wrapped(asyncpg.exceptions.CannotConnectNowError("the database system is starting up"))
    )
    assert is_database_unavailable(wrapped(asyncpg.exceptions.ConnectionDoesNotExistError("x")))
    assert is_database_unavailable(TimeoutError())


def test_real_bugs_are_not_unavailability() -> None:
    assert not is_database_unavailable(wrapped(asyncpg.exceptions.UndefinedColumnError("x")))
    assert not is_database_unavailable(wrapped(asyncpg.exceptions.UniqueViolationError("x")))
    assert not is_database_unavailable(ValueError("bad payload"))
