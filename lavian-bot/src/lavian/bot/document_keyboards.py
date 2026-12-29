"""Inline buttons for company documents, and the callback data that they send.

The data comes back from the client, so it proves nothing: rights are checked by the handler.
"""

import re
from collections.abc import Mapping, Sequence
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
    from lavian.knowledge.types import Document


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
    PAGE = "docs:page"
    OPEN = "docs:open"
    SCOPE = "docs:scope"
    DELETE = "docs:del"
    CONFIRM_DELETE = "docs:delok"


_DOCUMENT_ID = r":([1-9][0-9]{0,18})"
_ARGUMENTS: Final = {
    action: r":([1-9][0-9]{0,3})" if action == DocumentAction.PAGE else _DOCUMENT_ID
    for action in DocumentAction
}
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


def list_keyboard(
    ids: Sequence[int], page: int, pages: int, lang: Lang
) -> InlineKeyboardMarkup | None:
    buttons = [
        InlineKeyboardButton(f"#{number}", callback_data=f"{DocumentAction.OPEN}:{number}")
        for number in ids
    ]
    rows = [buttons[i : i + 5] for i in range(0, len(buttons), 5)]
    nav = [
        InlineKeyboardButton(t(key, lang), callback_data=f"{DocumentAction.PAGE}:{number}")
        for key, number in (("memory.btn_prev", page - 1), ("memory.btn_next", page + 1))
        if 1 <= number <= pages
    ]
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(rows) if rows else None


def detail_keyboard(
    document: "Document", lang: Lang, *, deleting: bool = False
) -> InlineKeyboardMarkup:
    def button(key: str, action: DocumentAction) -> InlineKeyboardButton:
        return InlineKeyboardButton(t(key, lang), callback_data=f"{action}:{document.id}")

    if deleting:
        return InlineKeyboardMarkup(
            [
                [
                    button("memory.btn_delete", DocumentAction.CONFIRM_DELETE),
                    button("documents.btn_cancel", DocumentAction.OPEN),
                ]
            ]
        )
    rows = [
        [
            button("documents.btn_scope", DocumentAction.SCOPE),
            button("memory.btn_delete", DocumentAction.DELETE),
        ]
    ]
    if document.can_retry:
        rows.append([button("documents.btn_retry", DocumentAction.RETRY)])
    rows.append(
        [
            InlineKeyboardButton(
                t("documents.btn_back", lang), callback_data=f"{DocumentAction.PAGE}:1"
            )
        ]
    )
    return InlineKeyboardMarkup(rows)
