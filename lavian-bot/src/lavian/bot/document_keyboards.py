"""Inline buttons for company documents, and the callback data that they send.

The data comes back from the client, so it proves nothing: rights are checked by the handler.
"""

import re
from enum import StrEnum
from typing import Final

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from lavian.i18n.translate import t
from lavian.i18n.types import Lang


class DocumentAction(StrEnum):
    RETRY = "docs:retry"


_DOCUMENT_ID = r":([1-9][0-9]{0,18})"
_ARGUMENTS: Final = {DocumentAction.RETRY: _DOCUMENT_ID}
_PATTERNS: Final = {
    action: re.compile(action.value + argument) for action, argument in _ARGUMENTS.items()
}


def parse_document_callback(data: str) -> tuple[DocumentAction, str] | None:
    """Return the action and its argument; None if malformed."""
    for action, pattern in _PATTERNS.items():
        if match := pattern.fullmatch(data):
            return action, match[1]
    return None


def retry_keyboard(document_id: int, lang: Lang) -> InlineKeyboardMarkup:
    """The button under the report of a failure that is not the fault of the file."""
    return InlineKeyboardMarkup.from_button(
        InlineKeyboardButton(
            t("documents.btn_retry", lang), callback_data=f"{DocumentAction.RETRY}:{document_id}"
        )
    )
