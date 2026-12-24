"""The whole bot, driven by fake Telegram updates.

Only Telegram, the model and the Celery queue are replaced: updates go through the real gates and
handlers, and data through PostgreSQL and Redis.
"""

import secrets
import string
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import timedelta
from itertools import count
from typing import Any, Final

from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncConnection
from telegram import InlineKeyboardMarkup, Message, Update, User
from telegram.error import BadRequest

from lavian.agent.runner import AgentRunner
from lavian.bot.app import build_application
from lavian.bot.container import build_container
from lavian.core.config import Settings
from lavian.db.engine import DatabaseSettings, create_engine
from lavian.db.models import Base
from lavian.i18n.types import Lang
from lavian.identity.types import Principal, Role
from lavian.llm.fake import FakeLLMGateway, LLMCall
from lavian.memory.long_term.enqueue import InMemoryExtractionQueue
from lavian.memory.long_term.extraction import ExtractOutcome, MemoryExtractor
from tests.bot.fakes import RecordingBot, TelegramHarness
from tests.conftest import FrozenClock, LogCapture

# Every ID of a test starts with the same random 13 digits. Redis keys contain an ID, so those of
# a test can be told from all others in the same Redis database.
IDS_PER_TEST: Final = 100_000
# Employee IDs start here, so that they never equal a Telegram ID of the same test.
EMPLOYEE_ID_OFFSET: Final = IDS_PER_TEST // 2
DEFAULT_NAME: Final = "Nguyễn Hoài Phương"
NO_MEMORIES: Final = '{"ops": []}'


# Checked as well, as a log may hold only the first or the last characters of a message.
MARKER_START: Final = "XYZ-"
MARKER_END: Final = "-QJW"


def new_marker() -> str:
    """Return text to recognise in a log. Letters only: digits could look like a card number."""
    letters = "".join(secrets.choice(string.ascii_uppercase) for _ in range(12))
    return f"{MARKER_START}MARKER-{letters}{MARKER_END}"


def log_marker_scan(log_capture: LogCapture, markers: Iterable[str]) -> None:
    """Fail if a marker occurs in anything logged, through structlog or stdlib logging (AC-18)."""
    leaked = [marker for marker in markers if marker in log_capture.text]
    assert not leaked, f"the log contains {leaked}"


class RedisNamespace:
    """The Redis keys of one test, recognised by the digits that all its IDs start with."""

    def __init__(self, redis: Redis, prefix: int) -> None:
        self._redis = redis
        self._pattern = f"*:{prefix}{'?' * len(str(IDS_PER_TEST - 1))}*"

    async def keys(self) -> list[bytes]:
        return [key async for key in self._redis.scan_iter(match=self._pattern, count=1000)]

    async def content(self) -> str:
        """Return every stored value as text, to look for messages that must not be stored."""
        values: list[bytes] = []
        for key in await self.keys():
            match await self._redis.type(key):
                case b"string":
                    values.append(await self._redis.get(key) or b"")
                case b"set":
                    values.extend(await self._redis.smembers(key))
                case other:
                    raise AssertionError(f"unexpected Redis type {other!r}")
        return b"\n".join(values).decode()

    async def advance(self, delta: timedelta) -> None:
        """Expire the keys as if this much time had passed; other keys are not touched."""
        elapsed_ms = round(delta.total_seconds() * 1000)
        for key in await self.keys():
            remaining_ms = await self._redis.pttl(key)
            if remaining_ms > elapsed_ms:
                await self._redis.pexpire(key, remaining_ms - elapsed_ms)
            elif remaining_ms >= 0:
                await self._redis.delete(key)

    async def delete(self) -> None:
        if keys := await self.keys():
            await self._redis.delete(*keys)


@dataclass
class BotMessage:
    """A message of the bot as the user sees it now, after any edit."""

    chat_id: int
    message_id: int
    text: str
    keyboard: InlineKeyboardMarkup | None = None

    @property
    def buttons(self) -> dict[str, str]:
        """The callback data of each button, by its label."""
        rows = self.keyboard.inline_keyboard if self.keyboard else ()
        return {button.text: str(button.callback_data) for row in rows for button in row}


class AcceptanceBot(RecordingBot):
    """Keeps the messages of the bot and lets it edit them."""

    def __init__(self, ids: Iterable[int]) -> None:
        super().__init__()
        object.__setattr__(self, "sent", [])
        object.__setattr__(self, "ids", ids)

    async def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        await super().send_message(chat_id, text, reply_markup=reply_markup, **kwargs)
        message = BotMessage(chat_id, next(self.ids), text, reply_markup)
        self.sent.append(message)
        chat = {"id": chat_id, "type": "private"}
        return Message.de_json(
            {"message_id": message.message_id, "date": 1, "chat": chat, "text": text}, self
        )

    async def edit_message_text(self, text, chat_id, message_id, reply_markup=None, **kwargs):
        message = self._find(chat_id, message_id)
        if (message.text, message.keyboard) == (text, reply_markup):
            raise BadRequest("Message is not modified")
        message.text, message.keyboard = text, reply_markup

    async def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None, **kwargs):
        self._find(chat_id, message_id).keyboard = reply_markup

    def _find(self, chat_id: int, message_id: int) -> BotMessage:
        for message in self.sent:
            if (message.chat_id, message.message_id) == (chat_id, message_id):
                return message
        raise BadRequest("Message to edit not found")


class AcceptanceHarness(TelegramHarness):
    """One bot with its admin. Time stands still until `advance` is called.

    ``llm`` answers with a numbered text unless a reply was queued with ``llm.add``, and finds
    nothing to remember. Extractions run only in `run_extractions` or through ``extractor``.
    """

    def __init__(
        self,
        settings: Settings,
        database: DatabaseSettings,
        open_redis: Callable[[], Redis],
        clock: FrozenClock,
    ) -> None:
        # Not `super().__init__`, which needs an identity service made without the container.
        prefix = 10**12 + secrets.randbelow(9 * 10**12)
        first_id = prefix * IDS_PER_TEST
        self.ids = count(first_id + 1)
        self.notices = None
        self.clock = clock
        self.marker = new_marker()
        # Content that must never be logged; the fixture checks this after every test.
        self.markers = [self.marker, MARKER_START, MARKER_END]
        self.admin = self.new_user("Admin")
        self.settings = settings.model_copy(
            update={
                "database_url": SecretStr(database.database_url.get_secret_value()),
                "admin_telegram_ids": [self.admin.id],
            }
        )
        self.llm = FakeLLMGateway(self._default_reply)
        self.queue = InMemoryExtractionQueue()
        self.bot = AcceptanceBot(self.ids)
        self.app = self.container = None
        self._first_employee_id = first_id + EMPLOYEE_ID_OFFSET
        self._open_redis = open_redis
        self._own_redis = open_redis()
        self.redis_keys = RedisNamespace(self._own_redis, prefix)

    def _default_reply(self, call: LLMCall) -> str:
        if call.purpose == "memory":
            return NO_MEMORIES
        return f"{self.marker} answer {len(self.llm.calls)}"

    async def open(self) -> None:
        """Empty the tables of the temporary test database and start the bot."""
        engine = create_engine(self.settings)
        try:
            async with engine.begin() as connection:
                for table in reversed(Base.metadata.sorted_tables):
                    await connection.execute(delete(table))
                await set_next_employee_id(connection, self._first_employee_id)
        finally:
            await engine.dispose()
        await self.start()
        admin = await self.principal(self.admin)
        assert admin.employee_id == self._first_employee_id, "Redis keys would not be recognised"

    async def close(self) -> None:
        try:
            await self.stop()
        finally:
            await self.redis_keys.delete()
            await self._own_redis.aclose()

    async def start(self) -> None:
        """Do what the bot process does at start-up."""
        services = self.container = build_container(self.settings, redis=self._open_redis())
        self.identity = services.identity
        services.agent_runner = AgentRunner(self.llm, services.memory, self.settings)
        services.extraction_queue = self.queue
        self.extractor = MemoryExtractor(
            self.llm, services.memory, services.snapshots, services.memory_lock
        )
        self.app = build_application(services, bot=self.bot)
        await self.app.initialize()
        await self.app.post_init(self.app)

    async def stop(self) -> None:
        # Either is missing if starting failed.
        try:
            if self.app:
                await self.app.shutdown()
        finally:
            if self.container:
                await self.container.close()

    async def restart(self) -> None:
        """Start a new process: only PostgreSQL and Redis keep their data."""
        await self.stop()
        await self.start()

    # People

    def new_user(self, name: str = "Telegram User", language_code: str | None = None) -> User:
        """Return a Telegram user unknown to the bot."""
        return User(next(self.ids), name, False, language_code=language_code)

    async def active_employee(
        self,
        full_name: str = DEFAULT_NAME,
        *,
        department: str = "Kinh doanh",
        role: Role = Role.EMPLOYEE,
        language_code: str | None = None,
        preferred_language: Lang | None = None,
        welcomed: bool = True,
    ) -> User:
        """Create an active employee; with ``welcomed=False`` the first answer greets them."""
        user = self.new_user(language_code=language_code)
        await self.identity.register_pending(user.id, user.full_name, language_code)
        admin = await self.principal(self.admin)
        person = await self.identity.approve(admin, user.id, full_name, department, role)
        if preferred_language:
            await self.identity.set_preferred_language(person, preferred_language)
        if welcomed:
            await self.identity.mark_welcomed(person.employee_id)
        self.markers.append(full_name)
        return user

    async def principal(self, user: User) -> Principal:
        """Return who the bot takes this user for."""
        return await self.identity.get_principal(user.id)

    # Conversation

    async def say(self, user: User, text: str | None = None, **options: Any) -> list[str]:
        """Send a message, wait until it is processed and return the replies to this user."""
        before = len(self.bot.sent)
        await self.dispatch(user, text, **options)
        return self.replies(user, before)

    async def press(self, user: User, data: str, message: BotMessage | None = None) -> list[str]:
        """Press a button of the message, by default the latest one, and return new replies.

        The data is not checked against the buttons: clients can send anything.
        """
        before = len(self.bot.sent)
        message = message or self.last_message(user)
        raw = self.update(user, kind="callback").to_dict()
        raw["callback_query"]["data"] = data
        raw["callback_query"]["message"]["message_id"] = message.message_id
        await self.app.process_update(Update.de_json(raw, self.bot))
        return self.replies(user, before)

    def replies(self, user: User, since: int = 0) -> list[str]:
        return [message.text for message in self.bot.sent[since:] if message.chat_id == user.id]

    def last_message(self, user: User) -> BotMessage:
        return next(message for message in reversed(self.bot.sent) if message.chat_id == user.id)

    async def advance(self, delta: timedelta) -> None:
        """Let time pass, for `clock.now()` and for what this test stored in Redis."""
        self.clock.advance(delta)
        await self.redis_keys.advance(delta)

    # Model

    @property
    def chat_calls(self) -> list[LLMCall]:
        """The requests for an answer, without those of the extractor."""
        return [call for call in self.llm.calls if call.purpose == "chat"]

    def system_prompt(self, call: int = -1) -> str:
        first = self.chat_calls[call].messages[0]
        assert first.role == "system"
        return first.content

    def conversation(self, call: int = -1) -> list[tuple[str, str]]:
        """Return role and text of the messages after the system prompt."""
        return [(message.role, message.content) for message in self.chat_calls[call].messages[1:]]

    async def run_extractions(self) -> list[ExtractOutcome]:
        """Do the worker's job for every turn queued so far, in order."""
        queued, self.queue.calls = self.queue.calls, []
        return [await self.extractor.extract(*call) for call in queued]


async def set_next_employee_id(connection: AsyncConnection, employee_id: int) -> None:
    await connection.execute(
        text("SELECT setval(pg_get_serial_sequence('employees', 'id'), :next, false)"),
        {"next": employee_id},
    )
