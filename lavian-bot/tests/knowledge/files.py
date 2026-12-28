"""Small files in the formats that administrators upload."""

import io
import zipfile
from collections.abc import Container

import docx
import docx.document
import openpyxl

MAIN_PARTS = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}
XML = b"<x/>"
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def zip_file(parts: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return data.getvalue()


def part_of(data: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name)


def with_parts(data: bytes, parts: dict[str, bytes], without: str = "") -> bytes:
    """Add these parts to an archive or replace them, and leave one out."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        kept = {name: archive.read(name) for name in archive.namelist() if name != without}
    return zip_file(kept | parts)


def office_file(file_format: str, parts: dict[str, bytes] | None = None) -> bytes:
    return zip_file({MAIN_PARTS[file_format]: XML} | (parts or {}))


def docx_file(document: docx.document.Document) -> bytes:
    data = io.BytesIO()
    document.save(data)
    return data.getvalue()


def docx_with_body(xml: str) -> bytes:
    """Return a document with this content, for what python-docx cannot write."""
    return with_parts(
        docx_file(docx.Document()),
        {"word/document.xml": f"<w:document {W}><w:body>{xml}</w:body></w:document>".encode()},
    )


def xlsx_file(**sheets: list[list[object]]) -> bytes:
    """Return a workbook with these rows in the sheets with these names."""
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    return saved_workbook(workbook)


def saved_workbook(workbook: openpyxl.Workbook) -> bytes:
    data = io.BytesIO()
    workbook.save(data)
    return data.getvalue()


def ole_file(*streams: str) -> bytes:
    """Return a header and a directory of these streams, which is all that detection looks at."""
    names = [name.encode("utf-16-le").ljust(128, b"\0") for name in ("Root Entry", *streams)]
    return bytes.fromhex("D0CF11E0A1B11AE1").ljust(512, b"\0") + b"".join(names)


def pdf_file(
    *pages: str, pictures: Container[int] = (), form: bool = False, trailer: str = ""
) -> bytes:
    """Return a PDF file with these pages, which may have several lines, and more in its trailer.

    `pictures` are the numbers of the pages that show one; with `form`, it is inside of a form.
    As in the files of Word, the codes of the letters have a meaning only through a table.
    """
    letters = sorted(set("".join(pages)) - {"\n"})
    codes = {letter: f"{code:04X}" for code, letter in enumerate(letters, 1)}
    table = "\n".join(
        f"1 beginbfchar <{code}> <{letter.encode('utf-16-be').hex()}> endbfchar"
        for letter, code in codes.items()
    )
    picture = "/Type /XObject /Subtype /Image /Width 1 /Height 1 /BitsPerComponent 8"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "",  # the list of the pages, once their numbers are known
        "<< /Type /Font /Subtype /Type0 /BaseFont /Test /Encoding /Identity-H"
        " /DescendantFonts [4 0 R] /ToUnicode 5 0 R >>",
        "<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Test /DW 500"
        " /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> >>",
        pdf_stream(f"1 begincodespacerange <0000> <FFFF> endcodespacerange\n{table}"),
        pdf_stream("x", f"{picture} /ColorSpace /DeviceGray"),
        pdf_stream(
            "/Im Do", "/Type /XObject /Subtype /Form /Resources << /XObject << /Im 6 0 R >> >>"
        ),
    ]
    kids = []
    for number, text in enumerate(pages, 1):
        shown = "".join(
            f"<{''.join(codes[letter] for letter in line)}> Tj T*\n" for line in text.split("\n")
        )
        drawing = f"/Im {7 if form else 6} 0 R" if number in pictures else ""
        objects.append(pdf_stream(f"BT /F 12 Tf 14 TL 72 720 Td\n{shown}ET"))
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objects)} 0 R"
            f" /Resources << /Font << /F 3 0 R >> /XObject << {drawing} >> >> >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>"

    data = b"%PDF-1.7\n"
    offsets = []
    for number, content in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{content}\nendobj\n".encode("latin-1")
    size = len(objects) + 1
    entries = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    return data + (
        f"xref\n0 {size}\n0000000000 65535 f \n{entries}"
        f"trailer\n<< /Size {size} /Root 1 0 R {trailer} >>\nstartxref\n{len(data)}\n%%EOF\n"
    ).encode("latin-1")


def pdf_stream(content: str, entries: str = "") -> str:
    return f"<< /Length {len(content)} {entries} >>\nstream\n{content}\nendstream"
