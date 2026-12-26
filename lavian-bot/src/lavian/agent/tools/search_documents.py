"""The built-in tool with which the model searches the company documents (ADR-012).

It is not in the registry: the graph runs it itself, because the passages it finds become part of
the state of the run. Only its description and arguments are here. `prompts.py` takes the name of
the tool from this module, which therefore must import neither `prompts.py` nor `citations.py`.
"""

from typing import Annotated, Final

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from lavian.llm.types import ToolSchema

SEARCH_COMPANY_DOCUMENTS: Final = "search_company_documents"
# One in each language that documents are written in.
MAX_QUERIES: Final = 3

# Read by the model, not by the user.
_DESCRIPTION: Final = (
    "Search the company documents that this employee may read. Call before replying whenever the "
    "current message asks, or might ask, about the company, also for a follow-up question. "
    f"Give at most {MAX_QUERIES} queries in total: the full question, which stands on its own and "
    "has no abbreviations, once in the employee's language and once in each of the other two "
    "languages (Vietnamese, English, Indonesian). "
    "Do not call for greetings, general knowledge, writing or translating."
)


# A docstring would become part of the schema.
class SearchDocumentsArgs(BaseModel):
    queries: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]],
        Field(min_length=1, max_length=MAX_QUERIES),
    ]


def search_documents_tool() -> ToolSchema:
    """Return the description of the tool that is sent to the model."""
    return ToolSchema(
        SEARCH_COMPANY_DOCUMENTS, _DESCRIPTION, SearchDocumentsArgs.model_json_schema()
    )


def read_queries(arguments: str) -> list[str] | None:
    """Return the queries in arguments written by the model, or None if they are invalid."""
    try:
        return SearchDocumentsArgs.model_validate_json(arguments).queries
    except ValidationError:
        return None
