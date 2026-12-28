"""Entry point of the agent for the rest of the application."""

from collections.abc import Iterable
from dataclasses import dataclass, field

import structlog
from langsmith import tracing_context

from lavian.agent.citations import CitedAnswer
from lavian.agent.context import ChatContext, LanguageContext
from lavian.agent.graph import AgentInput, ForgetRecent, build_graph
from lavian.agent.tools.registry import ToolRegistry
from lavian.core.config import Settings
from lavian.i18n.types import Lang
from lavian.identity.types import Principal
from lavian.knowledge.search import DocumentSearch
from lavian.knowledge.types import Passage
from lavian.llm.gateway import LLMGateway, LLMUnavailable
from lavian.memory.long_term.service import MemoryService
from lavian.memory.short_term import Session

log = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Tokens of all model calls of one run."""

    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True, slots=True)
class AgentReply:
    """The answer; ``guarded`` tells that it replaces a reply that leaked internals.

    Send ``display_text`` and then the lines in ``sources``. Everything else gets ``text``, which
    has no numbers of sources: the model would imitate them in later answers.

    ``requested_language`` is the reply language that the model chose in this run at the
    employee's request. The caller must store it for the session.

    ``document_ids`` are the company documents that the answer may contain something of: all whose
    passages the model was given, cited or not, and those of the earlier turns it saw. The caller
    must store them with the answer, and must not extract memories from an answer that has any.
    """

    text: str = field(repr=False)
    guarded: bool
    usage: TokenUsage
    requested_language: Lang | None = None
    # None for an answer without sources.
    cited: CitedAnswer | None = None
    document_ids: tuple[int, ...] = ()
    # Completed searches in the company documents.
    searches: int = 0

    @property
    def display_text(self) -> str:
        return self.text if self.cited is None else self.cited.display_text

    @property
    def sources(self) -> tuple[str, ...]:
        """Complete lines, in the language of the answer."""
        return () if self.cited is None else self.cited.sources

    @property
    def cited_ids(self) -> tuple[int, ...]:
        """The documents named in ``sources``."""
        return () if self.cited is None else self.cited.cited_ids


class AgentRunner:
    """Answers messages. Create one at start-up: that compiles the graph, and runs share it."""

    def __init__(
        self,
        gateway: LLMGateway,
        memory: MemoryService,
        settings: Settings,
        tools: ToolRegistry | None = None,
        documents: DocumentSearch | None = None,
    ) -> None:
        """Without ``documents``, the model neither has nor knows a search in the documents."""
        self._graph = build_graph(
            gateway,
            memory,
            tools if tools is not None else ToolRegistry(),
            documents,
            memory_limit=settings.memory_max_items,
        )

    async def run(
        self,
        principal: Principal,
        chat: ChatContext,
        session: Session,
        user_text: str,
        lang: LanguageContext,
        forget_recent: ForgetRecent,
        *,
        injection_suspected: bool = False,
    ) -> AgentReply:
        """Answer the current message, which must already have been appended to ``session``.

        When the model recognises a request to forget, ``forget_recent`` is awaited at once, and
        the rest of the run sees only the session it returns. Its errors end the run.

        Raises `LLMUnavailable` when the model fails or ends without a text that may be sent,
        whatever `DocumentSearch.search` raises, and `PermissionDenied` for a principal who may not
        chat.
        """
        start = AgentInput(
            principal=principal,
            chat=chat,
            session=session,
            user_text=user_text,
            lang=lang,
            forget_recent=forget_recent,
            injection_suspected=injection_suspected,
        )
        # LangGraph sends its state, conversation included, to LangSmith when the environment
        # turns tracing on. Conversations must not leave through that channel.
        with tracing_context(enabled=False):
            state = await self._graph.ainvoke(start)
        # Possible when the model still asks for a tool after the last allowed round, or writes only
        # a mark.
        if not state["reply"].strip():
            log.warning(
                "agent.empty_reply",
                employee_id=principal.employee_id,
                reason="no_text",
            )
            raise LLMUnavailable("provider_error")
        return AgentReply(
            text=state["reply"],
            guarded=state["guarded"],
            usage=TokenUsage(state["prompt_tokens"], state["completion_tokens"]),
            requested_language=state["requested_language"],
            cited=state["cited"],
            # The session is the one after forgetting.
            document_ids=_document_ids(state["passages"], state["session"]),
            searches=state["searches"],
        )


def _document_ids(passages: Iterable[Passage], session: Session) -> tuple[int, ...]:
    earlier = (message.document_ids for message in session.messages)
    return tuple(sorted({passage.document_id for passage in passages}.union(*earlier)))
