"""The agent's LangGraph graph (ADR-005).

``load_context -> call_model -> (run_tools <-> call_model) -> guard_output``. There is no
checkpointer: the conversation is stored only in Redis (ADR-003).
"""

from dataclasses import replace
from typing import Any, Final, Literal, TypedDict

import structlog
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import TypeAdapter, ValidationError

from lavian.agent.context import (
    ChatContext,
    LanguageContext,
    build_messages,
    build_system_message,
    neutralize_reserved_tags,
)
from lavian.agent.guard import guard_output
from lavian.agent.tools.registry import ToolRegistry
from lavian.agent.tools.reply_language import (
    REPLY_LANGUAGE_SET,
    SET_REPLY_LANGUAGE,
    read_language,
    reply_language_tool,
)
from lavian.i18n.types import Lang
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import Permission, PermissionDenied, Principal
from lavian.llm.gateway import LLMGateway
from lavian.llm.types import ChatMessage, ToolCall
from lavian.memory.long_term.service import MemoryService
from lavian.memory.short_term import Session

log = structlog.get_logger()

MAX_TOOL_ROUNDS: Final = 4

# Read by the model, not by the user.
TOOL_NOT_AVAILABLE: Final = "Error: this tool is not available."
TOOL_INVALID_ARGUMENTS: Final = "Error: the arguments do not match the schema of this tool."

_JSON_OBJECT: Final = TypeAdapter(dict[str, object])


class AgentInput(TypedDict):
    """What one run starts from. ``session`` already holds the current message."""

    principal: Principal
    chat: ChatContext
    session: Session
    user_text: str
    lang: LanguageContext
    injection_suspected: bool


class AgentState(AgentInput):
    messages: list[ChatMessage]
    tool_rounds: int
    # Chosen by the model in this run; ``lang.session`` then has the same value.
    requested_language: Lang | None
    prompt_tokens: int
    completion_tokens: int
    reply: str
    guarded: bool


type AgentGraph = CompiledStateGraph[AgentState, None, AgentInput, AgentState]


def build_graph(
    gateway: LLMGateway, memory: MemoryService, tools: ToolRegistry, *, memory_limit: int
) -> AgentGraph:
    """Compile the graph; ``memory_limit`` is the most memory items put in a prompt."""
    nodes = _Nodes(gateway, memory, tools, memory_limit)
    graph = StateGraph(AgentState, input_schema=AgentInput)
    graph.add_node("load_context", nodes.load_context)
    graph.add_node("call_model", nodes.call_model)
    graph.add_node("run_tools", nodes.run_tools)
    graph.add_node("guard_output", nodes.guard_output)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "call_model")
    graph.add_conditional_edges("call_model", _after_model)
    graph.add_edge("run_tools", "call_model")
    graph.add_edge("guard_output", END)
    return graph.compile()


def _after_model(state: AgentState) -> Literal["run_tools", "guard_output"]:
    if state["messages"][-1].tool_calls and state["tool_rounds"] < MAX_TOOL_ROUNDS:
        return "run_tools"
    return "guard_output"


def _log_rejected(
    principal: Principal, reason: Literal["not_available", "invalid_arguments"]
) -> None:
    """Log neither the name nor the arguments of the call: they may quote the conversation."""
    log.warning("agent.tool_rejected", employee_id=principal.employee_id, reason=reason)


def _sent_back(call: ToolCall) -> ToolCall:
    """Return the call for the next request; some providers accept only a JSON object in it."""
    try:
        _JSON_OBJECT.validate_json(call.arguments)
    except ValidationError:
        return replace(call, arguments="{}")
    return call


class _Nodes:
    """The steps of the graph. Each returns the part of the state that it changes."""

    def __init__(
        self, gateway: LLMGateway, memory: MemoryService, tools: ToolRegistry, memory_limit: int
    ) -> None:
        self._gateway = gateway
        self._memory = memory
        self._tools = tools
        self._memory_limit = memory_limit

    async def load_context(self, state: AgentState) -> dict[str, Any]:
        principal = state["principal"]
        owner_id = principal.employee_id
        if owner_id is None or not PermissionPolicy.allows(principal, Permission.CHAT):
            raise PermissionDenied
        memories = await self._memory.relevant_for(owner_id, state["user_text"], self._memory_limit)
        messages = build_messages(
            principal,
            state["session"],
            state["user_text"],
            memories,
            state["lang"],
            state["injection_suspected"],
        )
        return {
            "messages": messages,
            "tool_rounds": 0,
            "requested_language": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

    async def call_model(self, state: AgentState) -> dict[str, Any]:
        registered = self._tools.tools_for(state["principal"])
        tools = [reply_language_tool(), *(spec.schema() for spec in registered)]
        result = await self._gateway.complete(state["messages"], purpose="chat", tools=tools)
        answer = ChatMessage(role="assistant", content=result.text, tool_calls=result.tool_calls)
        return {
            "messages": [*state["messages"], answer],
            "prompt_tokens": state["prompt_tokens"] + result.prompt_tokens,
            "completion_tokens": state["completion_tokens"] + result.completion_tokens,
        }

    async def run_tools(self, state: AgentState) -> dict[str, Any]:
        """Answer every tool call of the last message, as providers require.

        The last valid choice of a reply language wins. The next model call is told about it in
        the system prompt.
        """
        principal, lang = state["principal"], state["lang"]
        requested = state["requested_language"]
        *messages, asked = state["messages"]
        messages.append(replace(asked, tool_calls=tuple(map(_sent_back, asked.tool_calls))))
        for call in asked.tool_calls:
            if call.name != SET_REPLY_LANGUAGE:
                content = await self._run_tool(principal, call)
            elif language := read_language(call.arguments):
                requested, content = language, REPLY_LANGUAGE_SET
            else:
                _log_rejected(principal, "invalid_arguments")
                content = TOOL_INVALID_ARGUMENTS
            messages.append(ChatMessage(role="tool", content=content, tool_call_id=call.id))
        if requested is not None:
            lang = replace(lang, session=requested)
            messages[0] = build_system_message(principal, lang, state["injection_suspected"])
        return {
            "messages": messages,
            "tool_rounds": state["tool_rounds"] + 1,
            "lang": lang,
            "requested_language": requested,
        }

    async def _run_tool(self, principal: Principal, call: ToolCall) -> str:
        """Run one call. The name and the arguments come from the model and are not trusted.

        An error raised by the handler ends the run.
        """
        spec = self._tools.find_for(principal, call.name)
        if spec is None:
            _log_rejected(principal, "not_available")
            return TOOL_NOT_AVAILABLE
        try:
            # Some models send an empty string for a tool without parameters.
            args = spec.args_schema.model_validate_json(call.arguments or "{}")
        except ValidationError:
            _log_rejected(principal, "invalid_arguments")
            return TOOL_INVALID_ARGUMENTS
        return neutralize_reserved_tags(await spec.handler(principal, args))

    async def guard_output(self, state: AgentState) -> dict[str, Any]:
        reply, guarded = guard_output(
            state["messages"][-1].content, state["user_text"], state["lang"]
        )
        return {"reply": reply, "guarded": guarded}
