"""What becomes of an answer when the company documents can be searched: the table of ADR-012."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from lavian.agent.citations import (
    CitedAnswer,
    cite_sources,
    guess_reply_language,
    is_valid_question,
    read_marks,
    remove_marks,
)
from lavian.agent.context import LanguageContext
from lavian.i18n.translate import t
from lavian.knowledge.types import Passage


class Refusal(StrEnum):
    """Why an answer must not be sent."""

    # It relies on documents that were not searched for the current message.
    NOT_SEARCHED = "not_searched"
    # It follows a search without telling where it comes from.
    NO_VALID_MARK = "no_valid_mark"


@dataclass(frozen=True, slots=True)
class Checked:
    """An answer that may be sent, without marks."""

    text: str = field(repr=False)
    cited: CitedAnswer | None = None


def check_answer(
    answer: str,
    passages: Sequence[Passage],
    user_text: str,
    lang: LanguageContext,
    *,
    searched: bool,
    search_required: bool,
) -> Checked | Refusal:
    """Decide by its marks whether an answer may be sent, and with which sources.

    ``searched`` tells that a search was completed in this run, also if it found nothing.
    ``search_required`` tells that the model already knows, or was told, that it needs one.
    """
    if cited := cite_sources(answer, passages, user_text, lang):
        return Checked(cited.text, cited)
    marks, text = read_marks(answer), remove_marks(answer)
    if marks.not_found and searched:
        # The same words whether the document is missing or hidden from the employee (AC-15).
        not_found_lang = marks.not_found_lang or guess_reply_language(text, user_text, lang)
        return Checked(t("documents.not_found", not_found_lang))
    # From here on, a mark of a source names no passage of this run.
    if not (marks.source or marks.not_found):
        if marks.general or (marks.ask and is_valid_question(answer, user_text)):
            return Checked(text)
        if not (searched or search_required):
            return Checked(text)
    return Refusal.NO_VALID_MARK if searched else Refusal.NOT_SEARCHED
