"""What the evals need from the outside, and the checks that keep them away from real data."""

import asyncio
from collections.abc import Mapping
from typing import Final

import pytest
from pydantic import PositiveInt, SecretStr
from redis.asyncio import Redis
from redis.asyncio.connection import parse_url
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy.ext.asyncio import create_async_engine

from lavian.core.config import LogSettings, Temperature
from lavian.db.engine import parse_database_url

# The same variable as the `db` tests: it names a server, on which a new database is created.
DATABASE_VARIABLE: Final = "TEST_DATABASE_URL"
REDIS_VARIABLE: Final = "TEST_REDIS_URL"
# The databases of the bot and of Celery in `.env.example`.
APPLICATION_REDIS_DATABASES: Final = frozenset({0, 1})
PROBE_TIMEOUT_SECONDS: Final = 5

_PLACEHOLDER: Final = "changeme"


class EvalConfig(LogSettings):
    """The model settings, from the environment or `.env`.

    Not `Settings`: the bot's own database, Redis and token must not even be loaded.
    """

    embedding_model: str | None = None
    embedding_api_key: SecretStr | None = None
    embedding_api_base: str | None = None
    embedding_timeout_seconds: PositiveInt = 10
    llm_model: str = ""
    llm_memory_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_api_base: str | None = None
    llm_timeout_seconds: PositiveInt = 30
    llm_max_output_tokens: PositiveInt = 1024
    llm_disable_thinking: bool = False
    llm_temperature: Temperature | None = None
    llm_memory_temperature: Temperature | None = None

    @property
    def model_label(self) -> str:
        return " + ".join(dict.fromkeys((self.llm_model, self.llm_memory_model)))


def missing_variables(config: EvalConfig, environ: Mapping[str, str]) -> list[str]:
    """Return the names of the variables that are unset or still have the example value."""
    values = {
        "LLM_API_KEY": config.llm_api_key.get_secret_value(),
        "LLM_MODEL": config.llm_model,
        "LLM_MEMORY_MODEL": config.llm_memory_model,
        DATABASE_VARIABLE: environ.get(DATABASE_VARIABLE, ""),
        REDIS_VARIABLE: environ.get(REDIS_VARIABLE, ""),
    }
    return [name for name, value in values.items() if not value.strip() or _PLACEHOLDER in value]


def require_test_redis(url: str) -> None:
    """Fail for the Redis databases that a bot or a worker may be using."""
    if parse_url(url).get("db", 0) in APPLICATION_REDIS_DATABASES:
        pytest.fail(
            f"{REDIS_VARIABLE} must name a Redis database of its own, for example number 15; "
            "0 and 1 belong to the bot and to Celery",
            pytrace=False,
        )


def unreachable_service(database_url: str, redis_url: str) -> str | None:
    """Return which service does not answer, without its URL, which may hold a password."""
    return asyncio.run(_unreachable_service(database_url, redis_url))


async def _unreachable_service(database_url: str, redis_url: str) -> str | None:
    engine = create_async_engine(
        parse_database_url(SecretStr(database_url)),
        connect_args={"timeout": PROBE_TIMEOUT_SECONDS},
    )
    try:
        async with engine.connect():
            pass
    except OSError as exc:  # also TimeoutError
        return f"PostgreSQL of {DATABASE_VARIABLE} ({type(exc).__name__})"
    finally:
        await engine.dispose()

    redis = Redis.from_url(redis_url, socket_connect_timeout=PROBE_TIMEOUT_SECONDS)
    try:
        await redis.ping()
    except (RedisConnectionError, RedisTimeoutError) as exc:
        return f"Redis of {REDIS_VARIABLE} ({type(exc).__name__})"
    finally:
        await redis.aclose()
    return None
