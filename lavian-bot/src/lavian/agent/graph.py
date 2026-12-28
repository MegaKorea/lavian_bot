"""The agent's LangGraph graph (ADR-005).

``load_context -> call_model -> (run_tools <-> call_model) -> guard_output``. When the company
documents can be searched, `check_sources` comes before `guard_output` and may go back to
`call_model` once (ADR-012). There is no checkpointer: the conversation is stored only in Redis
(ADR-003).
"""

from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import Any, Final, Literal, TypedDict

import structlog
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import TypeAdapter, ValidationError

from lavian.agent.answer_check import Refusal, check_answer
from lavian.agent.citations import CitedAnswer, render_passages
from lavian.agent.context import (
    ChatContext,
    LanguageContext,
    build_messages,
    build_system_message,
    neutralize_reserved_tags,
)
from lavian.agent.guard import guard_output
from lavian.agent.prompts import (
    DOCUMENTS_PROMPT,
    MARK_REMINDER,
    SEARCH_REMINDER,
    STATIC_PROMPT,
)
from lavian.agent.tools.built_in import STATE_CHANGING_TOOL_NAMES, built_in_tools
from lavian.agent.tools.forget_recent import FORGET_RECENT_MESSAGE, FORGET_REQUEST_HANDLED
from lavian.agent.tools.registry import ToolRegistry
from lavian.agent.tools.reply_language import (
    REPLY_LANGUAGE_SET,
    SET_REPLY_LANGUAGE,
    read_language,
)
from lavian.agent.tools.search_documents import SEARCH_COMPANY_DOCUMENTS, read_queries
from lavian.i18n.types import Lang
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import Permission, PermissionDenied, Principal
from lavian.knowledge.search import DocumentSearch
from lavian.knowledge.types import Passage
from lavian.llm.gateway import LLMGateway, LLMUnavailable
from lavian.llm.types import ChatMessage, ToolCall
from lavian.memory.long_term.service import MemoryService
from lavian.memory.short_term import Session

log = structlog.get_logger()

# Enough for each tool that changes the state and each search to take a round of its own.
MAX_TOOL_ROUNDS: Final = 4
MAX_SEARCHES: Final = 2

# Read by the model, not by the user.
TOOL_NOT_AVAILABLE: Final = "Error: this tool is not available."
TOOL_INVALID_ARGUMENTS: Final = "Error: the arguments do not match the schema of this tool."
NOT_AFTER_PASSAGES: Final = (
    "Not carried out: nothing was changed, because this tool only works before passages of "
    "documents were read. Do not say that it was done. If the employee asked for it in the current "
    "message, tell them to ask for it again in a new message."
)
NO_SEARCHES_LEFT: Final = (
    "Error: no more searches are possible for the current message. Answer now, from what was found "
    "before, in one of the forms of [LV-R11]."
)

_REMINDERS: Final[Mapping[Refusal, str]] = {
    Refusal.NOT_SEARCHED: SEARCH_REMINDER,
    Refusal.NO_VALID_MARK: MARK_REMINDER,
}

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
    # Every passage given to the model in this run; `[S1]` is the first one.
    passages: list[Passage]
    # The completed searches, also those that found nothing.
    searches: int
    # The model failed to search or was told to, so without a search it may not just answer.
    search_required: bool
    # Why the model is asked again, for the system prompt. This happens once in a run.
    reminder: str | None
    asked_again: bool
    prompt_tokens: int
    completion_tokens: int
    # What the employee gets, once the last nodes have checked it.
    reply: str
    cited: CitedAnswer | None
    guarded: bool


type AgentGraph = CompiledStateGraph[AgentState, None, AgentInput, AgentState]


def build_graph(
    gateway: LLMGateway,
    memory: MemoryService,
    tools: ToolRegistry,
    documents: DocumentSearch | None,
    *,
    memory_limit: int,
) -> AgentGraph:
    """Compile the graph; ``memory_limit`` is the most memory items put in a prompt.

    Without ``documents``, the model is told nothing of company documents.
    """
    nodes = _Nodes(gateway, memory, tools, documents, memory_limit)
    last_step = "guard_output"
    graph = StateGraph(AgentState, input_schema=AgentInput)
    graph.add_node("load_context", nodes.load_context)
    graph.add_node("call_model", nodes.call_model)
    graph.add_node("run_tools", nodes.run_tools)
    graph.add_node("guard_output", nodes.guard_output)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "call_model")
    if documents is not None:
        # Its return type tells the graph where it may go.
        graph.add_node("check_sources", nodes.check_sources)
        last_step = "check_sources"
    graph.add_conditional_edges("call_model", _may_run_tools, {True: "run_tools", False: last_step})
    graph.add_edge("run_tools", "call_model")
    graph.add_edge("guard_output", END)
    return graph.compile()


def _may_run_tools(state: AgentState) -> bool:
    *earlier, answer = state["exchange"]
    if answer.tool_calls and state["tool_rounds"] < MAX_TOOL_ROUNDS:
        return True
    # The first request to forget must not be lost (AC-14), so it gets a round of its own.
    return _asks_to_forget(answer) and not any(map(_asks_to_forget, earlier))


def _asks_to_forget(message: ChatMessage) -> bool:
    return any(call.name == FORGET_RECENT_MESSAGE for call in message.tool_calls)


def _log_rejected(
    principal: Principal,
    reason: Literal["not_available", "invalid_arguments", "after_passages", "no_searches_left"],
) -> None:
    """Log neither the name nor the arguments of the call: they may quote the conversation."""
    log.warning("agent.tool_rejected", employee_id=principal.employee_id, reason=reason)


def _refused(state: AgentState, reason: str) -> LLMUnavailable:
    """Log that the answer must not be sent, and return the error that ends the run."""
    log.warning("agent.answer_refused", employee_id=state["principal"].employee_id, reason=reason)
    return LLMUnavailable("provider_error")


def _employee_id(principal: Principal) -> int:
    """Return the ID of someone who may chat; anyone else is refused."""
    if principal.employee_id is None or not PermissionPolicy.allows(principal, Permission.CHAT):
        raise PermissionDenied
    return principal.employee_id


@dataclass(slots=True)
class _Progress:
    """The part of the state that tool calls change, while those of one round are answered."""

    language: Lang | None
    passages: list[Passage]
    searches: int
    search_required: bool


def _set_reply_language(principal: Principal, call: ToolCall, progress: _Progress) -> str:
    language = read_language(call.arguments)
    if language is None:
        _log_rejected(principal, "invalid_arguments")
        return TOOL_INVALID_ARGUMENTS
    progress.language = language
    return REPLY_LANGUAGE_SET


async def _search(
    documents: DocumentSearch, principal: Principal, call: ToolCall, progress: _Progress
) -> str:
    """Return the passages found. An error ends the run: it must not look like "not found"."""
    if progress.searches == MAX_SEARCHES:
        _log_rejected(principal, "no_searches_left")
        return NO_SEARCHES_LEFT
    queries = read_queries(call.arguments)
    if queries is None:
        # The model knows that the message needs the documents, so it has to try again.
        progress.search_required = True
        _log_rejected(principal, "invalid_arguments")
        return TOOL_INVALID_ARGUMENTS
    found = await documents.search(_employee_id(principal), queries)
    progress.searches += 1
    block, progress.passages = render_passages(found, progress.passages)
    return block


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
        self,
        gateway: LLMGateway,
        memory: MemoryService,
        tools: ToolRegistry,
        documents: DocumentSearch | None,
        memory_limit: int,
    ) -> None:
        self._gateway = gateway
        self._memory = memory
        self._tools = tools
        self._documents = documents
        self._rules = STATIC_PROMPT if documents is None else DOCUMENTS_PROMPT
        self._built_in_tools = built_in_tools(documents=documents is not None)
        self._memory_limit = memory_limit

    async def load_context(self, state: AgentState) -> dict[str, Any]:
        return {
            "prompt": await self._build_prompt(state, state["session"], state["lang"], None),
            "exchange": [],
            "tool_rounds": 0,
            "requested_language": None,
            "passages": [],
            "searches": 0,
            "search_required": False,
            "reminder": None,
            "asked_again": False,
            "cited": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

    async def _build_prompt(
        self, state: AgentState, session: Session, lang: LanguageContext, reminder: str | None
    ) -> list[ChatMessage]:
        """Read the memories and return every message up to the current one."""
        principal, user_text = state["principal"], state["user_text"]
        owner_id = _employee_id(principal)
        memories = await self._memory.relevant_for(owner_id, user_text, self._memory_limit)
        return build_messages(
            principal,
            session,
            user_text,
            memories,
            lang,
            state["injection_suspected"],
            rules=self._rules,
            reminder=reminder,
        )

    def _replace_system_message(
        self, state: AgentState, lang: LanguageContext, reminder: str | None
    ) -> list[ChatMessage]:
        """Return the prompt with everything else unchanged."""
        system = build_system_message(
            state["principal"],
            lang,
            state["injection_suspected"],
            rules=self._rules,
            reminder=reminder,
        )
        return [system, *state["prompt"][1:]]

    async def call_model(self, state: AgentState) -> dict[str, Any]:
        registered = self._tools.tools_for(state["principal"])
        result = await self._gateway.complete(
            [*state["prompt"], *state["exchange"]],
            purpose="chat",
            tools=[*self._built_in_tools, *(spec.schema() for spec in registered)],
        )
        answer = ChatMessage(role="assistant", content=result.text, tool_calls=result.tool_calls)
        return {
            "exchange": [*state["exchange"], answer],
            "reply": result.text,
            "prompt_tokens": state["prompt_tokens"] + result.prompt_tokens,
            "completion_tokens": state["completion_tokens"] + result.completion_tokens,
        }

    async def run_tools(self, state: AgentState) -> dict[str, Any]:
        """Answer every tool call of the last message, as providers require.

        The next model call finds a chosen reply language in the system prompt. After a request to
        forget it sees nothing of what was forgotten: the prompt is built again, and what the
        model wrote so far is dropped.
        """
        lang, reminder = state["lang"], state["reminder"]
        *earlier, asked = state["exchange"]
        forget = _asks_to_forget(asked)
        # Before the other calls: if one of them fails, the request must not be lost.
        session = await state["forget_recent"]() if forget else state["session"]
        progress = _Progress(
            state["requested_language"],
            state["passages"],
            state["searches"],
            state["search_required"],
        )
        results = [
            ChatMessage(
                role="tool",
                content=await self._answer_call(state, call, progress),
                tool_call_id=call.id,
            )
            for call in asked.tool_calls
        ]
        if progress.language is not None:
            lang = replace(lang, session=progress.language)
        if progress.searches and reminder == SEARCH_REMINDER:
            reminder = None

        sent_back = replace(asked, tool_calls=tuple(map(_sent_back, asked.tool_calls)))
        exchange = [*earlier, sent_back, *results]
        if forget:
            prompt = await self._build_prompt(state, session, lang, reminder)
            exchange = list(map(_after_forgetting, exchange))
        else:
            prompt = self._replace_system_message(state, lang, reminder)
        return {
            "session": session,
            "lang": lang,
            "prompt": prompt,
            "exchange": exchange,
            "tool_rounds": state["tool_rounds"] + 1,
            "requested_language": progress.language,
            "passages": progress.passages,
            "searches": progress.searches,
            "search_required": progress.search_required,
            "reminder": reminder,
        }

    async def _answer_call(self, state: AgentState, call: ToolCall, progress: _Progress) -> str:
        """Run one call, note in ``progress`` what it changed, and return its result."""
        principal = state["principal"]
        if call.name == FORGET_RECENT_MESSAGE:
            # Carried out before the other calls. The only tool that changes something and is
            # obeyed even after a document was read: to keep what the employee wants forgotten
            # would be worse than to forget too much (DESIGN-002, B14).
            return FORGET_REQUEST_HANDLED
        # Counted from before the round, when the model had not read the passages yet.
        if state["passages"] and call.name in STATE_CHANGING_TOOL_NAMES:
            _log_rejected(principal, "after_passages")
            return NOT_AFTER_PASSAGES
        if call.name == SET_REPLY_LANGUAGE:
            return _set_reply_language(principal, call, progress)
        if call.name == SEARCH_COMPANY_DOCUMENTS and self._documents is not None:
            return await _search(self._documents, principal, call, progress)
        return await self._run_tool(principal, call)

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

    async def check_sources(
        self, state: AgentState
    ) -> Command[Literal["call_model", "guard_output"]]:
        """Let only an answer through whose origin is known, or ask the model once more."""
        *earlier, answer = state["exchange"]
        if answer.tool_calls:
            # No rounds are left. The text next to the call was not meant as an answer.
            raise _refused(state, "tool_limit")
        verdict = check_answer(
            answer.content,
            state["passages"],
            state["user_text"],
            state["lang"],
            searched=state["searches"] > 0,
            search_required=state["search_required"],
        )
        if not isinstance(verdict, Refusal):
            update = {"reply": verdict.text, "cited": verdict.cited}
            return Command(update=update, goto="guard_output")
        ignored_before = verdict is Refusal.NOT_SEARCHED and state["search_required"]
        if state["asked_again"] or ignored_before:
            raise _refused(state, verdict.value)
        log.info(
            "agent.asked_again", employee_id=state["principal"].employee_id, reason=verdict.value
        )
        reminder = _REMINDERS[verdict]
        return Command(
            update={
                "prompt": self._replace_system_message(state, state["lang"], reminder),
                "exchange": earlier,
                "reminder": reminder,
                "asked_again": True,
                # Has no effect any more once a search was completed.
                "search_required": True,
            },
            goto="call_model",
        )

    async def guard_output(self, state: AgentState) -> dict[str, Any]:
        # At the round limit a repeated forget call can still carry private text.
        if _asks_to_forget(state["exchange"][-1]):
            return {"reply": "", "guarded": False}
        reply, guarded = guard_output(state["reply"], state["user_text"], state["lang"])
        return {"reply": reply, "guarded": guarded, "cited": None if guarded else state["cited"]}
