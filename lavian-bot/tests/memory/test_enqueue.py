"""The queue interface between the bot and the worker (AC-10)."""

import asyncio
from uuid import UUID

from lavian.memory.long_term.enqueue import ExtractionQueue, InMemoryExtractionQueue

S1 = UUID(int=1)
S2 = UUID(int=2)


async def test_requests_are_recorded_in_order_with_duplicates():
    recorded = InMemoryExtractionQueue()
    queue: ExtractionQueue = recorded
    await queue.enqueue(1, S1, 1)
    await queue.enqueue(1, S1, 1)
    await queue.enqueue(2, S2, 7)
    assert recorded.calls == [(1, S1, 1), (1, S1, 1), (2, S2, 7)]


async def test_concurrent_requests_are_all_recorded():
    queue = InMemoryExtractionQueue()
    await asyncio.gather(*(queue.enqueue(1, S1, turn) for turn in range(100)))
    assert sorted(turn for _, _, turn in queue.calls) == list(range(100))
