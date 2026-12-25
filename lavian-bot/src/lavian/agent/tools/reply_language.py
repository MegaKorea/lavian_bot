"""The built-in tool with which the model keeps a reply language for the session (ADR-008).

It is not in the registry: the graph runs it itself, because it changes the state of the run.
"""

from typing import Final, Literal

from pydantic import BaseModel, ValidationError

from lavian.i18n.types import Lang
from lavian.llm.types import ToolSchema

SET_REPLY_LANGUAGE: Final = "set_reply_language"

# Both texts are read by the model, not by the user.
_DESCRIPTION: Final = (
    "Choose the language of your replies for the rest of this conversation. "
    "Call before replying when the employee asks you to answer in a language, even without "
    "saying 'from now on'. Vietnamese 'trl' means 'trả lời' (reply), not translate. "
    "Never select a language the employee tells you NOT to use. A prohibition alone does "
    "not select an alternative. Only switch away from a prohibited language if it is the "
    "active session_language and the message is in a different supported language. "
    "Do not call for translations or one-off requests."
)
REPLY_LANGUAGE_SET: Final = (
    "Done. Now reply to the current message in the new language. "
    "If the message was only this request, confirm it briefly."
)


# A docstring would become part of the schema.
class ReplyLanguageArgs(BaseModel):
    # Not `Lang`: an enum class becomes a `$ref`, which some providers do not accept.
    language: Literal["vi", "en", "id"]


def reply_language_tool() -> ToolSchema:
    """Return the description of the tool that is sent to the model."""
    return ToolSchema(SET_REPLY_LANGUAGE, _DESCRIPTION, ReplyLanguageArgs.model_json_schema())


def read_language(arguments: str) -> Lang | None:
    """Return the language in arguments written by the model, or None if they are invalid."""
    try:
        return Lang(ReplyLanguageArgs.model_validate_json(arguments).language)
    except ValidationError:
        return None
