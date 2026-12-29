"""The documented commands as real processes against PostgreSQL, and Redis for the worker.

The other tests call the same code in this process. These cover what only a process has: the
command line, the environment, logging, the worker's pool and its shutdown.
"""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from redis.asyncio import Redis
from sqlalchemy import func, inspect, select

from lavian.core.config import get_settings
from lavian.db.engine import create_engine, create_session_factory
from lavian.db.models import Employee, EmployeeStatus, MemoryItem
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore
from lavian.worker.publisher import create_publisher
from lavian.worker.queue import CeleryExtractionQueue, CeleryIngestionQueue, CeleryPublisher
from tests.db.conftest import ALEMBIC_INI
from tests.llm_eval.environment import REDIS_VARIABLE, require_test_redis

pytestmark = pytest.mark.db

COMMAND_TIMEOUT_SECONDS = 60
# Includes starting the worker, which imports LiteLLM.
TASKS_TIMEOUT_SECONDS = 90
LAVIAN = Path(sys.executable).with_name("lavian")

CONTENT = {"vi": "Câu.", "en": "Sentence.", "id": "Kalimat."}
ADD = {"op": "add", "content": CONTENT, "source_language": "vi", "category": "work"}


def use_database(monkeypatch, database) -> None:
    monkeypatch.setenv("DATABASE_URL", database.database_url.get_secret_value())


def test_alembic_command_upgrades_and_downgrades(empty_database, fake_env, monkeypatch):
    use_database(monkeypatch, empty_database)

    def alembic(*args: str) -> set[str]:
        arguments = [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), *args]
        done = subprocess.run(arguments, capture_output=True, timeout=COMMAND_TIMEOUT_SECONDS)
        assert done.returncode == 0, done.stderr.decode(errors="replace")

        async def tables() -> set[str]:
            engine = create_engine(empty_database)
            try:
                async with engine.connect() as connection:
                    return set(await connection.run_sync(lambda c: inspect(c).get_table_names()))
            finally:
                await engine.dispose()

        return asyncio.run(tables())

    application_tables = {Employee.__tablename__, MemoryItem.__tablename__}
    assert application_tables <= alembic("upgrade", "head")
    assert alembic("downgrade", "base") <= {"alembic_version"}
    assert application_tables <= alembic("upgrade", "head")


class ModelStub(BaseHTTPRequestHandler):
    """Answers every OpenAI chat completion with one fact to remember."""

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        message = {"role": "assistant", "content": json.dumps({"ops": [ADD]})}
        body = json.dumps(
            {
                "id": "stub",
                "object": "chat.completion",
                "created": 0,
                "model": "stub",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output free of access logs."""


@pytest.fixture
def model_url() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelStub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


@contextmanager
def running_worker(log: Path) -> Iterator[subprocess.Popen[bytes]]:
    # One process, so that the second task runs on the event loop that the first one has used.
    with log.open("wb") as output:
        process = subprocess.Popen(
            [str(LAVIAN), "worker", "--concurrency=1"], stdout=output, stderr=subprocess.STDOUT
        )
        try:
            yield process
        finally:
            process.terminate()
            try:
                process.wait(COMMAND_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def task_events(log: Path) -> list[str]:
    """Return how each task ended; the lines that are not JSON are Celery's banner."""
    # The worker may be writing the last line right now.
    *lines, _ = log.read_text(encoding="utf-8", errors="replace").split("\n")
    events = [json.loads(line).get("event", "") for line in lines if line.startswith("{")]
    return [event for event in events if event.startswith(("memory.extract", "documents."))]


def test_worker_command_handles_two_tasks_in_a_row(
    alembic_config, empty_database, fake_env, monkeypatch, tmp_path, model_url
):
    redis_url = os.getenv(REDIS_VARIABLE)
    if not redis_url:
        pytest.skip(f"set {REDIS_VARIABLE} to a Redis database for tests")
    require_test_redis(redis_url)
    command.upgrade(alembic_config, "head")
    use_database(monkeypatch, empty_database)
    for name, value in {
        "REDIS_URL": redis_url,
        "CELERY_BROKER_URL": redis_url,
        "LLM_MODEL": "openai/stub",
        "LLM_MEMORY_MODEL": "openai/stub",
        "LLM_API_BASE": model_url,
    }.items():
        monkeypatch.setenv(name, value)
    settings = get_settings()
    log = tmp_path / "worker.log"

    async def scenario(process: subprocess.Popen[bytes]) -> int:
        engine, redis = create_engine(empty_database), Redis.from_url(redis_url)
        sessions = create_session_factory(engine)
        snapshots, publisher = ExtractionSnapshotStore(redis, settings), create_publisher(settings)
        shared = CeleryPublisher(publisher)
        queue, session_id = CeleryExtractionQueue(shared), uuid4()

        async def count_items() -> int:
            async with sessions() as session:
                return await session.scalar(select(func.count(MemoryItem.id))) or 0

        async with sessions.begin() as session:
            employee = Employee(telegram_user_id=1, status=EmployeeStatus.ACTIVE)
            session.add(employee)
            await session.flush()
            owner = employee.id
        try:
            for turn in (1, 2):
                await snapshots.put(owner, session_id, turn, "user", "assistant")
                await queue.enqueue(owner, session_id, turn)
            # Left from a time when documents were turned on. It must not stay in its queue.
            await CeleryIngestionQueue(shared).enqueue(1)
            deadline = time.monotonic() + TASKS_TIMEOUT_SECONDS
            while len(task_events(log)) < 3 and process.poll() is None:
                if time.monotonic() > deadline:
                    break
                await asyncio.sleep(0.2)
            return await count_items()
        finally:
            await snapshots.delete_all(owner)
            publisher.close()
            await redis.aclose()
            await engine.dispose()

    with running_worker(log) as process:
        items = asyncio.run(scenario(process))
    output = log.read_text(encoding="utf-8", errors="replace")
    # A failed attempt is logged under another name, even if its retry succeeds.
    expected = ["documents.turned_off", "memory.extract", "memory.extract"]
    assert sorted(task_events(log)) == expected, output
    assert items == 2, output
    if sys.platform != "win32":  # where `terminate` kills the process
        assert process.returncode == 0, output
