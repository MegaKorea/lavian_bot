from telegram import Update
from telegram.ext import ContextTypes

from lavian.bot.sender import send_text
from lavian.i18n.translate import t

MSG_NOT_APPROVED = "not_approved"
MSG_BLOCKED = "blocked"
MSG_RATE_LIMITED = "rate_limited"
MSG_UNSUPPORTED = "unsupported"
MSG_TOO_LONG = "too_long"
MSG_AI_BUSY = "ai_busy"
MSG_BUSY_PREVIOUS = "busy_previous"
MSG_DONT_REMEMBER_ACK = "dont_remember_ack"
MSG_DONT_REMEMBER_RETRY = "dont_remember_retry"
MSG_NEW_DONE = "new.done"


async def reply_fixed(
    update: Update, context: ContextTypes.DEFAULT_TYPE, key: str, **params: object
) -> None:
    chat = update.effective_chat
    if chat is None or context.user_data is None:
        return
    await send_text(context.bot, chat.id, t(key, context.user_data["lang"], **params))
