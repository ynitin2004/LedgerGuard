"""Classify database errors: "the database is unavailable right now" (retry later, same
request) versus a bug or bad data. Shared by the API (503 problem) and the event
consumers (pause instead of dead-lettering), ADR-039."""

from __future__ import annotations

import asyncpg
from sqlalchemy import exc as sa_exc

# Database trouble that a retry with the same Idempotency-Key can fix (plan F4d, F12):
# a stalled query (asyncpg command_timeout raises a bare TimeoutError), an exhausted
# pool (sqlalchemy TimeoutError), or a dropped connection (failover, proxy reset).
DATABASE_UNAVAILABLE: tuple[type[Exception], ...] = (
    TimeoutError,
    sa_exc.TimeoutError,
    sa_exc.OperationalError,
    sa_exc.InterfaceError,
    asyncpg.PostgresConnectionError,
    # "too many clients" / "remaining connection slots are reserved" (M6 scale test) and
    # "the database system is starting up" (failover, restart).
    asyncpg.exceptions.TooManyConnectionsError,
    asyncpg.exceptions.CannotConnectNowError,
    asyncpg.InterfaceError,
    ConnectionError,
)


def is_database_unavailable(exc: BaseException) -> bool:
    if isinstance(exc, DATABASE_UNAVAILABLE):
        return True
    if not isinstance(exc, sa_exc.DBAPIError):
        return False
    # The driver error is wrapped twice: DBAPIError.orig -> adapter error -> asyncpg error.
    cause = exc.orig.__cause__ if exc.orig is not None else None
    return (
        exc.connection_invalidated
        or isinstance(exc.orig, DATABASE_UNAVAILABLE)
        or isinstance(cause, DATABASE_UNAVAILABLE)
    )
