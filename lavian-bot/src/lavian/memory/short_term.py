"""Short-term memory: the current conversation of each employee, kept only in Redis (ADR-003).

A session starts with a user message and ends when it has been idle for
``SESSION_IDLE_TIMEOUT_MINUTES`` or is reset. Nothing else creates one: reading, setting the
reply language or saving an assistant reply for a session that has ended stores nothing, so
content removed by a reset cannot come back.

Messages are processed concurrently, so one sent before `/new` may be stored after it. A reset can
therefore leave the id of its message as a marker: older messages no longer change the session.

The latest turn is known even after its session has ended, because "don't remember this" right
after `/new` still means the turn before it.
"""

import asyncio
import random
from collections.abc import Awaitable, Callable, Collection
from datetime import datetime
from typing import Final, Literal, NamedTuple
from uuid import UUID, uuid4

import structlog
from pydantic import BaseModel, Field, ValidationError
from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from redis.exceptions import WatchError

from lavian.core import clock
from lavian.core.config import Settings
from lavian.i18n.types import Lang

log = structlog.get_logger()

# One employee rarely has more than two writers at a time, so this is only a safety bound.
MAX_WRITE_ATTEMPTS: Final = 20
MAX_RETRY_DELAY_SECONDS: Final = 0.05


class SessionMessage(BaseModel):
    """One message; a user message and the reply to it share the same turn number."""

    role: Literal["user", "assistant"]
    content: str = Field(repr=False)
    ts: datetime
    turn: int
    # The company documents that a reply may contain something of (REQ-002 AC-16, AC-17, AC-19).
    # Only stored when there are any.
    document_ids: tuple[int, ...] = Field(default=(), exclude_if=lambda ids: not ids)


class TurnRef(NamedTuple):
    """Names one turn, also after its session has ended."""

    session_id: UUID
    turn: int


class Session(BaseModel):
    """A conversation. ``turn`` is the number of the latest user message, 0 before the first."""

    session_id: UUID = Field(default_factory=uuid4)
    turn: int = 0
    messages: list[SessionMessage] = Field(default_factory=list)
    reply_language: Lang | None = None
    # The message is older than the last reset: this session is not stored, only usable to answer.
    superseded: bool = Field(default=False, exclude=True)
    # The turn before the one that `append` has just opened, perhaps in an earlier session.
    previous: TurnRef | None = Field(default=None, exclude=True)
    # There may be such a turn, but newer ones were opened since, so it is not known any more.
    previous_uncertain: bool = Field(default=False, exclude=True)

    def without_turns(self, turns: Collection[int]) -> "Session":
        """Return a copy without any message of these turns; everything else is kept."""
        kept = [message for message in self.messages if message.turn not in turns]
        return self.model_copy(update={"messages": kept})


class _Superseded(Exception):  # noqa: N818
    """The message that a write belongs to was sent before the last reset."""


class SessionStore:
    """Sessions stored as JSON under ``sess:{employee_id}``.

    ``sessnew:{employee_id}`` holds the id of the message that last reset the session. Telegram's
    message ids increase within a private chat; a write given an older id leaves the session alone.

    ``lastturn:{employee_id}`` holds ``{session_id}:{turn}`` of the latest turn. A reset keeps it.

    Concurrent writes to one session are all applied. A write that keeps conflicting raises
    `redis.exceptions.WatchError`.
    """

    def __init__(self, redis: Redis, settings: Settings) -> None:
        self._redis = redis
        self._ttl_seconds = settings.session_idle_timeout_minutes * 60
        # A message may wait this long for the one before it, and must still find the marker and
        # the latest turn.
        self._extended_ttl_seconds = self._ttl_seconds + settings.user_lock_wait_seconds
        self._max_messages = settings.session_max_messages

    async def load(self, employee_id: int) -> Session:
        """Return the current session, or a new empty one, which is not stored."""
        return _parse(employee_id, await self._redis.get(_key(employee_id))) or Session()

    async def last_turn(self, employee_id: int) -> TurnRef | None:
        """Return the turn that a new one would follow."""
        raw = await self._redis.get(_last_turn_key(employee_id))
        return _latest_turn(employee_id, raw, await self.load(employee_id))

    async def append(
        self,
        employee_id: int,
        role: Literal["user", "assistant"],
        content: str,
        *,
        message_id: int | None = None,
        document_ids: Collection[int] = (),
    ) -> Session:
        """Add a message and restart the idle timeout; a user message starts a new turn.

        An assistant reply whose session has ended is not stored. ``message_id`` is that of the
        user message of the turn. If it was sent before the last reset, no message is stored and
        the result is ``superseded``: a session of its own, holding only this message if from the
        user. Such a turn becomes the latest one too, unless the new conversation has begun.

        ``document_ids`` are the company documents that an assistant reply is based on.
        """
        # Lone surrogates cannot be encoded as UTF-8.
        content = content.encode("utf-8", "replace").decode("utf-8")
        if role == "user":
            return await self._open_turn(employee_id, content, message_id)

        def answer(session: Session | None) -> Session | None:
            return session and self._with_message(session, role, content, document_ids)

        try:
            updated = await self._update(
                employee_id, answer, restart_timeout=True, message_id=message_id
            )
        except _Superseded:
            return Session(superseded=True)
        return updated or Session()

    async def remove_turn(self, employee_id: int, session_id: UUID, turn: int) -> int:
        """Delete every message of one turn; see `remove_turns`."""
        return await self.remove_turns(employee_id, session_id, (turn,))

    async def remove_turns(self, employee_id: int, session_id: UUID, turns: Collection[int]) -> int:
        """Delete every message of these turns, all or none, and return how many there were.

        Nothing happens if that session has ended. The session, its turn counter, reply language
        and remaining lifetime are kept.
        """
        removed = 0

        def remove(session: Session | None) -> Session | None:
            nonlocal removed
            removed = 0
            if session is None or session.session_id != session_id:
                return None
            left = session.without_turns(turns)
            removed = len(session.messages) - len(left.messages)
            return left if removed else None

        await self._update(employee_id, remove, restart_timeout=False)
        return removed

    async def set_reply_language(
        self, employee_id: int, lang: Lang, *, message_id: int | None = None
    ) -> Session:
        """Use ``lang`` for replies until the session ends; its remaining lifetime is kept.

        Without a current session, or if the message was sent before the last reset, nothing is
        stored, but the returned one has the language.
        """

        def set_language(session: Session | None) -> Session | None:
            return session and session.model_copy(update={"reply_language": lang})

        try:
            updated = await self._update(
                employee_id, set_language, restart_timeout=False, message_id=message_id
            )
        except _Superseded:
            return Session(reply_language=lang, superseded=True)
        return updated or Session(reply_language=lang)

    async def reset(self, employee_id: int, *, message_id: int | None = None) -> None:
        """End the current session, if any.

        With the id of the message asking for it, messages sent before that one can no longer
        change the session. Nothing happens if a newer message has already reset it.
        """
        if message_id is None:
            await self._redis.delete(_key(employee_id))
        else:
            await self._reset_before(employee_id, message_id)
        log.info("session.reset", employee_id=employee_id)

    async def _reset_before(self, employee_id: int, message_id: int) -> None:
        marker = _marker_key(employee_id)

        async def replace(pipe: Pipeline) -> None:
            if message_id <= int(await pipe.get(marker) or 0):
                return
            pipe.multi()  # type: ignore[no-untyped-call]
            pipe.delete(_key(employee_id))
            pipe.set(marker, message_id, ex=self._extended_ttl_seconds)
            await pipe.execute()

        await self._transaction(replace, marker)

    def _with_message(
        self,
        session: Session,
        role: Literal["user", "assistant"],
        content: str,
        document_ids: Collection[int] = (),
    ) -> Session:
        turn = session.turn + 1 if role == "user" else session.turn
        message = SessionMessage(
            role=role,
            content=content,
            ts=clock.now(),
            turn=turn,
            document_ids=tuple(document_ids),
        )
        messages = _trim([*session.messages, message], self._max_messages)
        return session.model_copy(update={"turn": turn, "messages": messages})

    async def _open_turn(self, employee_id: int, content: str, message_id: int | None) -> Session:
        """Store a user message and make its turn the latest one, both or neither."""
        key, marker = _key(employee_id), _marker_key(employee_id)
        last_turn = _last_turn_key(employee_id)
        # An attempt may have succeeded although its confirmation was lost. The turn must then
        # neither be opened twice nor follow itself.
        attempt = Session()
        opened: list[TurnRef] = []
        previous: TurnRef | None = None

        async def replace(pipe: Pipeline) -> Session:
            nonlocal attempt, previous
            superseded = message_id is not None and message_id < int(await pipe.get(marker) or 0)
            current = _parse(employee_id, await pipe.get(key)) or Session()
            if attempt.messages and attempt.messages[-1] in current.messages:
                return attempt
            latest = _latest_turn(employee_id, await pipe.get(last_turn), current)
            in_current = latest is not None and latest.session_id == current.session_id
            if superseded and in_current:
                # That turn was sent after the reset, hence after this one, and stays the latest.
                session = Session(superseded=True, previous_uncertain=True)
                return self._with_message(session, "user", content)
            if in_current or latest not in opened:
                previous = latest
            session = Session(superseded=True) if superseded else current
            attempt = self._with_message(session, "user", content)
            attempt.previous = previous
            opened.append(TurnRef(attempt.session_id, attempt.turn))
            pipe.multi()  # type: ignore[no-untyped-call]
            if not superseded:
                pipe.set(key, attempt.model_dump_json(), ex=self._ttl_seconds)
            turn = f"{attempt.session_id}:{attempt.turn}"
            pipe.set(last_turn, turn, ex=self._extended_ttl_seconds)
            await pipe.execute()
            return attempt

        return await self._transaction(replace, key, marker, last_turn)

    async def _update(
        self,
        employee_id: int,
        change: Callable[[Session | None], Session | None],
        *,
        restart_timeout: bool,
        message_id: int | None = None,
    ) -> Session | None:
        """Atomically replace the session by ``change(session)``; None means no write.

        ``change`` is called again with the new state when another write came in between.
        Raises `_Superseded` if ``message_id`` is older than the last reset.
        """
        key, marker = _key(employee_id), _marker_key(employee_id)

        async def replace(pipe: Pipeline) -> Session | None:
            if message_id is not None and message_id < int(await pipe.get(marker) or 0):
                raise _Superseded
            updated = change(_parse(employee_id, await pipe.get(key)))
            if updated is None:
                return None
            pipe.multi()  # type: ignore[no-untyped-call]
            if restart_timeout:
                pipe.set(key, updated.model_dump_json(), ex=self._ttl_seconds)
                pipe.expire(_last_turn_key(employee_id), self._extended_ttl_seconds)
            else:
                # XX: if the session expires just now, KEEPTTL alone would recreate it
                # without any expiry.
                pipe.set(key, updated.model_dump_json(), xx=True, keepttl=True)
            stored, *_ = await pipe.execute()
            if not stored:
                raise WatchError("session expired while it was being changed")
            return updated

        return await self._transaction(replace, key, marker)

    async def _transaction[T](self, operation: Callable[[Pipeline], Awaitable[T]], *keys: str) -> T:
        """Run ``operation`` while watching the keys, again if one of them was changed."""
        for attempt in range(MAX_WRITE_ATTEMPTS):
            if attempt:
                delay = min(MAX_RETRY_DELAY_SECONDS, 0.001 * 2**attempt)
                await asyncio.sleep(random.uniform(0, delay))
            async with self._redis.pipeline(transaction=True) as pipe:
                await pipe.watch(*keys)
                try:
                    return await operation(pipe)
                except WatchError:
                    continue
        raise WatchError("session is being changed by too many writers")


def _key(employee_id: int) -> str:
    return f"sess:{employee_id}"


def _marker_key(employee_id: int) -> str:
    return f"sessnew:{employee_id}"


def _last_turn_key(employee_id: int) -> str:
    return f"lastturn:{employee_id}"


def _latest_turn(employee_id: int, raw: str | bytes | None, current: Session) -> TurnRef | None:
    """Parse the stored latest turn; without a readable one it is that of the current session."""
    if raw is not None:
        try:
            session_id, turn = (raw.decode() if isinstance(raw, bytes) else raw).split(":")
            return TurnRef(UUID(session_id), int(turn))
        except ValueError:
            log.warning("session.last_turn_corrupt", employee_id=employee_id)
    # A session stored by a version without that key.
    return TurnRef(current.session_id, current.turn) if current.turn else None


def _parse(employee_id: int, raw: str | bytes | None) -> Session | None:
    """Parse a stored session; one that cannot be read counts as ended."""
    if raw is None:
        return None
    try:
        return Session.model_validate_json(raw)
    except ValidationError:
        # The error quotes the stored messages, so it is neither logged nor re-raised.
        log.warning("session.corrupt", employee_id=employee_id)
        return None


def _trim(messages: list[SessionMessage], limit: int) -> list[SessionMessage]:
    """Drop the oldest turns, always whole, until at most ``limit`` messages remain.

    The latest turn is kept even if it is longer than ``limit``.
    """
    while len(messages) > limit and messages[0].turn != messages[-1].turn:
        oldest = messages[0].turn
        messages = [message for message in messages if message.turn != oldest]
    return messages
