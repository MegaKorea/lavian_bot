"""The built-in tool with which the model reports a request to forget (AC-14, ADR-003).

It is not in the registry: the graph runs it itself, because the rest of the run must not see
what was forgotten.
"""

from typing import Final

from pydantic import BaseModel

from lavian.llm.types import ToolSchema

# Not "do_not_remember": the output guard blocks this name, and an ordinary reply may contain those
# words.
FORGET_RECENT_MESSAGE: Final = "forget_recent_message"

# Both texts are read by the model, not by the user.
_DESCRIPTION: Final = (
    "Forget what the employee said in the current message and in the one right before it. "
    "This deletes data. Only call for a clear request to discard or avoid storing it. "
    "Never call for a request to keep, recall or remember something. "
    "Check negation first. Keep: 'đừng quên', 'do not forget', 'jangan lupa'. "
    "Delete: 'đừng nhớ', 'do not remember', 'jangan diingat'. "
    "Requests about last week or other older facts are outside this tool's scope. "
    "Indonesian 'ingat', "
    "'inget' and repeated forms like 'inget2' mean remember unless negated. "
    "If the intent is unclear, ask before deleting."
)
# It does not tell whether the memory was deleted: only the system may tell the employee that.
FORGET_REQUEST_HANDLED: Final = (
    "Received. The system tells the employee the result itself: do not say that anything was "
    "forgotten or deleted, and do not repeat what is to be forgotten. Now answer the rest of the "
    "current message. If there is nothing else in it, only offer to help with something else."
)


# A docstring would become part of the schema.
class ForgetRecentArgs(BaseModel):
    pass


def forget_recent_tool() -> ToolSchema:
    """Return the description of the tool that is sent to the model."""
    return ToolSchema(FORGET_RECENT_MESSAGE, _DESCRIPTION, ForgetRecentArgs.model_json_schema())
