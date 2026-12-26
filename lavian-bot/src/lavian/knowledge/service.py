"""What administrators do with company documents.

Every method reads the rights of `actor` from the database, in its own transaction. It does so
after the last lock that it takes, because an administrator may be demoted or blocked while it
waits for one. `PermissionDenied` means that nothing was written.
"""

from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.core import clock
from lavian.core.config import Settings
from lavian.db.engine import session_scope
from lavian.db.models import Document as DocumentRow
from lavian.identity.repository import active_admin
from lavian.identity.types import PermissionDenied, Principal, Role
from lavian.knowledge import repository as repo
from lavian.knowledge.types import (
    RETRY_PERIOD,
    Deletion,
    Document,
    DocumentGone,
    DocumentLimitReached,
    DocumentScope,
    DocumentStatus,
    NewDocument,
    RejectReason,
    ReplacementPending,
    Scope,
)

log = structlog.get_logger()


async def _require_admin(session: AsyncSession, actor: Principal) -> int:
    """Return the employee ID of `actor`."""
    if actor.employee_id is None or not await active_admin(session, actor):
        raise PermissionDenied
    return actor.employee_id


def _can_retry(row: DocumentRow) -> bool:
    last_attempt = row.claimed_at or row.created_at
    return (
        row.status == DocumentStatus.FAILED
        and row.failure == RejectReason.SYSTEM
        and clock.now() - last_attempt <= RETRY_PERIOD
    )


def _to_document(row: DocumentRow, has_replacement: bool) -> Document:
    return Document(
        id=row.id,
        title=row.title,
        file_format=row.file_format,
        scope=Scope(row.scope, tuple(row.department_ids), tuple(Role(role) for role in row.roles)),
        status=row.status,
        failure=RejectReason(row.failure) if row.failure else None,
        can_retry=_can_retry(row),
        replaces_id=row.replaces_id,
        replacement_pending=has_replacement,
        uploaded_at=row.created_at,
    )


def _set_scope(row: DocumentRow, scope: Scope) -> None:
    # The database refuses these too, but its error quotes the whole row, with the title.
    if (
        bool(scope.department_ids) != (scope.kind == DocumentScope.DEPARTMENTS)
        or bool(scope.roles) != (scope.kind == DocumentScope.ROLES)
        or Role.ADMIN in scope.roles
    ):
        raise ValueError("invalid document scope")
    row.scope = scope.kind
    row.department_ids = list(scope.department_ids)
    row.roles = [role.value for role in scope.roles]


def _logger(actor: Principal, row: DocumentRow) -> Any:
    return log.bind(
        actor_employee_id=actor.employee_id,
        document_id=row.id,
        scope=row.scope.value,
        file_format=row.file_format.value,
    )


class DocumentService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessions = sessions
        self._max_count = settings.documents_max_count

    async def get(self, actor: Principal, document_id: int) -> Document | None:
        """Return the document, whatever its status."""
        async with self._sessions() as session:
            await _require_admin(session, actor)
            found = await repo.read_document(session, document_id)
            return _to_document(*found) if found else None

    async def find_by_title(self, actor: Principal, title: str) -> list[Document]:
        """Return the documents with this name in any status, newest first.

        `title` comes from `title_from_file_name`. Upper and lower case are the same (B9).
        """
        async with self._sessions() as session:
            await _require_admin(session, actor)
            return [_to_document(*found) for found in await repo.read_by_title(session, title)]

    async def list_all(
        self, actor: Principal, *, offset: int, limit: int
    ) -> tuple[list[Document], int]:
        """Return one page of documents in any status, newest first, and the number of all."""
        async with self._sessions() as session:
            await _require_admin(session, actor)
            page, total = await repo.read_page(session, offset, limit)
            return [_to_document(*found) for found in page], total

    async def create(
        self, actor: Principal, new: NewDocument, *, replaces: int | None = None
    ) -> Document:
        """Store a document that is still to be processed; the caller sends it to the queue.

        The document `replaces` stays in use until the new one is ready. A failed replacement
        that it already has is deleted.

        Raises `DocumentLimitReached`, but not for a replacement, which adds no document.
        Raises `DocumentGone` or `ReplacementPending` if `replaces` can no longer be replaced.
        """
        previous = None
        async with session_scope(self._sessions) as session:
            if replaces is None:
                employee_id = await self._require_admin_and_room(session, actor)
            else:
                old, previous = await repo.lock_with_replacement(session, replaces)
                employee_id = await _require_admin(session, actor)
                # A document in use replaces nothing, so replacements never form a chain.
                if old is None or old.status != DocumentStatus.READY:
                    raise DocumentGone
                if previous is not None:
                    if previous.status != DocumentStatus.FAILED:
                        raise ReplacementPending
                    await repo.delete_document(session, previous.id)
            row = DocumentRow(
                title=new.title,
                file_format=new.file_format,
                status=DocumentStatus.PROCESSING,
                replaces_id=replaces,
                telegram_file_id=new.telegram_file_id,
                responsible_id=employee_id,
            )
            _set_scope(row, new.scope)
            session.add(row)
        if previous is not None:
            _logger(actor, previous).info("documents.deleted")
        _logger(actor, row).info("documents.uploaded", replaced_document_id=replaces)
        return _to_document(row, has_replacement=False)

    async def set_scope(self, actor: Principal, document_id: int, scope: Scope) -> Document:
        """Change who may read the document, and also who may read its replacement.

        Raises `DocumentGone`.
        """
        async with session_scope(self._sessions) as session:
            document, replacement = await repo.lock_with_replacement(session, document_id)
            await _require_admin(session, actor)
            if document is None:
                raise DocumentGone
            _set_scope(document, scope)
            if replacement is not None:
                _set_scope(replacement, scope)
        for row in filter(None, (document, replacement)):
            _logger(actor, row).info("documents.scope_changed")
        return _to_document(document, has_replacement=replacement is not None)

    async def delete(self, actor: Principal, document_id: int) -> Deletion | None:
        """Delete the document, its passages and its replacement.

        None if it is not there any more: somebody deleted it, or it has just been replaced.
        """
        async with session_scope(self._sessions) as session:
            document, replacement = await repo.lock_with_replacement(session, document_id)
            await _require_admin(session, actor)
            if document is None:
                return None
            await repo.delete_document(session, document_id)
        for row in filter(None, (document, replacement)):
            _logger(actor, row).info("documents.deleted")
        return Deletion(replacement_deleted=replacement is not None)

    async def retry(self, actor: Principal, document_id: int) -> bool:
        """Let a document be processed again; the caller sends it to the queue.

        `actor` becomes responsible for it and receives the report. False if the document is
        gone, or did not fail because of the system within the last `RETRY_PERIOD`. That is
        also the case when somebody else has just retried it: `get` tells these cases apart.

        Raises `DocumentLimitReached`, and the document stays failed.
        """
        async with session_scope(self._sessions) as session:
            row = await repo.lock_document(session, document_id)
            if row is None or not _can_retry(row):
                await _require_admin(session, actor)
                return False
            if row.replaces_id is None:
                employee_id = await self._require_admin_and_room(session, actor)
            else:
                employee_id = await _require_admin(session, actor)
            row.status = DocumentStatus.PROCESSING
            row.failure = None
            # The worker takes only documents without this mark.
            row.claimed_at = None
            row.responsible_id = employee_id
        _logger(actor, row).info("documents.retried")
        return True

    async def _require_admin_and_room(self, session: AsyncSession, actor: Principal) -> int:
        """Return the employee ID of `actor`, who may add one more document."""
        # This may wait, so it comes before the rights.
        count = await repo.lock_count(session)
        employee_id = await _require_admin(session, actor)
        if count >= self._max_count:
            raise DocumentLimitReached
        return employee_id
