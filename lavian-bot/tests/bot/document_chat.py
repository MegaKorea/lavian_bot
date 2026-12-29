"""Drive real Telegram gates and document handlers without a network."""

from dataclasses import replace
from unittest.mock import AsyncMock

from telegram import Update

from lavian.identity.service import IdentityService
from lavian.identity.types import Role
from lavian.knowledge.queue import InMemoryIngestionQueue
from lavian.knowledge.service import DocumentService
from tests.bot.fakes import ACTIVE, USER, TelegramHarness

ADMIN = replace(ACTIVE, role=Role.ADMIN)


class UploadChat(TelegramHarness):
    def __init__(self, settings, redis):
        identity = AsyncMock(spec=IdentityService)
        identity.get_principal.return_value = ADMIN
        identity.list_departments.return_value = [(3, "Finance")]
        super().__init__(
            settings.model_copy(update={"embedding_model": "fake/embedding"}), redis, identity
        )
        self.container.documents = AsyncMock(spec=DocumentService)
        self.container.documents.find_by_title.return_value = []
        self.container.documents.create.return_value.id = 12
        self.container.ingestion_queue = InMemoryIngestionQueue()
        self.user = USER

        async def edit(text, **kwargs):
            await self.bot.messages(text=text, **kwargs)

        object.__setattr__(self.bot, "edit_message_text", edit)

    async def upload(self, name="Guide.PDF", size=100):
        msg = self.message(
            self.user,
            {
                "caption": "company",
                "document": {
                    "file_name": name,
                    "file_id": "private-file",
                    "file_unique_id": "unique",
                    "file_size": size,
                },
            },
        )
        await self.app.process_update(msg)

    def button(self, action):
        markup = self.bot.messages.await_args.kwargs["reply_markup"]
        return next(
            b.callback_data
            for row in markup.inline_keyboard
            for b in row
            if b.callback_data.startswith("doc:" + action + ":")
        )

    async def press(self, data):
        raw = self.update(self.user, kind="callback").to_dict()
        raw["callback_query"]["data"] = data
        if self.bot.texts:
            raw["callback_query"]["message"]["text"] = self.bot.texts[-1]
        await self.app.process_update(Update.de_json(raw, self.bot))

    async def confirm_button(self):
        await self.upload()
        await self.press(self.button("scope"))
        return self.button("ok")
