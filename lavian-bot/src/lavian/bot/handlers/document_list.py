"""The employee list uses only visible labels. Administrative actions recheck access."""

from collections.abc import Mapping
from typing import Final
from zoneinfo import ZoneInfo

from telegram import Message, Update
from telegram.constants import MessageLimit
from telegram.ext import CallbackQueryHandler, ContextTypes

from lavian.agent.citations import label_text
from lavian.bot.commands import BotApplication, add_command
from lavian.bot.container import Container
from lavian.bot.document_dialog import Dialog
from lavian.bot.document_keyboards import (
    DocumentAction,
    detail_keyboard,
    list_keyboard,
    parse_document_callback,
)
from lavian.bot.document_texts import scope_text
from lavian.bot.handlers.documents import DocumentHandlers, DocumentRequest, acknowledge
from lavian.bot.sender import split_message
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import Permission, Role
from lavian.knowledge.access import document_labels
from lavian.knowledge.types import Document, ReplacementChanged

ORDER = 16
ADMIN_PAGE: Final = 10
EMPLOYEE_PAGE: Final = 20
SHORT_DEPARTMENT_UNITS: Final = 32


def describe(
    doc: Document, departments: Mapping[int, str], lang: Lang, timezone: ZoneInfo, *, brief: bool
) -> str:
    count = len(doc.scope.department_ids)
    scope = (
        t("documents.departments_count", lang, count=count)
        if brief and count > 1
        else scope_text(doc.scope, departments, lang)
    )
    parts = [
        f"#{doc.id}",
        doc.title,
        scope,
        str(doc.uploaded_at.astimezone(timezone).date()),
        t(f"documents.status_{doc.status}", lang),
    ]
    if doc.replaces_id:
        parts.append(t("documents.replaces", lang, number=doc.replaces_id))
    if brief and count == 1:
        # Keep all ten buttons on one message, even for names with surrogate pairs.
        budget = MessageLimit.MAX_TEXT_LENGTH // ADMIN_PAGE - 1
        if len(split_message(" · ".join(parts), budget)) > 1:
            parts[2] = split_message(scope, SHORT_DEPARTMENT_UNITS)[0] + "…"
    return " · ".join(parts)


def delete_question(doc: Document, lang: Lang) -> str:
    text = t("documents.ask_delete", lang, number=doc.id, title=doc.title)
    if doc.replacement_pending:
        text += "\n" + t("documents.also_delete", lang)
    return text


class DocumentList:
    def __init__(self, services: Container) -> None:
        self.services = services
        self.dialogs = DocumentHandlers(services)
        self.timezone = ZoneInfo(services.settings.timezone)

    async def handle(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        request = DocumentRequest.from_update(update, context)
        if not request:
            return
        admin = PermissionPolicy.allows(request.actor, Permission.MANAGE_DOCUMENTS)
        callback = update.callback_query
        if not callback:
            await self.page(request, admin, 1)
            return
        await acknowledge(update)
        if not isinstance(callback.data, str):
            return
        parsed = parse_document_callback(callback.data)
        if not parsed:
            return
        action, argument = parsed
        number = int(argument)
        if action == DocumentAction.PAGE:
            await self.page(request, admin, number)
        elif admin:
            original = callback.message.text if isinstance(callback.message, Message) else None
            await self.detail(request, action, number, original)

    async def page(self, request: DocumentRequest, admin: bool, page: int) -> None:
        lang = request.lang
        ids = []
        if admin:
            docs, total = await self.services.documents.list_all(
                request.actor, offset=(page - 1) * ADMIN_PAGE, limit=ADMIN_PAGE
            )
            pages = (total + ADMIN_PAGE - 1) // ADMIN_PAGE
            if not docs and total and page > 1:
                await self.page(request, True, 1)
                return
            departments = dict(await self.services.identity.list_departments(request.actor))
            lines = [describe(doc, departments, lang, self.timezone, brief=True) for doc in docs]
            ids = [doc.id for doc in docs]
        else:
            visible = await self.services.document_access.visible(request.owner)
            labels = document_labels(visible, self.timezone)
            # Supplementary characters can use two Telegram units per code point.
            groups: list[list[str]] = [[]]
            for doc in reversed(visible):
                line = label_text(labels[doc.id], lang)
                if (
                    len(groups[-1]) == EMPLOYEE_PAGE
                    or len(split_message("\n".join([*groups[-1], line]))) > 1
                ):
                    groups.append([])
                groups[-1].append(line)
            pages = len(groups)
            page = min(page, pages)
            lines = groups[page - 1]
        text = "\n".join(lines) or t("documents.empty", lang)
        await request.show(text, list_keyboard(ids, page, pages, lang))

    async def detail(
        self, request: DocumentRequest, action: DocumentAction, number: int, original: str | None
    ) -> None:
        lang = request.lang
        doc = await self.services.documents.get(request.actor, number)
        if not doc:
            await request.show(t("documents.gone", lang))
        elif action == DocumentAction.SCOPE:
            await self.dialogs.start(request, Dialog.for_change(doc))
        elif action in (DocumentAction.DELETE, DocumentAction.CONFIRM_DELETE):
            question = delete_question(doc, lang)
            # Ask again if the replacement appeared since the prompt or the button was forged.
            if action == DocumentAction.CONFIRM_DELETE and original == question:
                await self.delete(request, doc)
            else:
                await request.show(question, detail_keyboard(doc, lang, deleting=True))
        elif action == DocumentAction.OPEN:
            departments = dict(await self.services.identity.list_departments(request.actor))
            await request.show(
                describe(doc, departments, lang, self.timezone, brief=False),
                detail_keyboard(doc, lang),
            )

    async def delete(self, request: DocumentRequest, doc: Document) -> None:
        try:
            result = await self.services.documents.delete(
                request.actor, doc.id, expected_pending=doc.replacement_pending
            )
        except ReplacementChanged:
            await self.detail(request, DocumentAction.DELETE, doc.id, None)
            return
        if not result:
            await request.show(t("documents.gone", request.lang))
            return
        lines = [t("documents.deleted", request.lang)]
        if result.replacement_deleted:
            lines.append(t("documents.also_deleted", request.lang))
        lines.append(t("documents.remove_message", request.lang))
        await request.show("\n".join(lines))


def register(application: BotApplication, container: Container) -> None:
    if not container.settings.documents_enabled:
        return
    handler = DocumentList(container)
    add_command(
        application, container.registry, "docs", handler.handle, "cmd.docs.desc", Role.EMPLOYEE
    )
    application.add_handler(
        CallbackQueryHandler(handler.handle, pattern=r"^docs:(page|open|scope|del|delok):")
    )
