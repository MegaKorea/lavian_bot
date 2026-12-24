"""The tool with which the model reports a request to forget (AC-14)."""

from lavian.agent.tools.built_in import BUILT_IN_TOOL_NAMES, built_in_tools
from lavian.agent.tools.forget_recent import (
    FORGET_RECENT_MESSAGE,
    FORGET_REQUEST_HANDLED,
    forget_recent_tool,
)
from lavian.agent.tools.reply_language import SET_REPLY_LANGUAGE


def test_ac14_tool_has_no_parameters():
    tool = forget_recent_tool()
    assert (tool.name, bool(tool.description)) == (FORGET_RECENT_MESSAGE, True)
    assert (tool.parameters["type"], tool.parameters["properties"]) == ("object", {})
    assert not tool.parameters.keys() & {"required", "description", "$defs"}


def test_ac14_result_leaves_the_outcome_to_the_system():
    """The memory may have been busy, so the model must not report a success."""
    assert (
        "The system tells the employee the result itself: do not say that anything was forgotten "
        "or deleted, and do not repeat what is to be forgotten."
    ) in FORGET_REQUEST_HANDLED


def test_names_of_all_built_in_tools():
    """The registry and the output guard rely on this list."""
    assert BUILT_IN_TOOL_NAMES == (SET_REPLY_LANGUAGE, FORGET_RECENT_MESSAGE)
    assert [tool.name for tool in built_in_tools()] == list(BUILT_IN_TOOL_NAMES)
