"""Failures of a search that need no database (REQ-002 AC-21).

tests/db/test_document_search.py covers what a search finds.
"""

from unittest.mock import Mock

import pytest
from sqlalchemy.exc import OperationalError

from lavian.core.config import Settings
from lavian.knowledge.search import DocumentSearch
from lavian.llm.embeddings import EmbeddingCall, FakeEmbeddingGateway
from lavian.llm.gateway import LLMUnavailable
from tests.conftest import LogCapture


async def test_ac21_embedding_failure_raises(settings: Settings, log_capture: LogCapture) -> None:
    gateway = FakeEmbeddingGateway()
    gateway.errors = [LLMUnavailable("timeout")]
    # No connection is held while waiting for the provider.
    sessions = Mock(side_effect=AssertionError("a session was opened before the vectors exist"))

    with pytest.raises(LLMUnavailable, match="timeout"):
        await DocumentSearch(gateway, sessions, settings).search(1, ["nghỉ phép"])

    timeout_seconds = settings.embedding_timeout_seconds
    assert gateway.calls == [EmbeddingCall(("nghỉ phép",), timeout_seconds)]
    assert log_capture.records == []


async def test_ac21_database_failure_raises(settings: Settings, log_capture: LogCapture) -> None:
    sessions = Mock(side_effect=OperationalError("SELECT 1", {}, Exception("connection lost")))

    with pytest.raises(OperationalError):
        await DocumentSearch(FakeEmbeddingGateway(), sessions, settings).search(1, ["nghỉ phép"])

    assert log_capture.records == []
