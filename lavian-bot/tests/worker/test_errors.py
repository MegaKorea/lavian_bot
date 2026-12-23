"""Which errors mean that PostgreSQL or Redis was lost for a moment (AC-10)."""

import asyncio
import socket
import struct
from contextlib import closing

import asyncpg
import pytest
from pydantic import SecretStr
from redis import exceptions as redis_errors
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, PendingRollbackError

from lavian.db.engine import DatabaseSettings, create_engine
from lavian.worker.errors import is_connection_error
from tests.worker.conftest import database_error

SSL_REQUEST = 80877103


@pytest.mark.parametrize(
    "error",
    [
        redis_errors.ConnectionError(),
        redis_errors.TimeoutError(),
        redis_errors.BusyLoadingError(),
        ConnectionRefusedError(),
        ConnectionResetError(),
        socket.gaierror(),
        OSError("Multiple exceptions"),
        database_error(invalidated=True),
        *[database_error(state) for state in ("08000", "08003", "08006")],
        *[database_error(state) for state in ("57P01", "57P02", "57P03", "53300")],
        # Not wrapped by SQLAlchemy if raised while a new connection is being set up.
        asyncpg.ConnectionDoesNotExistError(),
    ],
    ids=repr,
)
def test_ac10_lost_connection_is_recognized(error):
    assert is_connection_error(error)


@pytest.mark.parametrize(
    "error",
    [
        *[database_error(state) for state in ("23505", "22001", "42601", "42P01", "28P01")],
        *[database_error(state) for state in ("40001", "53200", "57014", None)],
        asyncpg.UniqueViolationError(),
        PendingRollbackError(),
        redis_errors.WatchError(),
        redis_errors.LockError(),
        redis_errors.LockNotOwnedError(),
        redis_errors.ResponseError(),
        redis_errors.DataError(),
        RuntimeError("connection is closed"),
        ValueError(),
        KeyError(),
    ],
    ids=repr,
)
def test_any_other_error_is_not_a_lost_connection(error):
    assert not is_connection_error(error)


# --- Errors of the installed drivers ----------------------------------------------------


async def database_failure(port: int, host: str = "127.0.0.1") -> Exception:
    url = SecretStr(f"postgresql+asyncpg://user:brSECRET@{host}:{port}/db")
    engine = create_engine(DatabaseSettings(_env_file=None, database_url=url))
    try:
        with pytest.raises(Exception) as error:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    finally:
        await engine.dispose()
    return error.value


async def test_ac10_closed_ports_are_recognized():
    with closing(socket.socket()) as unused:
        unused.bind(("127.0.0.1", 0))  # without listening
        port = unused.getsockname()[1]
        refused = await database_failure(port)
        redis = Redis.from_url(f"redis://127.0.0.1:{port}")
        with pytest.raises(redis_errors.ConnectionError) as error:
            await redis.get("key")
        await redis.aclose()
    # The driver's error reaches the caller as it is, neither translated nor wrapped.
    assert isinstance(refused, OSError)
    assert not isinstance(error.value, OSError)
    assert is_connection_error(refused)
    assert is_connection_error(error.value)


async def test_ac10_silent_redis_is_recognized():
    async def ignore(reader, writer):
        await reader.read()
        writer.close()

    async with await asyncio.start_server(ignore, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        redis = Redis.from_url(f"redis://127.0.0.1:{port}", socket_timeout=0.1)
        with pytest.raises(redis_errors.TimeoutError) as error:
            await redis.get("key")
        await redis.aclose()
    assert not isinstance(error.value, TimeoutError)
    assert is_connection_error(error.value)


@pytest.mark.parametrize(
    ("answer", "lost"),
    [("57P03", True), ("53300", True), ("28P01", False), ("3D000", False), (None, True)],
)
async def test_server_that_refuses_the_session(answer, lost):
    """`answer` is the SQLSTATE sent instead of a greeting; None closes the connection."""

    async def refuse(reader, writer):
        while True:
            size, code = struct.unpack("!II", await reader.readexactly(8))
            await reader.readexactly(size - 8)
            if code != SSL_REQUEST:
                break
            writer.write(b"N")
        if answer is not None:
            fields = b"SFATAL\0VFATAL\0C" + answer.encode() + b"\0Mrefused\0\0"
            writer.write(b"E" + struct.pack("!I", len(fields) + 4) + fields)
        writer.close()

    async with await asyncio.start_server(refuse, "127.0.0.1", 0) as server:
        error = await database_failure(server.sockets[0].getsockname()[1])
    assert isinstance(error, DBAPIError)
    # SQLAlchemy does not count it as a disconnection, so only the SQLSTATE tells.
    assert not error.connection_invalidated
    assert is_connection_error(error) is lost
