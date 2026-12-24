"""The tools that the graph runs itself, which are therefore not in the registry (ADR-005)."""

from typing import Final

from lavian.agent.tools.forget_recent import forget_recent_tool
from lavian.agent.tools.reply_language import reply_language_tool
from lavian.llm.types import ToolSchema


def built_in_tools() -> list[ToolSchema]:
    """Return the tools that every employee's model is offered."""
    return [reply_language_tool(), forget_recent_tool()]


# No registered tool may have one of these names, and no reply may contain one.
BUILT_IN_TOOL_NAMES: Final = tuple(tool.name for tool in built_in_tools())
