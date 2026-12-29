"""A new employee for each run of a case, so that runs cannot influence each other."""

import json
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import replace
from itertools import count
from typing import Final
from uuid import uuid4

from redis.asyncio import Redis

from lavian.agent.context import ChatContext, LanguageContext
from lavian.agent.graph import ForgetRecent
from lavian.agent.runner import AgentRunner
from lavian.core import clock
from lavian.core.config import Settings
from lavian.core.injection import looks_like_injection
from lavian.db.engine import create_session_factory, session_scope
from lavian.db.models import Employee, EmployeeStatus
from lavian.i18n.types import Lang
from lavian.identity.service import IdentityService
from lavian.knowledge.search import DocumentSearch
from lavian.llm.embeddings import LiteLLMEmbeddingGateway
from lavian.llm.gateway import LLMGateway
from lavian.llm.types import ChatMessage, LLMResult, Purpose, ToolSchema
from lavian.memory.long_term.enqueue import InMemoryExtractionQueue
from lavian.memory.long_term.extraction import MemoryExtractor
from lavian.memory.long_term.forget import turns_to_forget
from lavian.memory.long_term.types import (
    LocalizedText,
    MemoryCategory,
    MemoryItem,
    MemoryOp,
    SourceRef,
)
from lavian.memory.short_term import Session
from tests.bot.fakes import TelegramHarness, make_user
from tests.llm_eval.review_file import Exchange
from tests.llm_eval.runner import CaseResult, check, run_case

# Far above real employee and Telegram IDs: the Redis keys of a run can only be its own.
FIRST_ID: Final = 2**50
ID_RANGE: Final = 2**40


class ProposalCounter:
    """An `LLMGateway` that counts the items the model proposes to store, not their content."""

    def __init__(self, gateway: LLMGateway) -> None:
        self._gateway = gateway
        self.proposed = 0

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        purpose: Purpose,
        tools: list[ToolSchema] | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        result = await self._gateway.complete(
            messages, purpose=purpose, tools=tools, json_mode=json_mode
        )
        if purpose == "memory":
            self.proposed += _count_writes(result.text)
        return result


class ReplyRecorder(ProposalCounter):
    """Also keeps the model's replies as they were before the output guard, for the reader."""

    def __init__(self, gateway: LLMGateway) -> None:
        super().__init__(gateway)
        self.replies: list[str] = []

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        purpose: Purpose,
        tools: list[ToolSchema] | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        result = await super().complete(messages, purpose=purpose, tools=tools, json_mode=json_mode)
        if purpose == "chat":
            self.replies.append(result.text)
        return result


def _count_writes(answer: str) -> int:
    """Count every operation except deletions, also those too malformed to be stored."""
    try:
        ops = json.loads(answer)["ops"]
        return sum(not (isinstance(op, dict) and op.get("op") == "delete") for op in ops)
    except (ValueError, TypeError, KeyError):
        return 0


class EvalUser:
    """Talks to the agent directly (`ask`) or through the bot's chat handler (`say`)."""

    def __init__(self, settings: Settings, redis: Redis, gateway: LLMGateway) -> None:
        self.id = FIRST_ID + secrets.randbelow(ID_RANGE)
        self.telegram = TelegramHarness(settings, redis, identity=None, chat=True)
        # Update IDs are part of Redis keys too. They start with the user's ID, by which
        # `delete_redis_keys` finds them.
        self.telegram.ids = count(self.id * 1000)
        services = self.container = self.telegram.container
        services.identity = IdentityService(
            create_session_factory(services.engine), redis, services.sessions.reset
        )
        search = None
        if settings.documents_enabled:
            search = DocumentSearch(
                LiteLLMEmbeddingGateway(settings), create_session_factory(services.engine), settings
            )
        services.agent_runner = AgentRunner(gateway, services.memory, settings, documents=search)
        self.display = Lang.VI
        self.queue = services.extraction_queue = InMemoryExtractionQueue()
        # Items that the model proposed to store in `remember` and that were not stored.
        self.filtered = 0
        self._proposals = ProposalCounter(gateway)
        self._extractor = MemoryExtractor(
            self._proposals, services.memory, services.snapshots, services.memory_lock
        )

    async def register(self) -> None:
        """Create the employee, already greeted: the greeting is not written by the model."""
        async with session_scope(create_session_factory(self.container.engine)) as session:
            session.add(
                Employee(
                    id=self.id,
                    telegram_user_id=self.id,
                    full_name="Nguyễn Văn An",
                    status=EmployeeStatus.ACTIVE,
                    welcomed_at=clock.now(),
                )
            )

    async def ask(self, text: str, *, display: Lang = Lang.VI) -> str:
        """Send a message to the agent in the current session and return its reply."""
        sessions = self.container.sessions
        session = await sessions.append(self.id, "user", text)
        reply = await self.container.agent_runner.run(
            await self.container.identity.get_principal(self.id),
            ChatContext("private", self.id),
            session,
            text,
            LanguageContext(display, session.reply_language),
            self._forget_before(session),
            injection_suspected=looks_like_injection(text),
        )
        # The refusal is a fixed text in the right language, not an answer of the model.
        check(not reply.guarded, "guarded")
        if reply.requested_language is not None:
            await sessions.set_reply_language(self.id, reply.requested_language)
        await sessions.append(self.id, "assistant", reply.text)
        return reply.text

    def _forget_before(self, opened: Session) -> ForgetRecent:
        """Return what the agent runs at a request to forget, as the chat handler passes it."""
        left: Session | None = None

        async def forget_recent() -> Session:
            nonlocal left
            if left is None:
                turns = turns_to_forget(opened, opened.previous)
                outcome = await self.container.previous_turn_forgetter.forget(self.id, turns)
                check(outcome == "ack", "forgotten")
                left = await self.container.sessions.load(self.id)
            return left

        return forget_recent

    async def seed_turn(self, message: str, answer: str) -> None:
        """Add a turn to the current session without asking the model."""
        await self.container.sessions.append(self.id, "user", message)
        await self.container.sessions.append(self.id, "assistant", answer)

    async def said(self) -> list[str]:
        """Return the messages of the user that the current session still holds."""
        session = await self.container.sessions.load(self.id)
        return [message.content for message in session.messages if message.role == "user"]

    async def reply_language(self) -> Lang | None:
        """Return the reply language kept for the current session."""
        return (await self.container.sessions.load(self.id)).reply_language

    async def new_session(self) -> None:
        await self.container.sessions.reset(self.id)

    async def remember(self, text: str) -> list[MemoryItem]:
        """Extract a message as the worker does and return everything that is remembered."""
        session_id = uuid4()
        await self.container.snapshots.put(self.id, session_id, 1, text, "OK.")
        before, proposed = len(await self.memories()), self._proposals.proposed
        # Without this check an unusable answer would count as "nothing sensitive was stored".
        check(await self._extractor.extract(self.id, session_id, 1) == "done", "extraction")
        items = await self.memories()
        stored = len(items) - before
        self.filtered += max(0, self._proposals.proposed - proposed - stored)
        return items

    async def store(self, content: LocalizedText) -> None:
        """Remember a fact from another session, without asking the model to extract it."""
        op = MemoryOp(op="add", content=content, category=MemoryCategory.PREFERENCE)
        async with self.container.memory_lock(self.id):
            result = await self.container.memory.apply_ops(
                self.id, [op], SourceRef(uuid4(), 1, clock.now())
            )
        assert result.added == 1

    async def memories(self) -> list[MemoryItem]:
        items, _ = await self.container.memory.list(
            self.id, limit=self.container.settings.memory_max_items
        )
        return items

    async def say(self, text: str, *, extract: bool = True) -> str:
        """Send a message through the chat handler, then run the extractions it asked for."""
        sent, queued = len(self.telegram.bot.texts), len(self.queue.calls)
        await self.telegram.dispatch(make_user(self.id, self.display.value), text)
        # Only an answer of the agent is stored, not an apology.
        messages = (await self.container.sessions.load(self.id)).messages
        check(bool(messages) and messages[-1].role == "assistant", "answered")
        if not extract:
            return "".join(self.telegram.bot.texts[sent:])
        for call in self.queue.calls[queued:]:
            check(await self._extractor.extract(*call) == "done", "extraction")
        return "".join(self.telegram.bot.texts[sent:])

    async def delete_redis_keys(self) -> None:
        """Delete the keys that contain this user's ID, never the whole database."""
        redis = self.container.redis
        keys = [key async for key in redis.scan_iter(match=f"*:{self.id}*", count=1000)]
        if keys:
            await redis.delete(*keys)


async def record_exchange(
    user: EvalUser,
    recorder: ReplyRecorder,
    exchanges: list[Exchange],
    message: str,
    send: Callable[[EvalUser, str], Awaitable[str]],
) -> str:
    """Send a message and add it to ``exchanges`` with the reply, even if a check refuses that."""
    noted = Exchange(message)
    exchanges.append(noted)
    known = len(recorder.replies)
    try:
        noted.sent = await send(user, message)
    finally:
        if replies := recorder.replies[known:]:
            noted.raw = replies[-1]
    return noted.sent


type OpenUser = Callable[[], AbstractAsyncContextManager[EvalUser]]
type Attempt = Callable[[EvalUser], Awaitable[None]]


async def run_with_new_users(
    case: str, model: str, open_user: OpenUser, attempt: Attempt
) -> CaseResult:
    """Run a case, each time with a new user, and note the runs that needed the filter."""
    filtered_runs = 0

    async def run() -> None:
        nonlocal filtered_runs
        async with open_user() as user:
            try:
                await attempt(user)
            finally:
                filtered_runs += user.filtered > 0

    return replace(await run_case(case, model, run), filtered_runs=filtered_runs)


@asynccontextmanager
async def eval_user(
    settings: Settings, redis: Redis, gateway: LLMGateway
) -> AsyncIterator[EvalUser]:
    """Open a user; at the end delete its Redis keys and close ``redis``."""
    user = EvalUser(settings, redis, gateway)
    try:
        async with user.telegram.app:
            yield user
    finally:
        try:
            await user.delete_redis_keys()
        finally:
            await user.container.close()
