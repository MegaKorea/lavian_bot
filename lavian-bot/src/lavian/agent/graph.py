"""The agent's LangGraph graph (ADR-005).

``load_context -> call_model -> (run_tools <-> call_model) -> guard_output``. There is no
checkpointer: the conversation is stored only in Redis (ADR-003).
"""

from collections.abc import Awaitable, Callable, Iterable
from contextlib import suppress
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
from lavian.agent.tools.built_in import built_in_tools
from lavian.agent.tools.forget_recent import FORGET_RECENT_MESSAGE, FORGET_REQUEST_HANDLED
from lavian.agent.tools.registry import ToolRegistry
from lavian.agent.tools.reply_language import (
    REPLY_LANGUAGE_SET,
    SET_REPLY_LANGUAGE,
    read_language,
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

# Forgets the recent turns at the employee's request and returns the session without them. Called
# again in the same run, it only returns the session.
type ForgetRecent = Callable[[], Awaitable[Session]]


class AgentInput(TypedDict):
    """What one run starts from. ``session`` already holds the current message."""

    principal: Principal
    chat: ChatContext
    session: Session
    user_text: str
    lang: LanguageContext
    forget_recent: ForgetRecent
    injection_suspected: bool


class AgentState(AgentInput):
    # Every message up to the current one, which is the last.
    prompt: list[ChatMessage]
    # The answers of the model in this run and the results of its tool calls.
    exchange: list[ChatMessage]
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
    *earlier, answer = state["exchange"]
    if answer.tool_calls and state["tool_rounds"] < MAX_TOOL_ROUNDS:
        return "run_tools"
    # The first request to forget must not be lost (AC-14), so it gets a round of its own.
    if _asks_to_forget(answer) and not any(map(_asks_to_forget, earlier)):
        return "run_tools"
    return "guard_output"


def _asks_to_forget(message: ChatMessage) -> bool:
    return any(call.name == FORGET_RECENT_MESSAGE for call in message.tool_calls)


def _log_rejected(
    principal: Principal, reason: Literal["not_available", "invalid_arguments"]
) -> None:
    """Log neither the name nor the arguments of the call: they may quote the conversation."""
    log.warning("agent.tool_rejected", employee_id=principal.employee_id, reason=reason)


def _sent_back(call: ToolCall) -> ToolCall:
    """Return the call for the next request; some providers accept only a JSON object in it.

    A request to forget has no arguments. Those that a model invents are dropped, because they may
    quote what is to be forgotten.
    """
    if call.name != FORGET_RECENT_MESSAGE:
        with suppress(ValidationError):
            _JSON_OBJECT.validate_json(call.arguments)
            return call
    return replace(call, arguments="{}")


def _after_forgetting(message: ChatMessage) -> ChatMessage:
    """Keep tool pairs, but drop model text and arguments that may quote the forgotten turn."""
    if message.role != "assistant":
        return message
    calls = tuple(replace(call, arguments="{}") for call in message.tool_calls)
    return replace(message, content="", tool_calls=calls)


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
        return {
            "prompt": await self._build_prompt(state, state["session"], state["lang"]),
            "exchange": [],
            "tool_rounds": 0,
            "requested_language": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

    async def _build_prompt(
        self, state: AgentState, session: Session, lang: LanguageContext
    ) -> list[ChatMessage]:
        """Read the memories and return every message up to the current one."""
        principal, user_text = state["principal"], state["user_text"]
        owner_id = principal.employee_id
        if owner_id is None or not PermissionPolicy.allows(principal, Permission.CHAT):
            raise PermissionDenied
        memories = await self._memory.relevant_for(owner_id, user_text, self._memory_limit)
        return build_messages(
            principal, session, user_text, memories, lang, state["injection_suspected"]
        )

    async def call_model(self, state: AgentState) -> dict[str, Any]:
        registered = self._tools.tools_for(state["principal"])
        result = await self._gateway.complete(
            [*state["prompt"], *state["exchange"]],
            purpose="chat",
            tools=[*built_in_tools(), *(spec.schema() for spec in registered)],
        )
        answer = ChatMessage(role="assistant", content=result.text, tool_calls=result.tool_calls)
        return {
            "exchange": [*state["exchange"], answer],
            "prompt_tokens": state["prompt_tokens"] + result.prompt_tokens,
            "completion_tokens": state["completion_tokens"] + result.completion_tokens,
        }

    async def run_tools(self, state: AgentState) -> dict[str, Any]:
        """Answer every tool call of the last message, as providers require.

        The next model call finds a chosen reply language in the system prompt. After a request to
        forget it sees nothing of what was forgotten: the prompt is built again, and what the
        model wrote so far is dropped.
        """
        principal, lang = state["principal"], state["lang"]
        *earlier, asked = state["exchange"]
        forget = _asks_to_forget(asked)
        # Before the other calls: if one of them fails, the request must not be lost.
        session = await state["forget_recent"]() if forget else state["session"]
        results, language = await self._answer_calls(principal, asked.tool_calls)
        requested = language or state["requested_language"]
        if requested is not None:
            lang = replace(lang, session=requested)

        sent_back = replace(asked, tool_calls=tuple(map(_sent_back, asked.tool_calls)))
        exchange = [*earlier, sent_back, *results]
        if forget:
            prompt = await self._build_prompt(state, session, lang)
            exchange = list(map(_after_forgetting, exchange))
        else:
            system = build_system_message(principal, lang, state["injection_suspected"])
            prompt = [system, *state["prompt"][1:]]
        return {
            "session": session,
            "lang": lang,
            "prompt": prompt,
            "exchange": exchange,
            "tool_rounds": state["tool_rounds"] + 1,
            "requested_language": requested,
        }

    async def _answer_calls(
        self, principal: Principal, calls: Iterable[ToolCall]
    ) -> tuple[list[ChatMessage], Lang | None]:
        """Return the result of each call and the last valid choice of a reply language."""
        results: list[ChatMessage] = []
        language: Lang | None = None
        for call in calls:
            if call.name == FORGET_RECENT_MESSAGE:
                content = FORGET_REQUEST_HANDLED
            elif call.name != SET_REPLY_LANGUAGE:
                content = await self._run_tool(principal, call)
            elif chosen := read_language(call.arguments):
                language, content = chosen, REPLY_LANGUAGE_SET
            else:
                _log_rejected(principal, "invalid_arguments")
                content = TOOL_INVALID_ARGUMENTS
            results.append(ChatMessage(role="tool", content=content, tool_call_id=call.id))
        return results, language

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
        answer = state["exchange"][-1]
        # At the round limit a repeated forget call can still carry private text.
        if _asks_to_forget(answer):
            return {"reply": "", "guarded": False}
        reply, guarded = guard_output(answer.content, state["user_text"], state["lang"])
        return {"reply": reply, "guarded": guarded}
