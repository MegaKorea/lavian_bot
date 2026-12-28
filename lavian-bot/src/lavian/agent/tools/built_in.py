"""The tools that the graph runs itself, which are therefore not in the registry (ADR-005)."""

from typing import Final

from lavian.agent.tools.forget_recent import forget_recent_tool
from lavian.agent.tools.reply_language import reply_language_tool
from lavian.agent.tools.search_documents import SEARCH_COMPANY_DOCUMENTS, search_documents_tool
from lavian.llm.types import ToolSchema


def built_in_tools(*, documents: bool = False) -> list[ToolSchema]:
    """Return the tools that every employee's model is offered.

    With ``documents``, these include the search in the company documents.
    """
    tools = [reply_language_tool(), forget_recent_tool()]
    return [*tools, search_documents_tool()] if documents else tools


# Those that are always offered.
BUILT_IN_TOOL_NAMES: Final = tuple(tool.name for tool in built_in_tools())
# No registered tool may have one of these names, and no reply may contain one.
RESERVED_TOOL_NAMES: Final = tuple(tool.name for tool in built_in_tools(documents=True))
# Whatever only reads has to be left out here by name. Any other tool counts as changing the state,
# so the model cannot be talked into calling it by a document it has read (AC-18).
STATE_CHANGING_TOOL_NAMES: Final = tuple(
    name for name in RESERVED_TOOL_NAMES if name != SEARCH_COMPANY_DOCUMENTS
)
