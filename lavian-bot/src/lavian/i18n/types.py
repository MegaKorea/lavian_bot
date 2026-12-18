"""Language types shared by every module that stores or displays text."""

from enum import StrEnum
from typing import Final


class Lang(StrEnum):
    """Languages the bot supports, as ISO 639-1 codes."""

    VI = "vi"
    EN = "en"
    ID = "id"


DEFAULT_LANG: Final = Lang.VI

# Each label is written in its own language so users can always find theirs.
LANG_LABELS: Final[dict[Lang, str]] = {
    Lang.VI: "Tiếng Việt",
    Lang.EN: "English",
    Lang.ID: "Bahasa Indonesia",
}
