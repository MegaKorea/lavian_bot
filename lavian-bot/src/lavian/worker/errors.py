"""Recognizes the loss of a connection, after which a task is worth another attempt (AC-10)."""

from typing import Final

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy.exc import DBAPIError

SQLSTATE_CONNECTION_CLASS: Final = "08"
# admin_shutdown, crash_shutdown, cannot_connect_now, too_many_connections.
SQLSTATES_UNAVAILABLE: Final = frozenset({"57P01", "57P02", "57P03", "53300"})


def is_connection_error(error: BaseException) -> bool:
    """Tell whether PostgreSQL or Redis was unreachable, rather than refusing what was asked.

    An `OSError` is one of asyncpg while it connects, which SQLAlchemy passes on as it is; redis-py
    has exceptions of its own, unrelated to the built-in ones of the same names.
    """
    if isinstance(error, OSError | RedisConnectionError | RedisTimeoutError):
        return True
    if isinstance(error, DBAPIError) and error.connection_invalidated:
        return True
    # A server that is shutting down, or refuses a new session, says so before it closes the
    # connection, so SQLAlchemy does not count that as a disconnection.
    driver_error = error.orig if isinstance(error, DBAPIError) else error
    sqlstate = getattr(driver_error, "sqlstate", None)
    return isinstance(sqlstate, str) and (
        sqlstate.startswith(SQLSTATE_CONNECTION_CLASS) or sqlstate in SQLSTATES_UNAVAILABLE
    )
