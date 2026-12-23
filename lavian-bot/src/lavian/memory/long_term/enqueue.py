"""How the bot asks for a turn to be extracted, without depending on the worker's queue."""

from typing import Protocol
from uuid import UUID


class ExtractionQueue(Protocol):
    """Accepts turns to extract. Only IDs are queued; the content stays in the snapshot."""

    async def enqueue(self, employee_id: int, session_id: UUID, turn: int) -> None:
        """Ask for the snapshot of this turn to be extracted later."""
        ...

    def close(self) -> None:
        """Release connections and threads at once. May be called again."""
        ...


class InMemoryExtractionQueue:
    """Records the requests, for tests. Duplicates are kept: the extractor copes with them."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, UUID, int]] = []

    async def enqueue(self, employee_id: int, session_id: UUID, turn: int) -> None:
        self.calls.append((employee_id, session_id, turn))

    def close(self) -> None:
        """There is nothing to release."""
