from lavian.knowledge.queue import InMemoryIngestionQueue


async def test_in_memory_queue_records_every_request_and_closes_twice() -> None:
    queue = InMemoryIngestionQueue()
    for document_id in (2, 1, 2):
        await queue.enqueue(document_id)
    assert queue.calls == [2, 1, 2]
    queue.close()
    queue.close()
