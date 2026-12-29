"""Short-lived, per-file dialogs. The handler checks administrator rights on every click."""

import secrets
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from redis.asyncio import Redis

from lavian.bot.document_keyboards import Action as Action
from lavian.core.config import Settings
from lavian.identity.types import Role
from lavian.knowledge.types import Document, DocumentFormat, DocumentScope, DocumentStatus, Scope

PAGE_SIZE: Final = 10
MAX_REPLACEMENTS: Final = 5
ROLES: Final = (Role.EMPLOYEE, Role.MANAGER, Role.DIRECTOR)


class Step(StrEnum):
    SAME_NAME = "same_name"
    SCOPE = "scope"
    PICK = "pick"
    CONFIRM = "confirm"


class Upload(BaseModel):
    model_config = ConfigDict(frozen=True)
    file_id: str = Field(repr=False, min_length=1)
    file_format: DocumentFormat
    size: int = Field(ge=0)


class Dialog(BaseModel):
    model_config = ConfigDict(frozen=True)
    title: str = Field(repr=False, min_length=1)
    upload: Upload | None = None
    document_id: PositiveInt | None = None
    candidates: tuple[Document, ...] = Field(default=(), repr=False)
    replaces_id: int | None = None
    step: Step = Step.SCOPE
    scope: Scope | None = None
    page: int = 1

    @classmethod
    def for_upload(cls, title: str, upload: Upload, matches: Sequence[Document]) -> "Dialog | None":
        """Use newest-first matches from find_by_title. Processing blocks even adding a copy."""
        if any(doc.status == DocumentStatus.PROCESSING for doc in matches):
            return None
        ready = tuple(doc for doc in matches if doc.status == DocumentStatus.READY)
        return cls(
            title=title,
            upload=upload,
            candidates=ready[:MAX_REPLACEMENTS],
            step=Step.SAME_NAME if ready else Step.SCOPE,
        )

    @classmethod
    def for_change(cls, document: Document) -> "Dialog":
        return cls(title=document.title, document_id=document.id)

    def advance(
        self, action: Action, value: str, departments: Mapping[int, str]
    ) -> "Dialog | None":
        """None closes the dialog. Out-of-step buttons leave the current question in place."""
        if action == Action.NO or (action == Action.OK and self.step == Step.CONFIRM):
            return None
        if self.step == Step.SAME_NAME:
            if action == Action.ADD:
                return self.model_copy(update=dict(step=Step.SCOPE, candidates=()))
            if action == Action.REPLACE:
                for doc in self.candidates:
                    if value == str(doc.id):
                        return self.model_copy(
                            update=dict(step=Step.SCOPE, candidates=(), replaces_id=doc.id)
                        )
        if self.step == Step.SCOPE and action == Action.SCOPE and value in DocumentScope:
            kind = DocumentScope(value)
            step = Step.CONFIRM if kind == DocumentScope.COMPANY else Step.PICK
            return self.model_copy(update=dict(step=step, scope=Scope(kind)))
        if self.step == Step.PICK and self.scope:
            return self._pick(self.scope, action, value, departments)
        return self

    def _pick(
        self, scope: Scope, action: Action, value: str, departments: Mapping[int, str]
    ) -> "Dialog":
        if action == Action.DONE and (scope.roles or scope.department_ids):
            return self.model_copy(update=dict(step=Step.CONFIRM))
        if scope.kind == DocumentScope.DEPARTMENTS:
            if (
                action == Action.PAGE
                and value.isdecimal()
                and 0 <= (int(value) - 1) * PAGE_SIZE < len(departments)
            ):
                return self.model_copy(update=dict(page=int(value)))
            if action == Action.PICK and value.isdecimal() and int(value) in departments:
                ids = set(scope.department_ids) ^ {int(value)}
                return self.model_copy(update=dict(scope=Scope(scope.kind, tuple(sorted(ids)))))
        elif action == Action.PICK and value in ROLES:
            roles = set(scope.roles) ^ {Role(value)}
            return self.model_copy(update=dict(scope=Scope(scope.kind, roles=tuple(sorted(roles)))))
        return self


# Compare the exact snapshot so concurrent callbacks cannot overwrite or consume a later step.
_COMMIT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
if ARGV[2] == '' then
    redis.call('DEL', KEYS[1])
else
    redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
end
return 1
"""


class DialogStore:
    def __init__(self, redis: Redis, settings: Settings) -> None:
        self._redis = redis
        self._ttl = settings.document_dialog_timeout_seconds
        self._commit = redis.register_script(_COMMIT)

    async def start(self, employee_id: int, dialog: Dialog) -> str:
        while True:
            token = secrets.token_hex(8)
            if await self.restore(employee_id, token, dialog):
                return token

    async def restore(self, employee_id: int, token: str, dialog: Dialog) -> bool:
        """Also used after a failed create so the same confirmation button works again."""
        return bool(
            await self._redis.set(
                f"doc:{employee_id}:{token}", dialog.model_dump_json(), ex=self._ttl, nx=True
            )
        )

    async def cancel(self, employee_id: int, token: str) -> None:
        await self._redis.delete(f"doc:{employee_id}:{token}")

    async def click(
        self,
        employee_id: int,
        token: str,
        action: Action,
        value: str,
        departments: Mapping[int, str],
    ) -> Dialog | None:
        """Return the next question, or the consumed snapshot on OK/NO. None means stale."""
        key = f"doc:{employee_id}:{token}"
        raw = await self._redis.get(key)
        if not raw:
            return None
        current = Dialog.model_validate_json(raw)
        updated = current.advance(action, value, departments)
        payload = updated.model_dump_json() if updated else ""
        if not await self._commit(keys=[key], args=[raw, payload, self._ttl]):
            return None
        return updated or current
