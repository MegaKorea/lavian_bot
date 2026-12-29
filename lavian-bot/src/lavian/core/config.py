"""Application settings, read from environment variables and ``.env``."""

import json
import re
from functools import lru_cache
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, PositiveInt, SecretStr, ValidationError, field_validator
from pydantic_core import InitErrorDetails
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

# Telegram user IDs are stored as PostgreSQL bigint.
TelegramId = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]

Temperature = Annotated[float, Field(ge=0, le=2, allow_inf_nan=False)]


class LogSettings(BaseSettings):
    """The only setting needed before the rest of the configuration is available."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    log_level: LogLevel = "INFO"

    def __init__(self, **values: Any) -> None:
        redacted: ValidationError | None = None
        try:
            super().__init__(**values)
        except ValidationError as exc:
            redacted = _without_inputs(exc)
        # Raised outside the except block so the original error, which holds the raw
        # values, is not reachable through __context__.
        if redacted is not None:
            raise redacted

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class Settings(LogSettings):
    """All settings. Field names are the lower-case environment variable names."""

    # Telegram. The webhook settings are only needed by `lavian api`.
    telegram_bot_token: SecretStr
    telegram_webhook_secret: SecretStr | None = None
    telegram_webhook_url: str | None = None
    admin_telegram_ids: Annotated[list[TelegramId], NoDecode] = Field(default_factory=list)

    # Where `lavian api` listens
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)

    # Infrastructure. The URLs may contain passwords.
    database_url: SecretStr
    redis_url: SecretStr
    celery_broker_url: SecretStr

    # LLM. The key may instead come from the provider's own variable read by LiteLLM,
    # which must be in the real environment: LiteLLM does not see ``.env``.
    llm_model: str
    llm_memory_model: str
    llm_api_key: SecretStr | None = None
    llm_api_base: str | None = None
    llm_timeout_seconds: PositiveInt = 30
    llm_max_output_tokens: PositiveInt = 1024
    llm_disable_thinking: bool = False
    # None is not sent: some models reject the parameter.
    llm_temperature: Temperature | None = None
    llm_memory_temperature: Temperature | None = None

    # Company documents. The key is never taken from `llm_api_key`. Providers with credentials of
    # their own (GigaChat and the cloud platforms) ignore it and read those from the environment.
    # The database stores the model's name with every document, hence its limit.
    embedding_model: str | None = Field(default=None, max_length=128)
    embedding_api_key: SecretStr | None = None
    embedding_api_base: str | None = None
    embedding_timeout_seconds: PositiveInt = 10

    # Limits
    rate_limit_per_minute: PositiveInt = 10
    rate_limit_per_day: PositiveInt = 100
    rate_limit_notify_once: bool = True
    start_rate_limit_per_minute: PositiveInt = 5
    fixed_reply_throttle_seconds: int = Field(default=60, ge=0)  # 0 turns throttling off
    max_message_chars: PositiveInt = 4000
    user_lock_wait_seconds: PositiveInt = 35

    # Short-term session
    session_idle_timeout_minutes: PositiveInt = 30
    session_max_messages: PositiveInt = 20

    # Long-term memory
    forget_confirm_timeout_seconds: PositiveInt = 120
    memory_max_items: PositiveInt = 50
    memory_snapshot_ttl_seconds: PositiveInt = 3600
    memory_lock_wait_seconds: PositiveInt = 10
    memory_extract_timeout_seconds: PositiveInt = 45
    memory_retention_blocked_days: PositiveInt = 90

    # Reading an uploaded document. Only Linux has the memory limit, and Python needs a part of it.
    document_parse_timeout_seconds: PositiveInt = 240
    document_parse_memory_mb: int = Field(default=1024, ge=256)
    document_actions_per_minute: PositiveInt = 60
    # Inactivity limit for the scope selection dialog.
    document_dialog_timeout_seconds: PositiveInt = 600
    # Everything the worker does with one document, from its download to the last write.
    document_process_timeout_seconds: PositiveInt = 600

    # Company documents, all together. A file without pages counts by its length.
    documents_max_count: PositiveInt = 500
    documents_max_pages: PositiveInt = 10_000

    timezone: str = "Asia/Ho_Chi_Minh"

    @field_validator("admin_telegram_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, value: object) -> object:
        """Accept ``1,2`` and ``[1, 2]``; an empty string means no admins."""
        if not isinstance(value, str):
            return value
        text = value.strip()
        if text.startswith("["):
            try:
                return json.loads(text)
            except ValueError:
                raise ValueError("must be a valid JSON list of integers") from None
        items = [item.strip() for item in text.split(",") if item.strip()]
        if not all(re.fullmatch(r"[0-9]{1,19}", item) for item in items):
            raise ValueError("must be a comma-separated or JSON list of positive integers")
        return [int(item) for item in items]

    @field_validator("admin_telegram_ids")
    @classmethod
    def _drop_duplicate_admin_ids(cls, value: list[int]) -> list[int]:
        return list(dict.fromkeys(value))

    @field_validator("telegram_webhook_url")
    @classmethod
    def _require_https(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("must be an https:// URL")
        return value

    @field_validator("timezone")
    @classmethod
    def _require_known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (LookupError, ValueError, OSError):
            raise ValueError("must be an IANA time zone name") from None
        return value

    @property
    def documents_enabled(self) -> bool:
        """Whether employees can ask about company documents (REQ-002)."""
        return bool(self.embedding_model)


def _without_inputs(error: ValidationError) -> ValidationError:
    """Copy a validation error without the rejected values.

    ``hide_input_in_errors`` only affects ``str()``; ``errors()`` and ``json()`` would
    still return the values, and for a missing field that is every other setting.
    """
    details: list[InitErrorDetails] = []
    for item in error.errors():
        detail = InitErrorDetails(type=item["type"], loc=item["loc"], input=None)
        if "ctx" in item:
            detail["ctx"] = item["ctx"]
        details.append(detail)
    return ValidationError.from_exception_data(error.title, details, hide_input=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings, loading them on first use."""
    return Settings()
