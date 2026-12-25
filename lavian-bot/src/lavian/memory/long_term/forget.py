"""Handles "don't remember this": forgets what came right before the request (AC-14).

Returns an outcome, never a text; the caller chooses the wording in the user's language.
"""

from collections.abc import Sequence
from typing import Literal

import structlog
from redis.exceptions import RedisError

from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryLockTimeout,
    MemoryWriteLock,
    PendingForgetStore,
)
from lavian.memory.short_term import Session, SessionStore, TurnRef

log = structlog.get_logger()

ForgetOutcome = Literal["ack", "retry"]


def turns_to_forget(session: Session, previous: TurnRef | None) -> list[TurnRef]:
    """Return the turns that a request to forget is about, the oldest first.

    ``previous`` is the turn before the request. Without an answer, it may have been the same
    request, lost in a failure. So the turns before it count as well, up to and including the
    latest one with an answer. A turn missing from the session ends the search too, and it counts:
    not everything that is removed from a session has been forgotten. Of an earlier session only
    ``previous`` is known.
    """
    if previous is None:
        return []
    if previous.session_id != session.session_id:
        return [previous]
    answered = {message.turn for message in session.messages if message.role == "assistant"}
    unanswered = {message.turn for message in session.messages} - answered
    first = previous.turn
    while first in unanswered and first > 1:
        first -= 1
    return [TurnRef(session.session_id, turn) for turn in range(first, previous.turn + 1)]


class PreviousTurnForgetter:
    """Forgets turns everywhere: in the session, pending extractions and long-term memory.

    The caller must handle the messages of one employee one at a time (`UserLock`).
    """

    def __init__(
        self,
        sessions: SessionStore,
        snapshots: ExtractionSnapshotStore,
        memory: MemoryService,
        lock: MemoryWriteLock,
        pending_forget: PendingForgetStore,
    ) -> None:
        self._sessions = sessions
        self._snapshots = snapshots
        self._memory = memory
        self._lock = lock
        self._pending_forget = pending_forget

    async def forget(self, employee_id: int, turns: Sequence[TurnRef]) -> ForgetOutcome:
        """Forget these turns, given oldest first, and those that earlier requests could not forget.

        "ack" means that all of them are gone from long-term memory. "retry" means that the memory
        was busy and nothing was deleted from it. Infrastructure errors are raised.
        """
        # Recorded before trying, not only on a timeout: after an error or a cancellation too,
        # the next request must not be acknowledged while one of these turns is remembered.
        unrecorded = [turn for turn in turns if not await self._try_record(employee_id, turn)]
        try:
            # In this order, what a failure leaves in the session still directly precedes the next
            # request, which can therefore find it.
            for turn in turns:
                await self._sessions.remove_turn(employee_id, *turn)
            await self._delete_from_memory(employee_id, turns)
        except MemoryLockTimeout:
            log.warning("memory.forget_prev.lock_timeout", employee_id=employee_id)
            await self._try_delete_snapshots(employee_id)
            for turn in unrecorded:
                # "retry" promises that the turn is recorded, so a failure is raised here.
                await self._pending_forget.add(employee_id, *turn)
            return "retry"
        except Exception:
            for turn in unrecorded:
                await self._try_record(employee_id, turn)
            raise
        return "ack"

    async def _delete_from_memory(self, employee_id: int, turns: Sequence[TurnRef]) -> None:
        """Delete what came from these turns and from the recorded ones, then the records."""
        async with self._lock(employee_id):
            # First, so that no waiting extraction can store a deleted item again.
            await self._snapshots.delete_all(employee_id)
            targets = {*turns, *await self._pending_forget.members(employee_id)}
            for session_id, turn in targets:
                await self._memory.delete_by_source(employee_id, session_id, turn)
            await self._pending_forget.clear(employee_id)

    async def _try_record(self, employee_id: int, turn: TurnRef) -> bool:
        """Record a turn that is still to be forgotten; False if Redis failed."""
        try:
            await self._pending_forget.add(employee_id, *turn)
        except RedisError as error:
            log.warning(
                "memory.forget_prev.not_recorded",
                employee_id=employee_id,
                error_type=type(error).__name__,
            )
            return False
        return True

    async def _try_delete_snapshots(self, employee_id: int) -> None:
        """Cancel what has not been extracted yet; what remains is covered by the recorded turns."""
        try:
            await self._snapshots.delete_all(employee_id)
        except RedisError as error:
            log.warning(
                "memory.forget_prev.snapshots_kept",
                employee_id=employee_id,
                error_type=type(error).__name__,
            )
