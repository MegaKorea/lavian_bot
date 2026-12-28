"""Small files in the formats that administrators upload."""

import io
import zipfile

MAIN_PARTS = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}
XML = b"<x/>"


def zip_file(parts: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return data.getvalue()


def office_file(file_format: str, parts: dict[str, bytes] | None = None) -> bytes:
    return zip_file({MAIN_PARTS[file_format]: XML} | (parts or {}))


def ole_file(*streams: str) -> bytes:
    """Return a header and a directory of these streams, which is all that detection looks at."""
    names = [name.encode("utf-16-le").ljust(128, b"\0") for name in ("Root Entry", *streams)]
    return bytes.fromhex("D0CF11E0A1B11AE1").ljust(512, b"\0") + b"".join(names)
