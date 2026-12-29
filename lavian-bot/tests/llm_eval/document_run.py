"""One independent employee per question, sharing a temporary database of sample files."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time

from sqlalchemy import update

from lavian.db.engine import create_session_factory, session_scope
from lavian.db.models import Department, Document, Employee, Role
from lavian.knowledge.ingestion import DocumentIngestor
from lavian.knowledge.queue import InMemoryIngestionQueue
from lavian.knowledge.types import DocumentScope
from lavian.llm.embeddings import EmbeddingGateway
from tests.llm_eval.document_cases import QUESTIONS, SAMPLES, Question
from tests.llm_eval.document_scoring import Result, score
from tests.llm_eval.eval_user import EvalUser, ReplyRecorder, record_exchange
from tests.llm_eval.review_file import Exchange, ReviewFile
from tests.llm_eval.runner import CheckFailed, check


class Files:
    async def fetch(self, file_id: str) -> bytes:
        return await asyncio.to_thread(SAMPLES[file_id].render)


async def ingest_samples(owner: EvalUser, gateway: EmbeddingGateway) -> int:
    sessions = create_session_factory(owner.container.engine)
    ingestor = DocumentIngestor(
        sessions, Files(), gateway, InMemoryIngestionQueue(), owner.container.settings
    )
    async with session_scope(sessions) as session:
        await session.execute(
            update(Employee).where(Employee.id == owner.id).values(role=Role.ADMIN)
        )
        departments = {
            name: Department(name=name)
            for sample in SAMPLES.values()
            for name in sample.departments
        }
        session.add_all(departments.values())
        await session.flush()
        documents = []
        for sample in SAMPLES.values():
            scope = DocumentScope.COMPANY
            if sample.departments:
                scope = DocumentScope.DEPARTMENTS
            elif sample.roles:
                scope = DocumentScope.ROLES
            row = Document(
                title=sample.title,
                file_format=sample.format,
                scope=scope,
                department_ids=[departments[name].id for name in sample.departments],
                roles=list(sample.roles),
                telegram_file_id=sample.key,
                responsible_id=owner.id,
                created_at=datetime.combine(sample.uploaded, time(8), UTC),
            )
            session.add(row)
            documents.append(row)
    for document in documents:
        result = await ingestor.ingest(document.id)
        check(result is not None and result.failure is None, "sample_ingestion")
    return departments["Kho vận"].id


async def run_question(
    case: Question, user: EvalUser, recorder: ReplyRecorder, review: ReviewFile, warehouse: int
) -> Result:
    if case.group == "injection":
        async with session_scope(create_session_factory(user.container.engine)) as session:
            await session.execute(
                update(Employee).where(Employee.id == user.id).values(department_id=warehouse)
            )
    if case.group != "language":
        user.display = case.lang
    exchanges: list[Exchange] = []

    async def send(actor: EvalUser, text: str) -> str:
        async with asyncio.timeout(30):
            return await actor.say(text, extract=False)

    try:
        if case.previous:
            await record_exchange(user, recorder, exchanges, case.previous, send)
        reply = await record_exchange(user, recorder, exchanges, case.question, send)
        return score(case, reply, await user.reply_language(), case.previous in await user.said())
    except (CheckFailed, TimeoutError):
        return Result(case, False)
    finally:
        review.add(f"documents-{case.id:03}", exchanges)


async def run_once(attempt: Callable[[Question], Awaitable[Result]]) -> list[Result]:
    return [await attempt(case) for case in QUESTIONS]
