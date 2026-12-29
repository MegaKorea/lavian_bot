"""A Telegram server for the worker: it has one file and keeps the messages that it receives."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import parse_qsl

import httpx
import respx

from tests.conftest import FAKE_ENV

TOKEN = FAKE_ENV["TELEGRAM_BOT_TOKEN"]
FILE_ID = "file-id-of-telegram"
NO_PREVIEW = {"is_disabled": True}
SENT = {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}}


class TelegramApi:
    def __init__(self) -> None:
        self.file = b""
        # What `getFile` says, which may be nothing.
        self.file_size: int | None = None
        self.calls: list[str] = []
        self.messages: list[dict[str, object]] = []
        # What happens instead of the answer, by the name of the call.
        self.failures: dict[str, httpx.Response | Exception] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        area, _, name = request.url.path.removeprefix("/").partition(f"bot{TOKEN}/")
        call = "download" if area == "file/" else name
        self.calls.append(call)
        failure = self.failures.get(call)
        if isinstance(failure, Exception):
            raise failure
        if failure is not None:
            return failure
        if call == "download":
            assert name == "documents/file_1.pdf"
            return httpx.Response(200, content=self.file)
        parameters = dict(parse_qsl(request.content.decode()))
        if call == "getFile":
            assert parameters == {"file_id": FILE_ID}
            return ok(
                {
                    "file_id": FILE_ID,
                    "file_unique_id": "u",
                    "file_path": "documents/file_1.pdf",
                    "file_size": self.file_size,
                }
            )
        assert call == "sendMessage"
        self.messages.append(
            {
                "chat_id": int(parameters["chat_id"]),
                "text": parameters["text"],
                "preview": json.loads(parameters.get("link_preview_options", "{}")),
                "buttons": [
                    (button["text"], button["callback_data"])
                    for row in json.loads(parameters.get("reply_markup", "{}")).get(
                        "inline_keyboard", []
                    )
                    for button in row
                ],
            }
        )
        return ok(SENT)


def ok(result: object) -> httpx.Response:
    return httpx.Response(200, json={"ok": True, "result": result})


def refusal(status: int, description: str) -> httpx.Response:
    body = {"ok": False, "error_code": status, "description": description}
    return httpx.Response(status, json=body)


@contextmanager
def telegram_server() -> Iterator[TelegramApi]:
    """Any other host is an error."""
    with respx.mock(assert_all_called=False) as router:
        api = TelegramApi()
        router.route(host="api.telegram.org").mock(side_effect=api)
        yield api
