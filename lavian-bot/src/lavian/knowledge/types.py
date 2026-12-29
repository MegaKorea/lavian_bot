"""Types of company documents.

Names and contents are left out of `repr` so that they cannot reach a log.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Final

from lavian.db.models import DocumentFormat as DocumentFormat
from lavian.db.models import DocumentScope as DocumentScope
from lavian.db.models import DocumentStatus as DocumentStatus
from lavian.identity.types import Role, clean_text

# Largest file Telegram gives to a bot.
MAX_FILE_BYTES: Final = 20 * 1024 * 1024
TITLE_LIMIT: Final = 128
# Stored like any other name, so it does not follow the language of whoever reads it.
UNNAMED_TITLE: Final = "Tài liệu"
# Counted from the last attempt. A document that failed longer ago is removed.
RETRY_PERIOD: Final = timedelta(hours=24)


class RejectReason(StrEnum):
    """Why a document could not be used. Only `SYSTEM` can be retried."""

    WRONG_FORMAT = "wrong_format"
    TOO_LARGE = "too_large"
    ENCRYPTED = "encrypted"
    CORRUPT = "corrupt"
    NO_TEXT = "no_text"
    ENCODING = "encoding"
    TOO_LONG = "too_long"
    CAPACITY = "capacity"
    ADMIN_REVOKED = "admin_revoked"
    SYSTEM = "system"


class PlaceKind(StrEnum):
    PAGE = "page"
    SECTION = "section"
    SHEET = "sheet"
    # The document has no pages or headings: its first words tell where a passage is.
    QUOTE = "quote"


@dataclass(frozen=True)
class Scope:
    """Who may read a document, besides directors and administrators, who read them all."""

    kind: DocumentScope
    department_ids: tuple[int, ...] = ()
    roles: tuple[Role, ...] = ()


@dataclass(frozen=True)
class Document:
    """A document in any status, as administrators see it."""

    id: int
    title: str = field(repr=False)
    file_format: DocumentFormat
    scope: Scope
    status: DocumentStatus
    failure: RejectReason | None
    # A system failure within the last `RETRY_PERIOD`. `DocumentService.retry` checks it again.
    can_retry: bool
    # The document that this one will replace once it is ready.
    replaces_id: int | None
    # Another document, still in process or failed, would replace this one. Deleting this one
    # deletes it too.
    replacement_pending: bool
    uploaded_at: datetime


@dataclass(frozen=True)
class NewDocument:
    """What an administrator confirmed. The file stays at Telegram until it is processed."""

    title: str = field(repr=False)
    file_format: DocumentFormat
    scope: Scope
    telegram_file_id: str = field(repr=False)


@dataclass(frozen=True)
class Deletion:
    """What was deleted together with a document."""

    replacement_deleted: bool


class DocumentLimitReached(Exception):  # noqa: N818
    """There are already as many documents as `DOCUMENTS_MAX_COUNT` allows."""


class DocumentGone(Exception):  # noqa: N818
    """The document was deleted or replaced in the meantime, or is not in use."""


class ReplacementChanged(Exception):  # noqa: N818
    """The confirmation no longer describes everything that would be deleted."""


class ReplacementPending(Exception):  # noqa: N818
    """The document already has a replacement that is being processed."""


@dataclass(frozen=True)
class VisibleDocument:
    """A ready document that one employee may read."""

    id: int
    title: str = field(repr=False)
    uploaded_at: datetime


@dataclass(frozen=True)
class DocumentLabel:
    """What tells a document from the others that the same employee may read.

    The caller turns it into text in the user's language.
    """

    title: str = field(repr=False)
    uploaded_on: date
    # Another document has the same name.
    show_date: bool
    # Set when another one with the same name was also uploaded on that day.
    number: int | None


@dataclass(frozen=True)
class Place:
    """Where in its document a passage is, without any text of the interface."""

    kind: PlaceKind
    value: str = field(repr=False)


@dataclass(frozen=True)
class Passage:
    """A part of a document, found for an employee who may read it."""

    passage_id: int
    document_id: int
    label: DocumentLabel
    file_format: DocumentFormat
    # None for plain text files.
    place: Place | None
    content: str = field(repr=False)


def title_from_file_name(file_name: str) -> str:
    """Return the name to store for an uploaded file: on one line and without the extension.

    A name without any letter or digit becomes `UNNAMED_TITLE`.
    """
    name = clean_text(file_name)
    stem, dot, extension = name.rpartition(".")
    if dot and extension.lower() in DocumentFormat:
        name = stem
    title = name[:TITLE_LIMIT].strip()
    return title if any(char.isalnum() for char in title) else UNNAMED_TITLE
