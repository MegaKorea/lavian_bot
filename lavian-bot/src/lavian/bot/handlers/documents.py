"""Administrator file uploads and document report buttons in private chats."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import structlog
from telegram import Bot, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from lavian.bot.commands import BotApplication
from lavian.bot.container import Container
from lavian.bot.document_dialog import Action, Dialog, DialogStore, Step, Upload
from lavian.bot.document_keyboards import (
    dialog_keyboard,
    parse_dialog_callback,
    parse_document_callback,
)
from lavian.bot.document_texts import dialog_text
from lavian.bot.queue_limits import ENQUEUE_TIMEOUT_SECONDS
from lavian.bot.sender import send_text, split_message
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import Permission, PermissionDenied, Principal
from lavian.knowledge.types import (
    MAX_FILE_BYTES,
    DocumentFormat,
    DocumentGone,
    DocumentLimitReached,
    DocumentStatus,
    NewDocument,
    ReplacementPending,
    title_from_file_name,
)

ORDER = 16
log = structlog.get_logger()


@dataclass(frozen=True)
class DocumentRequest:
    actor: Principal
    owner: int
    lang: Lang
    bot: Bot
    chat_id: int
    message_id: int | None

    @classmethod
    def from_update(
        cls, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> "DocumentRequest | None":
        chat, data = update.effective_chat, context.user_data
        if not chat or not data:
            return None
        actor: Principal = data["principal"]
        if actor.employee_id is None:
            return None
        callback = update.callback_query
        target = callback.message.message_id if callback and callback.message else None
        return cls(actor, actor.employee_id, data["lang"], context.bot, chat.id, target)

    async def show(
        self, text: str, keyboard: InlineKeyboardMarkup | None = None, *, edit: bool = True
    ) -> None:
        if edit and self.message_id and len(split_message(text)) == 1:
            try:
                await self.bot.edit_message_text(
                    text,
                    chat_id=self.chat_id,
                    message_id=self.message_id,
                    reply_markup=keyboard,
                    parse_mode=None,
                    disable_web_page_preview=True,
                )
                return
            except BadRequest as exc:
                if "not modified" in exc.message.casefold():
                    return
        await send_text(self.bot, self.chat_id, text, keyboard=keyboard, link_preview=False)


async def acknowledge(update: Update) -> None:
    if update.callback_query:
        try:
            await update.callback_query.answer()
        except TelegramError as exc:
            log.warning("bot.callback_answer_failed", error_type=type(exc).__name__)


class DocumentHandlers:
    def __init__(self, services: Container) -> None:
        self.services = services
        self.store = DialogStore(services.redis, services.settings)
        self.timezone = ZoneInfo(services.settings.timezone)

    async def receive(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        request = DocumentRequest.from_update(update, context)
        if not request or not PermissionPolicy.allows(request.actor, Permission.MANAGE_DOCUMENTS):
            return
        file = update.message.document if update.message else None
        name = file.file_name if file else None
        extension = name.rpartition(".")[2].lower() if name and "." in name else ""
        if not file or not name or extension not in DocumentFormat:
            await request.show(t("documents.reason.wrong_format", request.lang))
            return
        if file.file_size is not None and not 0 <= file.file_size <= MAX_FILE_BYTES:
            await request.show(t("documents.reason.too_large", request.lang))
            return
        title = title_from_file_name(name)
        upload = Upload(
            file_id=file.file_id, file_format=DocumentFormat(extension), size=file.file_size or 0
        )
        matches = await self.services.documents.find_by_title(request.actor, title)
        dialog = Dialog.for_upload(title, upload, matches)
        if dialog is None:
            await request.show(t("documents.waiting", request.lang))
            return
        await self.start(request, dialog)

    async def start(self, request: DocumentRequest, dialog: Dialog) -> None:
        departments = (
            dict(await self.services.identity.list_departments(request.actor))
            if dialog.candidates
            else {}
        )
        token = await self.store.start(request.owner, dialog)
        await self.render(request, dialog, token, departments)

    async def render(
        self, request: DocumentRequest, dialog: Dialog, token: str, departments: Mapping[int, str]
    ) -> None:
        await request.show(
            dialog_text(dialog, departments, request.lang),
            dialog_keyboard(dialog, token, departments, request.lang, self.timezone),
        )

    async def button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await acknowledge(update)
        request = DocumentRequest.from_update(update, context)
        data = update.callback_query.data if update.callback_query else None
        if not request or not isinstance(data, str):
            return
        parsed = parse_dialog_callback(data)
        if not PermissionPolicy.allows(request.actor, Permission.MANAGE_DOCUMENTS):
            return
        try:
            if parsed:
                await self.click(request, *parsed)
            elif retry := parse_document_callback(data):
                await self.retry(request, int(retry[1]))
        except DocumentLimitReached:
            await request.show(
                t(
                    "documents.limit",
                    request.lang,
                    limit=self.services.settings.documents_max_count,
                ),
                edit=False,
            )
        except PermissionDenied:
            if parsed:
                await self.store.cancel(request.owner, parsed[1])

    async def click(self, request: DocumentRequest, action: Action, token: str, value: str) -> None:
        departments = dict(await self.services.identity.list_departments(request.actor))
        dialog = await self.store.click(request.owner, token, action, value, departments)
        if not dialog:
            await request.show(t("documents.expired", request.lang), edit=False)
        elif action == Action.NO:
            await request.show(t("documents.cancelled", request.lang))
        elif action == Action.OK and dialog.step == Step.CONFIRM:
            await self.confirm(request, token, dialog)
        else:
            await self.render(request, dialog, token, departments)

    async def confirm(self, request: DocumentRequest, token: str, dialog: Dialog) -> None:
        if dialog.document_id is not None and dialog.scope:
            try:
                await self.services.documents.set_scope(
                    request.actor, dialog.document_id, dialog.scope
                )
            except DocumentGone:
                await request.show(t("documents.gone", request.lang))
            else:
                await request.show(t("documents.scope_saved", request.lang))
            return
        assert dialog.upload and dialog.scope
        new = NewDocument(
            dialog.title, dialog.upload.file_format, dialog.scope, dialog.upload.file_id
        )
        try:
            document = await self.services.documents.create(
                request.actor, new, replaces=dialog.replaces_id
            )
        except DocumentGone:
            await request.show(t("documents.gone_upload", request.lang))
        except ReplacementPending:
            await request.show(t("documents.pending_upload", request.lang))
        except PermissionDenied:
            raise
        except Exception:
            # Only creation failure is retryable. A failed publish is recovered by sweep.
            await self.store.restore(request.owner, token, dialog)
            raise
        else:
            await self.enqueue(request, document.id)

    async def retry(self, request: DocumentRequest, number: int) -> None:
        if await self.services.documents.retry(request.actor, number):
            await self.enqueue(request, number)
            return
        current = await self.services.documents.get(request.actor, number)
        key = "retry_closed"
        if current and current.status == DocumentStatus.PROCESSING:
            key = "processing"
        elif current and current.status == DocumentStatus.READY:
            key = "already_ready"
        await request.show(t(f"documents.{key}", request.lang))

    async def enqueue(self, request: DocumentRequest, number: int) -> None:
        try:
            async with asyncio.timeout(ENQUEUE_TIMEOUT_SECONDS):
                await self.services.ingestion_queue.enqueue(number)
        except Exception as exc:
            log.warning(
                "documents.enqueue_failed", document_id=number, error_type=type(exc).__name__
            )
        await request.show(t("documents.processing", request.lang))


def register(application: BotApplication, container: Container) -> None:
    if not container.settings.documents_enabled:
        return
    handlers = DocumentHandlers(container)
    media = filters.Document.ALL | filters.PHOTO | filters.VOICE | filters.VIDEO | filters.AUDIO
    application.add_handler(MessageHandler(media & filters.ChatType.PRIVATE, handlers.receive))
    application.add_handler(CallbackQueryHandler(handlers.button, pattern=r"^(doc:|docs:retry:)"))
