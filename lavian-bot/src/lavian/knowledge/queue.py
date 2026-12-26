"""How the bot asks for a document to be processed, without depending on the worker's queue."""

from typing import Protocol


class IngestionQueue(Protocol):
    """Accepts documents to process. Only the ID is queued; the rest stays in the database."""

    async def enqueue(self, document_id: int) -> None:
        """Ask for this document to be processed later."""
        ...

    def close(self) -> None:
        """Release connections and threads at once. May be called again."""
        ...


class InMemoryIngestionQueue:
    """Records the requests, for tests. Duplicates are kept: a document is processed only once."""

    def __init__(self) -> None:
        self.calls: list[int] = []

    async def enqueue(self, document_id: int) -> None:
        self.calls.append(document_id)

    def close(self) -> None:
        """There is nothing to release."""
