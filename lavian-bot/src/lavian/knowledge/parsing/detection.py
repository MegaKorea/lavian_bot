"""Checks what a file really is, and what it would unpack to, before anything reads it (ADR-014)."""

import io
import re
import zipfile
from typing import Final

from lavian.knowledge.parsing.types import Unreadable

_PDF_MARK: Final = b"%PDF-"
# PDF viewers accept other bytes before the mark, but not more than this.
_PDF_MARK_WITHIN: Final = 1024
_ZIP_MARK: Final = b"PK\x03\x04"
# The container of the old Office formats. The new ones use it only when they have a password,
# and then contain a stream with this name.
_OLE_MARK: Final = bytes.fromhex("D0CF11E0A1B11AE1")
_OLE_ENCRYPTED: Final = "EncryptedPackage".encode("utf-16-le")

# Set for a part of an archive that needs a password.
_ENCRYPTED_ENTRY: Final = 0x1

# Some programs, such as Word on the web, add a number.
_MAIN_PARTS: Final = {
    "docx": re.compile(r"word/document\d*\.xml"),
    "xlsx": re.compile(r"xl/workbook\d*\.xml"),
}

MAX_ZIP_ENTRIES: Final = 5_000
MAX_UNPACKED_BYTES: Final = 200 * 1024 * 1024
# For XML only: that of a spreadsheet reaches 12, but a harmless bitmap 1,000.
MAX_XML_RATIO: Final = 200


def check_content(data: bytes, file_format: str) -> None:
    """Raise `Unreadable` if the content is not in the format that the file name claims."""
    if file_format == "pdf":
        if _PDF_MARK not in data[:_PDF_MARK_WITHIN]:
            raise Unreadable("wrong_format")
    elif file_format in _MAIN_PARTS:
        _check_office_file(data, _MAIN_PARTS[file_format])
    elif data.startswith((_PDF_MARK, _ZIP_MARK, _OLE_MARK)):
        raise Unreadable("wrong_format")


def _check_office_file(data: bytes, main_part: re.Pattern[str]) -> None:
    if data.startswith(_OLE_MARK) and _OLE_ENCRYPTED in data:
        raise Unreadable("encrypted")
    if not data.startswith(_ZIP_MARK):
        raise Unreadable("wrong_format")
    try:
        # Reads only the directory. What a file hides from it still meets the limits of the process.
        entries = zipfile.ZipFile(io.BytesIO(data)).infolist()
    except (zipfile.BadZipFile, NotImplementedError, UnicodeDecodeError):
        raise Unreadable("corrupt") from None
    if not any(main_part.fullmatch(entry.filename) for entry in entries):
        raise Unreadable("wrong_format")
    if any(entry.flag_bits & _ENCRYPTED_ENTRY for entry in entries):
        raise Unreadable("encrypted")

    unpacked = sum(entry.file_size for entry in entries)
    has_bomb = any(
        entry.file_size > entry.compress_size * MAX_XML_RATIO
        for entry in entries
        if entry.filename.lower().endswith((".xml", ".rels"))
    )
    if len(entries) > MAX_ZIP_ENTRIES or unpacked > MAX_UNPACKED_BYTES or has_bomb:
        raise Unreadable("too_large")
