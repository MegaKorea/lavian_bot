"""Inline keyboards of `/memory` and `/forget`, and the callback data that their buttons send.

The data comes back from the client, so it proves nothing: ownership is checked by the handler.
"""

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Final

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from lavian.i18n.translate import t
from lavian.i18n.types import Lang

DELETE_BUTTONS_PER_ROW: Final = 3


class MemoryAction(StrEnum):
    DELETE = "mem:del"
    PAGE = "mem:page"
    DELETE_ALL = "mem:all"
    CONFIRM = "fg:yes"
    CANCEL = "fg:no"


_NONCE = r":([0-9a-f]{32})"
_ARGUMENTS: Final = {
    MemoryAction.DELETE: r":([1-9][0-9]{0,18})",
    MemoryAction.PAGE: r":([1-9][0-9]{0,3})",
    MemoryAction.DELETE_ALL: r"()",
    MemoryAction.CONFIRM: _NONCE,
    MemoryAction.CANCEL: _NONCE,
}
_PATTERNS: Final = {
    action: re.compile(action.value + argument) for action, argument in _ARGUMENTS.items()
}


def parse_callback(data: str) -> tuple[MemoryAction, str] | None:
    """Return the action and its argument (empty if it has none); None if malformed."""
    for action, pattern in _PATTERNS.items():
        if match := pattern.fullmatch(data):
            return action, match[1]
    return None


def memory_keyboard(
    item_ids: Sequence[int], first_number: int, page: int, pages: int, lang: Lang
) -> InlineKeyboardMarkup:
    """Buttons for one page of items, which the message numbers from ``first_number``."""
    delete = [
        InlineKeyboardButton(
            f"{t('memory.btn_delete', lang)} {number}",
            callback_data=f"{MemoryAction.DELETE}:{item_id}",
        )
        for number, item_id in enumerate(item_ids, first_number)
    ]
    rows = [
        delete[start : start + DELETE_BUTTONS_PER_ROW]
        for start in range(0, len(delete), DELETE_BUTTONS_PER_ROW)
    ]
    navigation = [
        InlineKeyboardButton(t(label, lang), callback_data=f"{MemoryAction.PAGE}:{target}")
        for label, target in (("memory.btn_prev", page - 1), ("memory.btn_next", page + 1))
        if 1 <= target <= pages
    ]
    if navigation:
        rows.append(navigation)
    rows.append(
        [
            InlineKeyboardButton(
                t("memory.btn_delete_all", lang), callback_data=MemoryAction.DELETE_ALL.value
            )
        ]
    )
    return InlineKeyboardMarkup(rows)


def forget_keyboard(nonce: str, lang: Lang) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(t(label, lang), callback_data=f"{action}:{nonce}")
                for label, action in (
                    ("forget.btn_yes", MemoryAction.CONFIRM),
                    ("forget.btn_no", MemoryAction.CANCEL),
                )
            ]
        ]
    )
