"""Handles "don't remember this": forgets the turn before the one that asked for it (AC-14).

Returns an outcome, never a text; the caller chooses the wording in the user's language.
"""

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
from lavian.memory.short_term import SessionStore, TurnRef

log = structlog.get_logger()

ForgetOutcome = Literal["ack", "retry"]


class PreviousTurnForgetter:
    """Forgets a turn everywhere: in the session, pending extractions and long-term memory.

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

    async def forget(self, employee_id: int, previous: TurnRef | None) -> ForgetOutcome:
        """Forget the turn `previous`, and those that earlier requests could not forget.

        None means that there was no turn before the request. "ack" means that all of them are
        gone from long-term memory. "retry" means that the memory was busy and nothing was deleted
        from it. Infrastructure errors are raised.
        """
        # Recorded before trying, not only on a timeout: after an error or a cancellation too,
        # the next request must not be acknowledged while this turn is remembered.
        recorded = previous is None or await self._try_record(employee_id, previous)
        try:
            if previous is not None:
                await self._sessions.remove_turn(employee_id, *previous)
            await self._delete_from_memory(employee_id, previous)
        except MemoryLockTimeout:
            log.warning("memory.forget_prev.lock_timeout", employee_id=employee_id)
            await self._try_delete_snapshots(employee_id)
            if previous is not None and not recorded:
                # "retry" promises that the turn is recorded, so a failure is raised here.
                await self._pending_forget.add(employee_id, *previous)
            return "retry"
        except Exception:
            if previous is not None and not recorded:
                await self._try_record(employee_id, previous)
            raise
        return "ack"

    async def _delete_from_memory(self, employee_id: int, previous: TurnRef | None) -> None:
        """Delete what came from this turn and from the recorded ones, then the records."""
        async with self._lock(employee_id):
            # First, so that no waiting extraction can store a deleted item again.
            await self._snapshots.delete_all(employee_id)
            targets = set(await self._pending_forget.members(employee_id))
            if previous is not None:
                targets.add(previous)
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
        """Cancel what has not been extracted yet; what remains is covered by the recorded turn."""
        try:
            await self._snapshots.delete_all(employee_id)
        except RedisError as error:
            log.warning(
                "memory.forget_prev.snapshots_kept",
                employee_id=employee_id,
                error_type=type(error).__name__,
            )
