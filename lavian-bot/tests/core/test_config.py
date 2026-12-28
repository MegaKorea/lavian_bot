import json
from pathlib import Path

import pytest
import structlog
from pydantic import ValidationError

from lavian.core.config import Settings, get_settings
from tests.conftest import FAKE_ENV, LogCapture

MARKER = "LEAK_MARKER_7f3a"
REQUIRED = [
    "TELEGRAM_BOT_TOKEN",
    "DATABASE_URL",
    "REDIS_URL",
    "CELERY_BROKER_URL",
    "LLM_MODEL",
    "LLM_MEMORY_MODEL",
]
SECRETS = [
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "LLM_API_KEY",
    "EMBEDDING_API_KEY",
    "DATABASE_URL",
    "REDIS_URL",
    "CELERY_BROKER_URL",
]

pytestmark = pytest.mark.usefixtures("fake_env")


def test_config_loads_defaults_from_env() -> None:
    settings = get_settings()
    assert settings.telegram_bot_token.get_secret_value() == "123:TEST"
    expected = {
        "telegram_webhook_url": None,
        "admin_telegram_ids": [],
        "llm_api_base": None,
        "llm_timeout_seconds": 30,
        "llm_max_output_tokens": 1024,
        "llm_disable_thinking": False,
        "llm_temperature": None,
        "llm_memory_temperature": None,
        "embedding_model": None,
        "embedding_api_key": None,
        "embedding_api_base": None,
        "embedding_timeout_seconds": 10,
        "rate_limit_per_minute": 10,
        "rate_limit_per_day": 100,
        "start_rate_limit_per_minute": 5,
        "session_idle_timeout_minutes": 30,
        "session_max_messages": 20,
        "max_message_chars": 4000,
        "forget_confirm_timeout_seconds": 120,
        "fixed_reply_throttle_seconds": 60,
        "rate_limit_notify_once": True,
        "user_lock_wait_seconds": 35,
        "memory_max_items": 50,
        "memory_snapshot_ttl_seconds": 3600,
        "memory_lock_wait_seconds": 10,
        "memory_extract_timeout_seconds": 45,
        "memory_retention_blocked_days": 90,
        "document_parse_timeout_seconds": 240,
        "document_parse_memory_mb": 1024,
        "document_process_timeout_seconds": 600,
        "documents_max_count": 500,
        "documents_max_pages": 10_000,
        "timezone": "Asia/Ho_Chi_Minh",
        "log_level": "INFO",
    }
    assert settings.model_dump(include=set(expected)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1,2", [1, 2]),
        ("[1, 2]", [1, 2]),
        (" 2 , 1, 2,", [2, 1]),
        ("", []),
        ("  ", []),
        ("[]", []),
        (str(2**63 - 1), [2**63 - 1]),
    ],
)
def test_admin_ids_formats(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: list[int]
) -> None:
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", value)
    assert get_settings().admin_telegram_ids == expected


def test_env_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", " 3 ")
    monkeypatch.setenv("RATE_LIMIT_NOTIFY_ONCE", "false")
    monkeypatch.setenv("FIXED_REPLY_THROTTLE_SECONDS", "0")
    settings = get_settings()
    assert settings.rate_limit_per_minute == 3
    assert settings.rate_limit_notify_once is False
    assert settings.fixed_reply_throttle_seconds == 0


@pytest.mark.parametrize(("value", "expected"), [("", None), ("0", 0), (" 0.7 ", 0.7), ("2", 2)])
@pytest.mark.parametrize("name", ["LLM_TEMPERATURE", "LLM_MEMORY_TEMPERATURE"])
def test_optional_temperature(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, expected: float | None
) -> None:
    monkeypatch.setenv(name, value)
    assert getattr(get_settings(), name.lower()) == expected


@pytest.mark.parametrize(
    ("model", "enabled"), [(None, False), ("", False), ("  ", False), ("openai/embedding", True)]
)
def test_documents_are_enabled_by_the_embedding_model(
    monkeypatch: pytest.MonkeyPatch, model: str | None, enabled: bool
) -> None:
    if model is not None:
        monkeypatch.setenv("EMBEDDING_MODEL", model)
    settings = get_settings()
    assert settings.documents_enabled is enabled
    # The key of the chat model must not be taken for one of the embedding model.
    assert (settings.llm_api_key is None, settings.embedding_api_key) == (False, None)


@pytest.mark.parametrize("empty", [False, True], ids=["unset", "empty"])
@pytest.mark.parametrize("name", REQUIRED)
def test_missing_required_setting(monkeypatch: pytest.MonkeyPatch, name: str, empty: bool) -> None:
    for secret in SECRETS:
        monkeypatch.setenv(secret, MARKER)
    if empty:
        monkeypatch.setenv(name, "")
    else:
        monkeypatch.delenv(name)
    with pytest.raises(ValidationError) as caught:
        Settings()
    assert [error["loc"] for error in caught.value.errors()] == [(name.lower(),)]
    _assert_no_marker(caught.value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RATE_LIMIT_PER_MINUTE", "abc"),
        ("RATE_LIMIT_PER_MINUTE", "0"),
        ("RATE_LIMIT_PER_MINUTE", "-1"),
        ("MAX_MESSAGE_CHARS", "0"),
        ("FIXED_REPLY_THROTTLE_SECONDS", "-1"),
        ("DOCUMENTS_MAX_COUNT", "0"),
        ("DOCUMENTS_MAX_PAGES", "0"),
        ("LLM_TEMPERATURE", "abc"),
        ("LLM_TEMPERATURE", "-0.1"),
        ("LLM_TEMPERATURE", "2.1"),
        ("LLM_TEMPERATURE", "nan"),
        ("LLM_TEMPERATURE", "inf"),
        ("LLM_MEMORY_TEMPERATURE", "-0.1"),
        ("LLM_MEMORY_TEMPERATURE", "nan"),
        ("DOCUMENT_PARSE_TIMEOUT_SECONDS", "0"),
        ("DOCUMENT_PARSE_MEMORY_MB", "255"),
        ("EMBEDDING_MODEL", "m" * 129),
        ("EMBEDDING_TIMEOUT_SECONDS", "0"),
        ("TIMEZONE", "Not/AZone"),
        ("TIMEZONE", "../etc"),
        ("TIMEZONE", "Asia"),
        ("LOG_LEVEL", "LOUD"),
        ("ADMIN_TELEGRAM_IDS", "abc"),
        ("ADMIN_TELEGRAM_IDS", "-5"),
        ("ADMIN_TELEGRAM_IDS", "0"),
        ("ADMIN_TELEGRAM_IDS", str(2**63)),
        ("ADMIN_TELEGRAM_IDS", "[1, "),
        ("ADMIN_TELEGRAM_IDS", "[true]"),
        ("TELEGRAM_WEBHOOK_URL", "http://example.com/hook"),
    ],
)
def test_invalid_value_rejected(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    for secret in SECRETS:
        monkeypatch.setenv(secret, MARKER)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as caught:
        Settings()
    assert {error["loc"][0] for error in caught.value.errors()} == {name.lower()}
    _assert_no_marker(caught.value)


def test_validation_error_hides_rejected_secret() -> None:
    with pytest.raises(ValidationError) as caught:
        Settings(telegram_bot_token=[MARKER], database_url={"a": MARKER})
    _assert_no_marker(caught.value)


def _assert_no_marker(error: ValidationError) -> None:
    assert error.__context__ is None
    shown = [str(error), repr(error), repr(error.errors()), error.json()]
    assert MARKER not in "".join(shown)


def test_secrets_not_in_repr(monkeypatch: pytest.MonkeyPatch, log_capture: LogCapture) -> None:
    for name in SECRETS:
        monkeypatch.setenv(name, f"{MARKER}-{name}")
    settings = get_settings()
    structlog.get_logger().info("x", settings=settings)
    assert len(log_capture.records) == 1
    shown = [
        repr(settings),
        str(settings),
        f"{settings}",
        repr(settings.model_dump()),
        settings.model_dump_json(),
        log_capture.text,
    ]
    assert all(MARKER not in text for text in shown)
    dumped = json.loads(settings.model_dump_json())
    for name in SECRETS:
        assert dumped[name.lower()] == "**********"
        assert getattr(settings, name.lower()).get_secret_value() == f"{MARKER}-{name}"


def test_environment_wins_over_env_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / "custom.env"
    env_file.write_text('LOG_LEVEL=DEBUG\nTIMEZONE="UTC"\nPOSTGRES_PASSWORD=x\n', "utf-8")
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    settings = Settings(_env_file=env_file)
    assert settings.log_level == "ERROR"
    assert settings.timezone == "UTC"


def test_settings_loaded_once(monkeypatch: pytest.MonkeyPatch) -> None:
    first = get_settings()
    monkeypatch.setenv("LLM_MODEL", "fake/other")
    assert get_settings() is first
    get_settings.cache_clear()
    assert get_settings().llm_model == "fake/other"


def test_settings_cache_not_shared_between_tests() -> None:
    assert get_settings.cache_info().currsize == 0
    assert get_settings().llm_model == FAKE_ENV["LLM_MODEL"]
