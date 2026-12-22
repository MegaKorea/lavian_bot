"""The `/lang` command and its buttons: the display language an employee chooses (AC-21)."""

import re

import structlog
from telegram import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes

from lavian.bot.commands import BotApplication, add_command
from lavian.bot.container import Container
from lavian.i18n.translate import t
from lavian.i18n.types import LANG_LABELS, Lang
from lavian.identity.types import PermissionDenied, Principal, Role

# After the basic commands, before the admin ones: this is also the order of `/help`.
ORDER = 15

CALLBACK_PREFIX = "lang:"
SELECTED_MARK = "✓"
_CHOICE = re.compile(rf"{CALLBACK_PREFIX}set:({'|'.join(Lang)})")

log = structlog.get_logger()


def language_keyboard(selected: Lang | None) -> InlineKeyboardMarkup:
    """One button per language; only a language chosen with `/lang` counts as selected."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"{SELECTED_MARK} {label}" if lang == selected else label,
                    callback_data=f"{CALLBACK_PREFIX}set:{lang.value}",
                )
            ]
            for lang, label in LANG_LABELS.items()
        ]
    )


def parse_choice(data: object) -> Lang | None:
    match = _CHOICE.fullmatch(data) if isinstance(data, str) else None
    return Lang(match[1]) if match else None


async def _confirm(query: CallbackQuery, context: ContextTypes.DEFAULT_TYPE, lang: Lang) -> None:
    """Replace the language picker by the confirmation."""
    message = query.message
    if message is None:
        return
    text = t("lang.set", lang)
    try:
        await context.bot.edit_message_text(
            text, chat_id=message.chat.id, message_id=message.message_id
        )
    except BadRequest as exc:
        # A second tap on the same button finds the confirmation already there.
        if "not modified" in exc.message.casefold():
            return
        # The picker was deleted or can no longer be edited, but the choice is saved.
        await context.bot.send_message(message.chat.id, text)


async def _answer(query: CallbackQuery) -> None:
    try:
        await query.answer()
    except TelegramError as exc:
        # Only stops the button's spinner, and fails when the tap is too old.
        log.warning("bot.callback_answer_failed", error_type=type(exc).__name__)


def register(application: BotApplication, container: Container) -> None:
    async def show_choices(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, data = update.message, context.user_data
        if message is None or data is None:
            return
        await context.bot.send_message(
            message.chat_id,
            t("lang.prompt", data["lang"]),
            reply_markup=language_keyboard(data["principal"].preferred_language),
        )

    async def choose(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query, data = update.callback_query, context.user_data
        if query is None or data is None:
            return
        try:
            if lang := parse_choice(query.data):
                principal: Principal = data["principal"]
                await container.identity.set_preferred_language(principal, lang)
                # An error message later in this update must use the new language as well.
                data["lang"] = lang
                log.info("user.lang_set", employee_id=principal.employee_id, lang=lang.value)
                await _confirm(query, context, lang)
        except PermissionDenied:
            # Blocked since the gates read the profile: only acknowledge, as the gates do.
            log.info(
                "update.rejected",
                reason="inactive_callback",
                update_type="callback",
                employee_id=data["principal"].employee_id,
            )
        finally:
            await _answer(query)

    add_command(
        application, container.registry, "lang", show_choices, "cmd.lang.desc", Role.EMPLOYEE
    )
    # Also matches malformed data, to stop its spinner; `parse_choice` is the strict check.
    application.add_handler(CallbackQueryHandler(choose, pattern=f"^{CALLBACK_PREFIX}"))
