"""Inline buttons for company documents, and the callback data that they send.

The data comes back from the client, so it proves nothing: rights are checked by the handler.
"""

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import TYPE_CHECKING, Final
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from lavian.bot.document_texts import scope_text
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.knowledge.types import DocumentScope

if TYPE_CHECKING:
    from lavian.bot.document_dialog import Dialog


class Action(StrEnum):
    ADD = "add"
    REPLACE = "replace"
    SCOPE = "scope"
    PICK = "pick"
    PAGE = "page"
    DONE = "done"
    OK = "ok"
    NO = "no"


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


_DIALOG_ARGS: Final = {
    Action.REPLACE: _DOCUMENT_ID,
    Action.SCOPE: r":(company|departments|roles)",
    Action.PICK: r":([1-9][0-9]{0,18}|employee|manager|director)",
    Action.PAGE: _DOCUMENT_ID,
}
_DIALOG_PATTERNS: Final = {
    action: re.compile(rf"doc:{action}:([0-9a-f]{{16}})" + _DIALOG_ARGS.get(action, ""))
    for action in Action
}


def parse_dialog_callback(data: str) -> tuple[Action, str, str] | None:
    for action, pattern in _DIALOG_PATTERNS.items():
        if match := pattern.fullmatch(data):
            return action, match[1], match[2] if action in _DIALOG_ARGS else ""
    return None


def dialog_keyboard(
    dialog: "Dialog", token: str, departments: Mapping[int, str], lang: Lang, timezone: ZoneInfo
) -> InlineKeyboardMarkup:
    # Worker reports need only retry_keyboard, never dialog state or Redis.
    from lavian.bot.document_dialog import PAGE_SIZE, ROLES, Step

    def button(label: str, action: Action, value: str = "") -> InlineKeyboardButton:
        suffix = f":{value}" if value else ""
        return InlineKeyboardButton(label, callback_data=f"doc:{action}:{token}{suffix}")

    rows: list[list[InlineKeyboardButton]] = []
    if dialog.step == Step.SAME_NAME:
        for doc in dialog.candidates:
            label = t(
                "documents.btn_replace",
                lang,
                number=doc.id,
                day=doc.uploaded_at.astimezone(timezone).date(),
                scope=scope_text(doc.scope, departments, lang),
            )
            rows.append([button(label, Action.REPLACE, str(doc.id))])
        rows.append([button(t("documents.btn_add", lang), Action.ADD)])
    elif dialog.step == Step.SCOPE:
        for kind in DocumentScope:
            rows.append([button(t(f"documents.scope_{kind}", lang), Action.SCOPE, kind)])
    elif dialog.step == Step.PICK:
        assert dialog.scope
        scope = dialog.scope
        start = (dialog.page - 1) * PAGE_SIZE
        options: list[tuple[str, str, bool]]
        if scope.kind == DocumentScope.ROLES:
            options = [
                (role, t(f"documents.role_{role}", lang), role in scope.roles) for role in ROLES
            ]
        else:
            options = [
                (str(key), name, key in scope.department_ids)
                for key, name in list(departments.items())[start : start + PAGE_SIZE]
            ]
        for value, name, selected in options:
            rows.append([button(("✓ " if selected else "") + name, Action.PICK, value)])
        if scope.kind == DocumentScope.DEPARTMENTS:
            nav = [
                button(t(key, lang), Action.PAGE, str(page))
                for key, page in (
                    ("memory.btn_prev", dialog.page - 1),
                    ("memory.btn_next", dialog.page + 1),
                )
                if 0 <= (page - 1) * PAGE_SIZE < len(departments)
            ]
            if nav:
                rows.append(nav)
        rows.append([button(t("documents.btn_done", lang), Action.DONE)])
    else:
        key = "btn_save" if dialog.document_id else "btn_upload"
        rows.append([button(t(f"documents.{key}", lang), Action.OK)])
    rows.append([button(t("documents.btn_cancel", lang), Action.NO)])
    return InlineKeyboardMarkup(rows)
