"""Use Telegram's real update parsing and dispatcher without any network requests."""

from dataclasses import replace
from itertools import count
from unittest.mock import AsyncMock

from telegram import Update, User
from telegram.ext import ExtBot
from telegram.request import BaseRequest

from lavian.bot.app import build_application
from lavian.bot.container import build_container
from lavian.bot.handlers.chat import ChatHandler
from lavian.identity.types import EmployeeStatus, Principal


class NoNetwork(BaseRequest):
    """Refuse every request. Also much faster to create than an HTTP client."""

    read_timeout = None

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, *args, **kwargs):
        raise AssertionError("a test tried to call Telegram")


class RecordingBot(ExtBot):
    def __init__(self):
        super().__init__("123:test", request=NoNetwork(), get_updates_request=NoNetwork())
        object.__setattr__(self, "messages", AsyncMock())
        object.__setattr__(self, "actions", AsyncMock())
        object.__setattr__(self, "answers", AsyncMock())

    async def initialize(self):
        self._bot_user = User(999, "Test", True, username="lavian_bot")

    async def send_message(self, chat_id, text, **kwargs):
        return await self.messages(chat_id=chat_id, text=text, **kwargs)

    async def send_chat_action(self, chat_id, action, **kwargs):
        return await self.actions(chat_id=chat_id, action=action, **kwargs)

    async def answer_callback_query(self, callback_query_id, **kwargs):
        return await self.answers(callback_query_id=callback_query_id, **kwargs)

    @property
    def texts(self):
        return [c.kwargs["text"] for c in self.messages.await_args_list]


class TelegramHarness:
    def __init__(self, settings, redis, identity, notices=None, *, chat=False):
        """Without ``chat``, text messages end after the gates and never reach the agent."""
        self.container = build_container(settings, redis=redis)
        self.identity = self.container.identity = identity
        self.bot = RecordingBot()
        self.app = build_application(self.container, bot=self.bot)
        if not chat:
            for handler in list(self.app.handlers[0]):
                if isinstance(handler.callback, ChatHandler):
                    self.app.remove_handler(handler)
        self.ids = count(1)
        self.notices = notices

    def update(self, user, text=None, *, kind="text", chat_type="private", update_id=None):
        uid = next(self.ids) if update_id is None else update_id
        msg = {
            "date": 1,
            "message_id": uid,
            "from": user.to_dict(),
            "chat": {"type": chat_type, "id": user.id},
        }
        data = {"update_id": uid, "message": msg}
        file = {"file_id": "id", "file_unique_id": "unique", "width": 1, "height": 1}
        if kind == "callback":
            msg["from"] = {"id": 999, "first_name": "Test", "is_bot": True}
            msg["text"] = "Button"
            data = {
                "update_id": uid,
                "callback_query": {
                    "id": str(uid),
                    "chat_instance": "offline",
                    "message": msg,
                    "from": user.to_dict(),
                    "data": "test",
                },
            }
        elif kind == "text":
            msg["text"] = text
            if text and "/" in text:
                start = text.index("/")
                msg["entities"] = [
                    {"type": "bot_command", "offset": start, "length": len(text[start:].split()[0])}
                ]
        else:
            if text:
                msg["caption"] = text
            if kind == "sticker":
                file.update(type="regular", is_animated=False, is_video=False)
            if kind == "voice":
                file["duration"] = 1
            msg[kind] = [file] if kind == "photo" else file
        return Update.de_json(data, self.bot)

    def message(self, user, content, *, field="message", chat_type="private"):
        """Build a message update from raw content, for kinds that `update` does not know."""
        uid = next(self.ids)
        chat = {"type": chat_type, "id": user.id}
        base = {"date": 1, "message_id": uid, "from": user.to_dict(), "chat": chat}
        return Update.de_json({"update_id": uid, field: base | content}, self.bot)

    async def dispatch(self, user, text=None, **kwargs):
        await self.app.process_update(self.update(user, text, **kwargs))

    async def reply(self, user, name, args):
        """Collect replies separately from proactive messages to other users."""
        replies = []

        async def receive(chat_id, text, **kwargs):
            if chat_id == user.id:
                replies.append(text)
            elif self.notices is not None:
                await self.notices(chat_id, text)

        self.bot.messages.side_effect = receive
        try:
            await self.dispatch(user, f"/{name} {args}".strip())
        finally:
            self.bot.messages.side_effect = None
        return "".join(replies)


def make_user(uid=22, code=None):
    return User(uid, "Test", False, language_code=code)


USER = make_user()
ACTIVE = Principal(7, USER.id, full_name="An", status=EmployeeStatus.ACTIVE)
BLOCKED = replace(ACTIVE, status=EmployeeStatus.BLOCKED)
PENDING = replace(ACTIVE, status=EmployeeStatus.PENDING)
STRANGER = Principal(None, USER.id)
